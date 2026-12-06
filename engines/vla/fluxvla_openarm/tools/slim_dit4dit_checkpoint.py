#!/usr/bin/env python3
"""Slim a DiT4DiT FluxVLA checkpoint for serving without the Cosmos text encoder.

    python slim_dit4dit_checkpoint.py SRC.safetensors DST.safetensors \
        [--prompt "..." --tokenizer COSMOS_DIR/tokenizer [--text-encoder-config DIR] [--device cpu]]

* Drops every ``vlm_backbone.text_encoder.*`` key (8.3B params, 16.6 GB bf16).
* Casts floating ``vlm_backbone.transformer.*`` tensors to bf16 (training keeps them fp32).
* Keeps the VAE, the action head and the prompt-cache buffers (``vlm_backbone.prompt_cache_*``,
  written by ``fluxvla_ext.dit4dit_prompt_cache.Cosmos25BackbonePromptCache``).
* With ``--prompt``: tokenizes it exactly like training (``ProcessCosmos25Prompt``, 512 tokens).
  If SRC's cache is invalid, missing, or holds different token ids, the text encoder is rebuilt
  from SRC's own ``vlm_backbone.text_encoder.*`` weights and the cache is (re)filled with
  ``Cosmos25Backbone._encode_lang_tokens`` -- the same function training uses. A SRC without
  encoder weights (already slim) whose cache does not match the prompt is an error.
* Without a valid cache the output could not serve anything, so the tool refuses to write it.

SRC is read lazily (safetensors ``safe_open``): text-encoder tensors are only read when the
cache has to be filled. Serve the output with ``vlm_backbone.drop_text_encoder=True``.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Mapping, Optional

import torch

OVERLAY_ROOT = Path(__file__).resolve().parents[1]
if str(OVERLAY_ROOT) not in sys.path:
    sys.path.append(str(OVERLAY_ROOT))

if not torch.cuda.is_available():  # fluxvla's radio_model.py probes the GPU at import time
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

from fluxvla_ext.dit4dit_prompt_cache import (CACHE_EMBEDS, CACHE_TOKENS,  # noqa: E402
                                              CACHE_VALID, PROMPT_CACHE_LEN,
                                              text_encoder_embed_width)

BACKBONE = 'vlm_backbone.'
TEXT_ENCODER = BACKBONE + 'text_encoder.'
TRANSFORMER = BACKBONE + 'transformer.'
K_TOKENS, K_EMBEDS, K_VALID = (BACKBONE + CACHE_TOKENS, BACKBONE + CACHE_EMBEDS,
                               BACKBONE + CACHE_VALID)


def _nbytes(t: torch.Tensor) -> int:
    return t.numel() * t.element_size()


def cache_is_valid(sd: Mapping[str, torch.Tensor]) -> bool:
    return K_VALID in sd and int(sd[K_VALID]) == 1


def slim_state_dict(sd: Mapping[str, torch.Tensor],
                    prompt_cache: Optional[tuple[torch.Tensor, torch.Tensor]] = None
                    ) -> tuple[dict[str, torch.Tensor], dict]:
    """Return (slim state dict, stats). ``prompt_cache=(tokens [1,L], embeds [1,L,W])``
    replaces SRC's cache; otherwise SRC's cache must already be valid."""
    out: dict[str, torch.Tensor] = {}
    stats = dict(kept=0, dropped=0, kept_bytes=0, dropped_bytes=0, cast=0)
    for key in sd.keys():
        if key.startswith(TEXT_ENCODER):
            stats['dropped'] += 1
            # a lazy SRC reports sizes from the header, so dropped tensors are never read
            nbytes = getattr(sd, 'nbytes', None)
            stats['dropped_bytes'] += nbytes(key) if callable(nbytes) else _nbytes(sd[key])
            continue
        value = sd[key]
        if key.startswith(TRANSFORMER) and value.is_floating_point() \
                and value.dtype != torch.bfloat16:
            value = value.to(torch.bfloat16)
            stats['cast'] += 1
        out[key] = value.contiguous()
    if prompt_cache is not None:
        tokens, embeds = prompt_cache
        if K_EMBEDS in out and tuple(out[K_EMBEDS].shape) != tuple(embeds.shape):
            raise ValueError(f'prompt cache shape {tuple(embeds.shape)} != SRC buffer '
                             f'{tuple(out[K_EMBEDS].shape)}')
        out[K_TOKENS] = tokens.to(torch.long).reshape(1, -1).contiguous()
        out[K_EMBEDS] = embeds.to(torch.bfloat16).contiguous()
        out[K_VALID] = torch.tensor(1, dtype=torch.uint8)
    if not cache_is_valid(out):
        raise ValueError('DiT4DiT prompt cache is not filled in SRC: pass --prompt (and '
                         '--tokenizer) so the tool can encode the serving prompt, otherwise the '
                         'slim checkpoint cannot serve.')
    out[K_EMBEDS] = out[K_EMBEDS].to(torch.bfloat16).contiguous()
    stats['kept'] = len(out)
    stats['kept_bytes'] = sum(_nbytes(v) for v in out.values())
    return out, stats


def tokenize_prompt(prompt: str, tokenizer_dir: str) -> torch.Tensor:
    """Token ids ``[1, 512]`` exactly as training's ProcessCosmos25Prompt produces them."""
    from fluxvla.transforms.transform_prompts import ProcessCosmos25Prompt
    proc = ProcessCosmos25Prompt(tokenizer=dict(type='PretrainedTokenizer', model_path=tokenizer_dir,
                                                model_max_length=PROMPT_CACHE_LEN))
    ids = torch.as_tensor(proc({'prompt': prompt})['lang_tokens'], dtype=torch.long)
    return ids.reshape(1, -1)


def build_text_encoder(te_state: Mapping[str, torch.Tensor], config_dir: str, device: str):
    """Rebuild Qwen2.5-VL from SRC weights, constructed like Cosmos25Backbone._build_empty_pipeline
    (bf16 default dtype so non-persistent rotary buffers match training)."""
    from accelerate import init_empty_weights
    from transformers import AutoConfig, Qwen2_5_VLForConditionalGeneration
    from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
    config = AutoConfig.from_pretrained(config_dir)
    with Cosmos25Backbone._temporary_default_dtype(torch.bfloat16):
        with init_empty_weights():
            model = Qwen2_5_VLForConditionalGeneration(config)
    result = model.load_state_dict(dict(te_state), strict=False, assign=True)
    missing = [k for k in result.missing_keys if not k.startswith('lm_head.')]
    if missing or result.unexpected_keys:
        raise ValueError(f'text encoder weights do not match {config_dir}: missing={missing[:5]} '
                         f'unexpected={list(result.unexpected_keys)[:5]}')
    if any(p.is_meta for p in model.model.parameters()):
        raise ValueError('text encoder still has meta parameters after loading SRC weights')
    return model.to(device).eval(), config


def encode_prompt(te_state: Mapping[str, torch.Tensor], config_dir: str, tokens: torch.Tensor,
                  device: str = 'cpu') -> torch.Tensor:
    from types import SimpleNamespace
    from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
    model, config = build_text_encoder(te_state, config_dir, device)
    with torch.inference_mode():
        embeds = Cosmos25Backbone._encode_lang_tokens(
            SimpleNamespace(text_encoder=model), tokens, torch.device(device), torch.bfloat16)
    width = text_encoder_embed_width(config)
    if tuple(embeds.shape) != (1, tokens.shape[1], width):
        raise ValueError(f'embedding shape {tuple(embeds.shape)} != (1, {tokens.shape[1]}, {width})')
    return embeds.cpu()


_DTYPE_BYTES = {'F64': 8, 'I64': 8, 'U64': 8, 'F32': 4, 'I32': 4, 'U32': 4, 'F16': 2, 'BF16': 2,
                'I16': 2, 'U16': 2, 'I8': 1, 'U8': 1, 'BOOL': 1, 'F8_E4M3': 1, 'F8_E5M2': 1}


class _LazySafetensors(Mapping):
    def __init__(self, handle):
        self._h = handle
        self._keys = list(handle.keys())
        self._key_set = frozenset(self._keys)

    def __getitem__(self, key):
        return self._h.get_tensor(key)

    def __contains__(self, key) -> bool:
        # Mapping.__contains__ would call get_tensor, which raises SafetensorError (not KeyError)
        # for an absent key; answer from the header instead (and never read a tensor).
        return key in self._key_set

    def __iter__(self):
        return iter(self._keys)

    def __len__(self):
        return len(self._keys)

    def nbytes(self, key) -> int:
        sl = self._h.get_slice(key)
        numel = 1
        for dim in sl.get_shape():
            numel *= int(dim)
        return numel * _DTYPE_BYTES.get(sl.get_dtype(), 4)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('src')
    ap.add_argument('dst')
    ap.add_argument('--prompt', help='serving prompt (raw task string, as in training)')
    ap.add_argument('--tokenizer', help='Cosmos-Predict2.5-2B/tokenizer directory')
    ap.add_argument('--text-encoder-config',
                    help='text_encoder config dir (default: <tokenizer>/../text_encoder)')
    ap.add_argument('--device', default='cpu', help='device for encoding the prompt (cpu|cuda)')
    args = ap.parse_args(argv)
    if args.prompt is not None and not args.tokenizer:
        ap.error('--prompt requires --tokenizer')

    from safetensors import safe_open
    from safetensors.torch import save_file

    with safe_open(args.src, framework='pt', device='cpu') as handle:
        sd = _LazySafetensors(handle)
        metadata = dict(handle.metadata() or {})
        te_keys = [k for k in sd if k.startswith(TEXT_ENCODER)]
        prompt_cache = None
        if args.prompt is not None:
            tokens = tokenize_prompt(args.prompt, args.tokenizer)
            src_matches = (cache_is_valid(sd) and K_TOKENS in sd
                           and torch.equal(sd[K_TOKENS].to(torch.long), tokens))
            if src_matches:
                print('[slim] SRC prompt cache already matches --prompt; kept')
            else:
                if not te_keys:
                    ap.exit(2, 'error: SRC prompt cache does not match --prompt and SRC has no '
                               'vlm_backbone.text_encoder.* weights to re-encode it.\n')
                if cache_is_valid(sd):
                    print('[slim] WARNING: SRC holds a valid prompt cache for DIFFERENT token ids; '
                          're-encoding --prompt with the SRC text encoder. This re-encoded '
                          f'embedding (device {args.device}) is not bit-identical to a '
                          'training-time GPU embedding; the cache filled during training is '
                          'preferred -- serve with the training prompt if possible.',
                          file=sys.stderr)
                cfg_dir = args.text_encoder_config or str(Path(args.tokenizer).parent / 'text_encoder')
                print(f'[slim] encoding prompt with SRC text encoder ({len(te_keys)} tensors, '
                      f'config {cfg_dir}, device {args.device}) ...')
                te_state = {k[len(TEXT_ENCODER):]: sd[k] for k in te_keys}
                embeds = encode_prompt(te_state, cfg_dir, tokens, args.device)
                del te_state
                if K_EMBEDS not in sd:
                    print('[slim] SRC has no cache buffers; creating them')
                prompt_cache = (tokens, embeds)
        try:
            out, stats = slim_state_dict(sd, prompt_cache)
        except ValueError as exc:
            ap.exit(2, f'error: {exc}\n')

    metadata.update(dit4dit_slim='1', dit4dit_text_encoder_dropped=str(len(te_keys)))
    Path(args.dst).parent.mkdir(parents=True, exist_ok=True)
    save_file(out, args.dst, metadata=metadata)
    gb = 1024 ** 3
    print(f"[slim] kept {stats['kept']} tensors ({stats['kept_bytes'] / gb:.2f} GiB), dropped "
          f"{stats['dropped']} text-encoder tensors ({stats['dropped_bytes'] / gb:.2f} GiB), cast "
          f"{stats['cast']} transformer tensors to bf16 -> {args.dst}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
