"""Cosmos25Backbone that caches the (fixed) prompt embedding and can serve without its text encoder.

DiT4DiT's frozen Cosmos text encoder (Qwen2.5-VL-7B, 8.3B params, 16.6 GB bf16) re-encodes the
same padded prompt on every call (cosmos25.py:512-547, call site :917). At serve time on the
24 GB RTX 4090 next to Isaac Sim it cannot be resident, so:

* the per-layer-normalized embedding ``[1, 512, num_layers * hidden]`` (28 x 3584 = 100352 for
  Cosmos-Predict2.5-2B) is kept in persistent buffers together with the exact token ids it was
  computed from; a call whose every row equals those ids returns the cached tensor;
* any other token ids are a miss: with an encoder they are re-encoded (and, when all rows are
  identical, replace the cache); without one they raise -- a stale embedding is never reused;
* ``drop_text_encoder=True`` removes the encoder after construction, so the served state dict
  has no ``text_encoder.*`` keys (see tools/slim_dit4dit_checkpoint.py);
* ``transformer_torch_dtype`` (e.g. ``'fp32'``) re-types only the Cosmos transformer's parameters
  after construction, leaving the frozen text encoder / VAE in ``torch_dtype`` (bf16). Training
  uses it so the RoboCasa warm start's F32 transformer weights are not rounded through the bf16
  meta-built target dtype by ``DiT4DiTVLA.load_state_dict`` (dit4dit_vla.py:92-97) before the
  runner's ``pre_fsdp_param_dtype='fp32'`` upcast.

The buffers are filled during training on the first forward, so every training checkpoint
already carries the cache. Checkpoints without the buffers (the RoboCasa warm start) still load:
the cache just stays invalid.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import torch
import torch.nn as nn

from fluxvla.engines import VLM_BACKBONES
from fluxvla.engines.utils.name_map import str_to_dtype
from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone

logger = logging.getLogger(__name__)

PROMPT_CACHE_LEN = 512  # ProcessCosmos25Prompt pads to tokenizer.model_max_length=512
CACHE_TOKENS = 'prompt_cache_tokens'
CACHE_EMBEDS = 'prompt_cache_embeds'
CACHE_VALID = 'prompt_cache_valid'
CACHE_BUFFERS = (CACHE_TOKENS, CACHE_EMBEDS, CACHE_VALID)
MISS_MESSAGE = ('DiT4DiT prompt cache miss and no text encoder: re-slim the checkpoint with '
                'the serving prompt')


def text_encoder_embed_width(config: Any) -> int:
    """Width of ``Cosmos25Backbone._encode_lang_tokens`` output: every decoder layer's hidden
    state (embedding output excluded) concatenated, i.e. num_hidden_layers * hidden_size."""
    text_cfg = getattr(config, 'text_config', None) or config
    return int(text_cfg.num_hidden_layers) * int(text_cfg.hidden_size)


def new_cache_buffers(width: int, length: int = PROMPT_CACHE_LEN) -> dict[str, torch.Tensor]:
    return {
        CACHE_TOKENS: torch.zeros(1, length, dtype=torch.long),
        CACHE_EMBEDS: torch.zeros(1, length, width, dtype=torch.bfloat16),
        CACHE_VALID: torch.zeros((), dtype=torch.uint8),
    }


@VLM_BACKBONES.register_module()
class Cosmos25BackbonePromptCache(Cosmos25Backbone):
    """Cosmos25Backbone with a persistent prompt-embedding cache (see module docstring).

    Args:
        drop_text_encoder: Remove the text encoder after construction (serving). The model
            then needs a checkpoint whose cache matches the serving prompt's token ids.
        transformer_torch_dtype: Optional dtype for the transformer's parameters only (see
            module docstring). ``None`` keeps ``torch_dtype``.
        **kwargs: Passed to :class:`Cosmos25Backbone`.
    """

    def __init__(self, *args, drop_text_encoder: bool = False,
                 transformer_torch_dtype: Optional[Any] = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if transformer_torch_dtype is not None:
            dtype = (str_to_dtype(transformer_torch_dtype)
                     if isinstance(transformer_torch_dtype, str) else transformer_torch_dtype)
            # Parameters only (meta tensors stay meta): buffers keep the upstream construction
            # dtype, which the architecture-only build deliberately avoids casting (cosmos25.py).
            for param in self.transformer.parameters():
                if param.dtype != dtype:
                    param.data = param.data.to(dtype)
        width = text_encoder_embed_width(self.text_encoder.config)
        cross_in = getattr(getattr(self.transformer, 'config', None),
                           'crossattn_proj_in_channels', None)
        if cross_in is not None and int(cross_in) != width:
            raise ValueError(
                f'Text-encoder embedding width {width} (num_hidden_layers x hidden_size) does not '
                f'match transformer crossattn_proj_in_channels={cross_in}.')
        self.prompt_embed_width = width
        # Real CPU tensors even under accelerate.init_empty_weights (buffers are not meta'd),
        # so a checkpoint without cache keys still leaves a usable (invalid) cache.
        for name, value in new_cache_buffers(width).items():
            self.register_buffer(name, value, persistent=True)
        device = kwargs.get('device')
        if device is not None:
            for name in CACHE_BUFFERS:
                setattr(self, name, getattr(self, name).to(device))

        self.text_encoder_dropped = bool(drop_text_encoder)
        if self.text_encoder_dropped:
            # Assigning None keeps the submodule slot (so upstream `getattr(bb.text_encoder,...)`
            # calls such as DiT4DiTVLA.load_state_dict's tie_weights lookup stay safe) while
            # removing every text-encoder parameter from parameters()/state_dict().
            self.text_encoder = None
            self.frozen_submodules = tuple(
                name for name in self.frozen_submodules if not name.endswith('text_encoder'))

    # ------------------------------------------------------------------ properties
    @property
    def device(self) -> torch.device:
        if self.text_encoder is None:
            return next(self.transformer.parameters()).device
        return super().device

    @property
    def dtype(self) -> torch.dtype:
        if self.text_encoder is None:
            return next(self.transformer.parameters()).dtype
        return super().dtype

    # ------------------------------------------------------------------ cache
    def _cache_hit(self, input_ids: torch.Tensor) -> bool:
        if int(self.prompt_cache_valid) != 1:
            return False
        cached = self.prompt_cache_tokens
        if input_ids.shape[1] != cached.shape[1]:
            return False
        return bool((input_ids.to(cached.device) == cached).all())

    def _from_cache(self, batch: int, device: torch.device, dtype: torch.dtype) -> torch.Tensor:
        # Always a fresh tensor: downstream code must never alias (and mutate) the buffer.
        return self.prompt_cache_embeds.to(device=device, dtype=dtype).expand(
            batch, -1, -1).clone(memory_format=torch.contiguous_format)

    def _encode_lang_tokens(self, input_ids: torch.Tensor, device: torch.device,
                            dtype: torch.dtype) -> torch.Tensor:
        input_ids = torch.as_tensor(input_ids, dtype=torch.long)
        if input_ids.ndim == 1:
            input_ids = input_ids.unsqueeze(0)
        if input_ids.ndim != 2:
            raise ValueError('Cosmos lang_tokens must have shape [B, L], '
                             f'got {tuple(input_ids.shape)}.')
        batch = input_ids.shape[0]

        if self._cache_hit(input_ids):
            return self._from_cache(batch, device, dtype)
        if self.text_encoder is None:
            raise RuntimeError(MISS_MESSAGE)

        encoder_device = self._text_encoder_device()
        rows_identical = bool((input_ids == input_ids[:1]).all())
        cacheable = rows_identical and input_ids.shape[1] == self.prompt_cache_tokens.shape[1]
        if not cacheable:
            return super()._encode_lang_tokens(input_ids, encoder_device, dtype).to(
                device=device, dtype=dtype)

        # Encode one row in the cache dtype, store it, and serve every call (this one included)
        # from the buffer, so a miss and later hits are bit-identical. The real encoder runs in
        # bf16, so storing its output in the bf16 buffer is lossless.
        # Bit-identity with the upstream uncached path relies on the text encoder staying bf16
        # (an FSDP-ignored module, kept in its checkpoint dtype by the runner); warn otherwise.
        self._warn_if_encoder_not_cache_dtype()
        embeds = super()._encode_lang_tokens(input_ids[:1], encoder_device,
                                             self.prompt_cache_embeds.dtype)
        with torch.no_grad():
            self.prompt_cache_embeds.copy_(embeds.detach())
            self.prompt_cache_tokens.copy_(input_ids[:1])
            self.prompt_cache_valid.fill_(1)
        return self._from_cache(batch, device, dtype)

    def _warn_if_encoder_not_cache_dtype(self) -> None:
        """Warn once if the encoder's (first) parameter dtype differs from the cache dtype."""
        if getattr(self, '_warned_encoder_dtype', False):
            return
        cache_dtype = self.prompt_cache_embeds.dtype
        param = next(iter(self.text_encoder.parameters()), None)
        if param is not None and param.dtype != cache_dtype:
            self._warned_encoder_dtype = True
            logger.warning(
                'DiT4DiT prompt cache: text encoder runs in %s but the cache is %s; the '
                'cached embedding is rounded and is not bit-identical to the uncached path.',
                param.dtype, cache_dtype)

    def _text_encoder_device(self) -> torch.device:
        for param in self.text_encoder.parameters():
            return param.device
        return self.device

    def _load_from_state_dict(self, state_dict, prefix, local_metadata, strict, missing_keys,
                              unexpected_keys, error_msgs):
        super()._load_from_state_dict(state_dict, prefix, local_metadata, strict, missing_keys,
                                      unexpected_keys, error_msgs)
        cache_keys = {prefix + name for name in CACHE_BUFFERS}
        if not any(key in state_dict for key in cache_keys):
            # Checkpoint predates the cache (e.g. the RoboCasa warm start): keep the zero,
            # invalid cache. A partial set of cache keys stays a strict-load error.
            missing_keys[:] = [key for key in missing_keys if key not in cache_keys]
            logger.warning('Checkpoint has no DiT4DiT prompt cache buffers (%s*); cache left '
                           'invalid.', prefix)


__all__ = ['Cosmos25BackbonePromptCache', 'text_encoder_embed_width', 'new_cache_buffers',
           'CACHE_BUFFERS', 'CACHE_TOKENS', 'CACHE_EMBEDS', 'CACHE_VALID', 'PROMPT_CACHE_LEN',
           'MISS_MESSAGE']
