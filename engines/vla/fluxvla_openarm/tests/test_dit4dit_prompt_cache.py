"""DiT4DiT prompt-embedding cache overlay + checkpoint slimming tool (Phase B Task 2).

DiT4DiT's frozen Cosmos text encoder is 8.3B parameters (16.6 GB bf16) and re-encodes the same
fixed prompt on every call. `Cosmos25BackbonePromptCache` caches the embedding in persistent
buffers and, with `drop_text_encoder=True`, serves without the encoder; the slim tool ships the
cached embedding inside a checkpoint that has no `vlm_backbone.text_encoder.*` keys.

The real `Cosmos25Backbone.__init__` runs in these tests: only `_build_pipeline` is patched to
return tiny fake Cosmos components (never the real 8B encoder).

Run: PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_dit4dit_prompt_cache.py -v
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import torch
import torch.nn as nn

# fluxvla's radio_model.py probes the GPU compute capability at import time.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
SLIM_TOOL = OVERLAY / "tools" / "slim_dit4dit_checkpoint.py"
COSMOS_DIR = Path("/home/asus/Gits/FluxVLA/checkpoints/Cosmos-Predict2.5-2B")
SUBCLASS = "Cosmos25BackbonePromptCache"

LAYERS, HIDDEN, VOCAB, SEQ = 3, 8, 64, 512
WIDTH = LAYERS * HIDDEN


def _import_overlay():
    if str(OVERLAY) not in sys.path:
        sys.path.append(str(OVERLAY))
    import fluxvla_ext.dit4dit_prompt_cache as mod
    return mod


def _import_slim_tool():
    spec = importlib.util.spec_from_file_location("slim_dit4dit_checkpoint", SLIM_TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeTextModel(nn.Module):
    """Stands in for Qwen2.5-VL's base model: deterministic per-layer hidden states."""

    def __init__(self):
        super().__init__()
        torch.manual_seed(0)
        self.embed = nn.Embedding(VOCAB, HIDDEN)
        self.layers = nn.ModuleList(nn.Linear(HIDDEN, HIDDEN) for _ in range(LAYERS))
        self.calls = 0

    def forward(self, input_ids, output_hidden_states=True, use_cache=False, return_dict=True):
        self.calls += 1
        h = self.embed(input_ids)
        hidden_states = [h]
        for layer in self.layers:
            h = torch.tanh(layer(h))
            hidden_states.append(h)
        return SimpleNamespace(hidden_states=tuple(hidden_states))


class FakeTextEncoder(nn.Module):
    def __init__(self, dtype=torch.float32):
        super().__init__()
        self.config = SimpleNamespace(
            num_hidden_layers=99, hidden_size=99,  # top-level is ignored when text_config exists
            text_config=SimpleNamespace(num_hidden_layers=LAYERS, hidden_size=HIDDEN))
        self.model = FakeTextModel().to(dtype)


class FakeTransformer(nn.Module):
    def __init__(self, cross_in=WIDTH):
        super().__init__()
        self.transformer_blocks = nn.ModuleList([nn.Linear(4, 4), nn.Linear(4, 4)])
        self.config = SimpleNamespace(crossattn_proj_in_channels=cross_in)


def _fake_pipe(cross_in=WIDTH, te_dtype=torch.float32):
    return SimpleNamespace(text_encoder=FakeTextEncoder(te_dtype), transformer=FakeTransformer(cross_in),
                           vae=nn.Linear(2, 2), scheduler=None, video_processor=None)


def _build(drop=False, cross_in=WIDTH, te_dtype=torch.float32, **kwargs):
    """The real Cosmos25BackbonePromptCache.__init__ with a tiny fake Cosmos pipeline."""
    mod = _import_overlay()
    from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
    pipe = _fake_pipe(cross_in, te_dtype)
    with mock.patch.object(Cosmos25Backbone, "_build_pipeline", lambda self, sc: pipe):
        return mod.Cosmos25BackbonePromptCache(
            model_id_or_path="unused", extract_layer=0, trainable=True,
            frozen_submodules=["text_encoder", "vae"], drop_text_encoder=drop, **kwargs)


def _tokens(fill, batch=1):
    ids = torch.full((batch, SEQ), 0, dtype=torch.long)
    ids[:, :4] = torch.tensor(fill)
    return ids


class PromptCacheTest(unittest.TestCase):
    def test_registered(self):
        mod = _import_overlay()
        from fluxvla.engines import VLM_BACKBONES
        from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
        self.assertIs(VLM_BACKBONES.get(SUBCLASS), mod.Cosmos25BackbonePromptCache)
        self.assertTrue(issubclass(mod.Cosmos25BackbonePromptCache, Cosmos25Backbone))
        self.assertEqual(mod.Cosmos25BackbonePromptCache.__module__, "fluxvla_ext.dit4dit_prompt_cache")

    def test_buffers_shape_dtype_and_persistence(self):
        bb = _build()
        self.assertEqual(tuple(bb.prompt_cache_tokens.shape), (1, SEQ))
        self.assertEqual(bb.prompt_cache_tokens.dtype, torch.int64)
        self.assertEqual(tuple(bb.prompt_cache_embeds.shape), (1, SEQ, WIDTH))
        self.assertEqual(bb.prompt_cache_embeds.dtype, torch.bfloat16)
        self.assertEqual(bb.prompt_cache_valid.dtype, torch.uint8)
        self.assertEqual(bb.prompt_cache_valid.shape, torch.Size([]))
        self.assertEqual(int(bb.prompt_cache_valid), 0)
        keys = set(bb.state_dict())
        for name in ("prompt_cache_tokens", "prompt_cache_embeds", "prompt_cache_valid"):
            self.assertIn(name, keys)

    def test_cache_fills_then_hits(self):
        bb = _build()
        calls = bb.text_encoder.model
        ids = _tokens([5, 6, 7, 8])
        first = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        self.assertEqual(calls.calls, 1)
        self.assertEqual(int(bb.prompt_cache_valid), 1)
        self.assertTrue(torch.equal(bb.prompt_cache_tokens, ids))
        second = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        self.assertEqual(calls.calls, 1, "cache hit must not run the text encoder")
        self.assertTrue(torch.equal(first, second))
        self.assertEqual(second.dtype, torch.bfloat16)
        self.assertEqual(tuple(second.shape), (1, SEQ, WIDTH))

    def test_cache_hit_expands_batch_and_returns_a_copy(self):
        bb = _build()
        ids = _tokens([5, 6, 7, 8], batch=3)
        with torch.inference_mode():          # predict_action runs under inference_mode
            first = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
            out = bb._encode_lang_tokens(ids[0], torch.device("cpu"), torch.bfloat16)  # 1-D input
            snapshot = bb.prompt_cache_embeds.clone()
            out.add_(1.0)                      # a downstream in-place op must not corrupt the cache
            self.assertTrue(torch.equal(bb.prompt_cache_embeds, snapshot))
        self.assertEqual(bb.text_encoder.model.calls, 1)
        self.assertEqual(tuple(first.shape), (3, SEQ, WIDTH))
        self.assertEqual(tuple(out.shape), (1, SEQ, WIDTH))
        self.assertTrue(torch.equal(first[2], snapshot[0]))
        self.assertFalse(torch.equal(out[0], snapshot[0]))

    def test_cache_invalidates_on_different_tokens(self):
        bb = _build()
        a = bb._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"), torch.bfloat16)
        b = bb._encode_lang_tokens(_tokens([9, 10, 11, 12]), torch.device("cpu"), torch.bfloat16)
        self.assertEqual(bb.text_encoder.model.calls, 2, "different tokens must recompute")
        self.assertFalse(torch.equal(a, b), "old embedding returned for a new prompt")
        self.assertTrue(torch.equal(bb.prompt_cache_tokens, _tokens([9, 10, 11, 12])))
        # a single differing token (e.g. deep in the padding) is also a miss
        ids = _tokens([9, 10, 11, 12])
        ids[0, -1] = 3
        bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        self.assertEqual(bb.text_encoder.model.calls, 3)

    def test_mixed_batch_is_computed_but_not_cached(self):
        bb = _build()
        ids = torch.cat([_tokens([5, 6, 7, 8]), _tokens([9, 10, 11, 12])])
        out = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        self.assertEqual(tuple(out.shape), (2, SEQ, WIDTH))
        self.assertEqual(int(bb.prompt_cache_valid), 0)
        self.assertFalse(torch.equal(out[0], out[1]))

    def test_missing_cache_raises(self):
        bb = _build(drop=True)
        self.assertIsNone(bb.text_encoder)
        with self.assertRaisesRegex(RuntimeError, "prompt cache miss"):
            bb._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"), torch.bfloat16)
        # a valid cache for a DIFFERENT prompt is still a miss (never silently reused)
        bb.prompt_cache_tokens.copy_(_tokens([1, 2, 3, 4]))
        bb.prompt_cache_valid.fill_(1)
        with self.assertRaisesRegex(RuntimeError, "prompt cache miss"):
            bb._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"), torch.bfloat16)
        hit = bb._encode_lang_tokens(_tokens([1, 2, 3, 4]), torch.device("cpu"), torch.bfloat16)
        self.assertTrue(torch.equal(hit, bb.prompt_cache_embeds))

    def test_embedding_equals_uncached_path(self):
        from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
        ids = _tokens([5, 6, 7, 8], batch=2)
        # fp32 fake encoder, bf16 transformer dtype (serve) ...
        bb = _build()
        ref = Cosmos25Backbone._encode_lang_tokens(bb, ids, torch.device("cpu"), torch.bfloat16)
        miss = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        hit = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)
        self.assertTrue(torch.equal(miss, ref))
        self.assertTrue(torch.equal(hit, ref))
        # ... and a bf16 encoder (the real one) with an fp32 transformer (training, keep_params_fp32)
        bb = _build(te_dtype=torch.bfloat16)
        ref = Cosmos25Backbone._encode_lang_tokens(bb, ids, torch.device("cpu"), torch.float32)
        miss = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.float32)
        hit = bb._encode_lang_tokens(ids, torch.device("cpu"), torch.float32)
        self.assertEqual(hit.dtype, torch.float32)
        self.assertTrue(torch.equal(miss, ref))
        self.assertTrue(torch.equal(hit, ref))

    def test_warns_when_encoder_is_not_bf16(self):
        ids = _tokens([5, 6, 7, 8])
        with self.assertLogs("fluxvla_ext.dit4dit_prompt_cache", level="WARNING") as logs:
            _build()._encode_lang_tokens(ids, torch.device("cpu"), torch.bfloat16)   # fp32 fake
        self.assertIn("not bit-identical", "\n".join(logs.output))
        with self.assertNoLogs("fluxvla_ext.dit4dit_prompt_cache", level="WARNING"):
            _build(te_dtype=torch.bfloat16)._encode_lang_tokens(ids, torch.device("cpu"),
                                                                torch.bfloat16)

    def test_drop_text_encoder_removes_params_keeps_fsdp_semantics(self):
        full, slim = _build(), _build(drop=True)
        self.assertTrue(any(k.startswith("text_encoder.") for k in full.state_dict()))
        self.assertFalse(any(k.startswith("text_encoder.") for k in slim.state_dict()))
        self.assertFalse(any(n.startswith("text_encoder.") for n, _ in slim.named_parameters()))
        self.assertEqual(slim.device, next(slim.transformer.parameters()).device)
        self.assertEqual(slim.dtype, next(slim.transformer.parameters()).dtype)
        # training: frozen text encoder + VAE are FSDP-ignored; served: only the VAE remains
        self.assertEqual([id(m) for m in full.get_fsdp_ignored_modules()],
                         [id(full.text_encoder), id(full.vae)])
        self.assertEqual([id(m) for m in slim.get_fsdp_ignored_modules()], [id(slim.vae)])
        slim.enable_gradient_checkpointing()   # must tolerate the missing encoder
        slim.set_frozen_modules_to_eval_mode()

    def test_embed_width_checked_against_transformer(self):
        with self.assertRaisesRegex(ValueError, "crossattn_proj_in_channels"):
            _build(cross_in=WIDTH + 1)

    def test_local_cosmos_text_encoder_config_width(self):
        cfg_path = COSMOS_DIR / "text_encoder" / "config.json"
        tr_path = COSMOS_DIR / "transformer" / "config.json"
        if not cfg_path.exists():
            self.skipTest(f"{cfg_path} not present")
        mod = _import_overlay()
        cfg = json.loads(cfg_path.read_text())
        tcfg = SimpleNamespace(**cfg["text_config"])
        width = mod.text_encoder_embed_width(SimpleNamespace(text_config=tcfg))
        self.assertEqual(width, 28 * 3584)
        self.assertEqual(width, json.loads(tr_path.read_text())["crossattn_proj_in_channels"])

    def test_checkpoint_without_cache_keys_still_loads(self):
        """Warm start from the RoboCasa checkpoint (no cache buffers) must not break loading."""
        src = _build()
        sd = {k: v for k, v in src.state_dict().items() if not k.startswith("prompt_cache_")}
        dst = _build()
        incompatible = dst.load_state_dict(sd, strict=True)
        self.assertEqual(list(incompatible.missing_keys), [])
        self.assertEqual(int(dst.prompt_cache_valid), 0)
        # but a PARTIAL set of cache keys is still an error under strict loading
        sd["prompt_cache_valid"] = torch.tensor(1, dtype=torch.uint8)
        with self.assertRaises(RuntimeError):
            dst.load_state_dict(sd, strict=True)


class _Vla(nn.Module):
    def __init__(self, backbone):
        super().__init__()
        self.vlm_backbone = backbone
        self.vla_head = nn.Linear(3, 3)


class SlimToolTest(unittest.TestCase):
    def _trained_state_dict(self):
        """A training-time state dict: full backbone (fp32 transformer), filled cache, head."""
        vla = _Vla(_build())
        vla.vlm_backbone.transformer.float()
        vla.vlm_backbone._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"), torch.bfloat16)
        return vla, {k: v.clone() for k, v in vla.state_dict().items()}

    def test_slim_state_dict_loads_strict_into_inference_backbone(self):
        tool = _import_slim_tool()
        vla, sd = self._trained_state_dict()
        self.assertTrue(any(k.startswith("vlm_backbone.text_encoder.") for k in sd))
        self.assertEqual(sd["vlm_backbone.transformer.transformer_blocks.0.weight"].dtype, torch.float32)
        slim, stats = tool.slim_state_dict(sd)
        self.assertFalse(any(k.startswith("vlm_backbone.text_encoder.") for k in slim))
        for k, v in slim.items():
            if k.startswith("vlm_backbone.transformer.") and v.is_floating_point():
                self.assertEqual(v.dtype, torch.bfloat16, k)
        self.assertEqual(slim["vla_head.weight"].dtype, torch.float32)   # head untouched
        self.assertTrue(torch.equal(slim["vlm_backbone.vae.weight"], sd["vlm_backbone.vae.weight"]))
        self.assertEqual(int(slim["vlm_backbone.prompt_cache_valid"]), 1)
        self.assertGreater(stats["dropped"], 0)
        # serve.py: load_state_dict(strict=True) into the drop_text_encoder=True model
        served = _Vla(_build(drop=True))
        served.load_state_dict(slim, strict=True)
        out = served.vlm_backbone._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"),
                                                      torch.bfloat16)
        ref = vla.vlm_backbone._encode_lang_tokens(_tokens([5, 6, 7, 8]), torch.device("cpu"),
                                                   torch.bfloat16)
        self.assertTrue(torch.equal(out, ref))
        # and the slim dict does NOT fit a model that still has its encoder (misconfigured serve)
        with self.assertRaises(RuntimeError):
            _Vla(_build()).load_state_dict(slim, strict=True)

    def test_slim_refuses_invalid_cache_without_prompt(self):
        tool = _import_slim_tool()
        sd = {k: v for k, v in _Vla(_build()).state_dict().items()}   # cache never filled
        with self.assertRaisesRegex(ValueError, "prompt cache"):
            tool.slim_state_dict(sd)

    def test_slim_tool_end_to_end_with_tiny_qwen_text_encoder(self):
        """main(): SRC without a filled cache + --prompt -> tokenize with the real Cosmos tokenizer,
        rebuild a (tiny) Qwen2.5-VL text encoder from SRC's weights, fill the cache, write DST."""
        with tempfile.TemporaryDirectory() as tmp:
            self._slim_end_to_end(Path(tmp), src_cache="invalid")

    def test_slim_tool_source_without_cache_keys(self):
        """Regression: a SRC with no prompt_cache_* keys at all (the RoboCasa checkpoint) must be
        slimmable with --prompt (the lazy SRC mapping must answer `in` from the header)."""
        with tempfile.TemporaryDirectory() as tmp:
            self._slim_end_to_end(Path(tmp), src_cache="absent")

    def test_slim_tool_warns_when_reencoding_a_stale_valid_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = self._slim_end_to_end(Path(tmp), src_cache="stale")
        self.assertIn("WARNING", err)
        self.assertIn("not bit-identical", err)

    def _slim_end_to_end(self, tmp, src_cache):
        if not (COSMOS_DIR / "tokenizer").exists():
            self.skipTest("local Cosmos tokenizer not present")
        from safetensors.torch import load_file, save_file
        from transformers import AutoConfig, Qwen2_5_VLConfig, Qwen2_5_VLForConditionalGeneration
        from fluxvla.models.backbones.vlms.cosmos25 import Cosmos25Backbone
        tool = _import_slim_tool()
        # the real Cosmos text-encoder config, shrunk to 2 layers x hidden 16 (vocab kept)
        d = AutoConfig.from_pretrained(str(COSMOS_DIR / "text_encoder")).to_dict()
        d["text_config"].update(hidden_size=16, intermediate_size=32, num_hidden_layers=2,
                                num_attention_heads=2, num_key_value_heads=1, max_window_layers=2,
                                layer_types=["full_attention"] * 2)
        d["text_config"]["rope_parameters"] = dict(d["text_config"]["rope_parameters"],
                                                   mrope_section=[1, 1, 2])  # head_dim 8
        d["text_config"].pop("rope_scaling", None)
        d["vision_config"].update(depth=1, hidden_size=16, intermediate_size=32, num_heads=2,
                                  out_hidden_size=16, fullatt_block_indexes=[0])
        for k in ("hidden_size", "intermediate_size", "num_hidden_layers", "num_attention_heads",
                  "num_key_value_heads", "rope_scaling", "layer_types", "max_window_layers",
                  "transformers_version"):
            d.pop(k, None)
        cfg = Qwen2_5_VLConfig(**d)
        te_dir = tmp / "text_encoder"
        cfg.save_pretrained(str(te_dir))
        torch.manual_seed(0)
        # Constructed in bf16 like from_pretrained(torch_dtype=bf16) / _build_empty_pipeline, NOT
        # via .to(bf16): that would also round the fp32 rotary inv_freq buffers, which training
        # never does (cosmos25.py _build_empty_pipeline comment), and change every embedding.
        with Cosmos25Backbone._temporary_default_dtype(torch.bfloat16):
            te = Qwen2_5_VLForConditionalGeneration(cfg).eval()
        self.assertEqual(te.model.language_model.rotary_emb.inv_freq.dtype, torch.float32)
        width = 2 * 16
        src_sd = {f"vlm_backbone.text_encoder.{k}": v.contiguous()
                  for k, v in te.state_dict().items()}
        src_sd["vlm_backbone.transformer.w"] = torch.randn(4, 4)
        src_sd["vlm_backbone.vae.w"] = torch.randn(2)
        src_sd["vla_head.w"] = torch.randn(3)
        if src_cache != "absent":
            src_sd["vlm_backbone.prompt_cache_tokens"] = torch.zeros(1, SEQ, dtype=torch.long)
            src_sd["vlm_backbone.prompt_cache_embeds"] = torch.zeros(1, SEQ, width,
                                                                     dtype=torch.bfloat16)
            src_sd["vlm_backbone.prompt_cache_valid"] = torch.tensor(
                1 if src_cache == "stale" else 0, dtype=torch.uint8)
        src, dst = tmp / "src.safetensors", tmp / "dst.safetensors"
        save_file(src_sd, str(src))
        prompt = "take the mug on the mug mat, and pour water from the bottle into the mug."
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = tool.main([str(src), str(dst), "--prompt", prompt, "--tokenizer",
                            str(COSMOS_DIR / "tokenizer"), "--text-encoder-config", str(te_dir)])
        self.assertEqual(rc, 0)
        out = load_file(str(dst))
        self.assertFalse(any(k.startswith("vlm_backbone.text_encoder.") for k in out))
        self.assertEqual(out["vlm_backbone.transformer.w"].dtype, torch.bfloat16)
        self.assertEqual(int(out["vlm_backbone.prompt_cache_valid"]), 1)
        tokens = tool.tokenize_prompt(prompt, str(COSMOS_DIR / "tokenizer"))
        self.assertEqual(tuple(tokens.shape), (1, SEQ))
        self.assertTrue(torch.equal(out["vlm_backbone.prompt_cache_tokens"], tokens))
        ref = Cosmos25Backbone._encode_lang_tokens(SimpleNamespace(text_encoder=te), tokens,
                                                   torch.device("cpu"), torch.bfloat16)
        self.assertTrue(torch.equal(out["vlm_backbone.prompt_cache_embeds"], ref))
        # re-slimming the slim output with the same prompt is a no-op for the cache
        dst2 = tmp / "dst2.safetensors"
        self.assertEqual(tool.main([str(dst), str(dst2), "--prompt", prompt,
                                    "--tokenizer", str(COSMOS_DIR / "tokenizer")]), 0)
        self.assertTrue(torch.equal(load_file(str(dst2))["vlm_backbone.prompt_cache_embeds"], ref))
        # ...but a different prompt cannot be served from an encoder-less source
        with self.assertRaises(SystemExit):
            tool.main([str(dst), str(tmp / "dst3.safetensors"), "--prompt", "something else",
                       "--tokenizer", str(COSMOS_DIR / "tokenizer")])
        return err.getvalue()

if __name__ == "__main__":
    unittest.main()
