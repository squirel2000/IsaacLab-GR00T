"""DiT4DiT pour-water config: recipe, stats, resize parity, warm start, contract.

CPU only. The model is built on meta tensors (architecture only, ~1 GB RSS); the 25 GB RoboCasa
warm-start checkpoint is read through its safetensors header only, never its tensors.

Run: PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_dit4dit_config.py -v
"""
import os
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch
from mmengine import Config

# The config imports fluxvla_ext (-> fluxvla) at parse time; fluxvla's radio_model.py probes the
# GPU compute capability at import, so CPU-only runs need the same shim as tools/smoke_dataloader.py.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
CFG = OVERLAY / "configs" / "dit4dit_openarm_o6_pourwater.py"
LOCAL_COSMOS = Path("/home/asus/Gits/FluxVLA/checkpoints/Cosmos-Predict2.5-2B")
LOCAL_INIT = Path("/home/asus/Gits/FluxVLA/checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/"
                  "checkpoints/step-200000-epoch-01-loss=0.0678.safetensors")
CACHE_KEYS = {"vlm_backbone.prompt_cache_tokens", "vlm_backbone.prompt_cache_embeds",
              "vlm_backbone.prompt_cache_valid"}
DELTA_MASK = [True] * 14 + [False] * 12
VIDEO_KEYS = ["camera_head", "camera_wrist_L", "camera_wrist_R"]
_ENV_KEYS = ("FLUXVLA_OPENARM_DATASET", "FLUXVLA_OPENARM_MAX_STEPS", "FLUXVLA_DIT4DIT_INIT",
             "FLUXVLA_COSMOS_BASE", "FLUXVLA_DIT4DIT_BS", "FLUXVLA_DIT4DIT_GRAD_CKPT")


def _cosmos_base():
    base = os.environ.get("FLUXVLA_COSMOS_BASE")
    if base and Path(base).is_dir():
        return Path(base)
    return LOCAL_COSMOS if LOCAL_COSMOS.is_dir() else None


def _init_ckpt():
    path = os.environ.get("FLUXVLA_DIT4DIT_INIT")
    if path and Path(path).is_file():
        return Path(path)
    return LOCAL_INIT if LOCAL_INIT.is_file() else None


def _load_cfg(**env):
    """Parse the config with only the given overlay env vars set (defaults otherwise)."""
    clean = {k: v for k, v in os.environ.items() if k not in _ENV_KEYS}
    clean.update(env)
    with mock.patch.dict(os.environ, clean, clear=True):
        return Config.fromfile(str(CFG))


def _read_header():
    """{key: (shape, dtype)} of the RoboCasa warm-start checkpoint, from its header only."""
    from safetensors import safe_open
    dtypes = {"F32": torch.float32, "BF16": torch.bfloat16, "F16": torch.float16}
    header = {}
    with safe_open(str(_init_ckpt()), framework="pt") as f:
        for key in f.keys():
            sl = f.get_slice(key)
            header[key] = (tuple(sl.get_shape()), dtypes[sl.get_dtype()])
    return header


def _to_plain(cfg_dict):
    return cfg_dict.to_dict() if hasattr(cfg_dict, "to_dict") else dict(cfg_dict)


def _build_vla(model_cfg):
    from fluxvla.engines import build_vla_from_cfg
    return build_vla_from_cfg(_to_plain(model_cfg))


def _types(transforms):
    return [t["type"] for t in transforms]


class LazyImportDetectionTest(unittest.TestCase):
    def test_config_is_not_lazy_even_when_stdlib_looks_foreign(self):
        # uv-managed Python on Pegasus: json/os judged non-builtin; a top-level import would flip
        # the file into mmengine's lazy-import mode (see test_gr00tn17_config.py).
        import mmengine.config.config as mm_config
        with mock.patch.object(mm_config, "_is_builtin_module",
                               lambda name: name.startswith("mmengine.config")):
            self.assertFalse(Config._is_lazy_import(str(CFG)))


class DiT4DiTConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = _load_cfg()

    def _train_ds(self):
        return self.cfg.train_dataloader.dataset.datasets[0]

    def test_recipe_values(self):
        c = self.cfg
        m, head, bb = c.model, c.model.vla_head, c.model.vlm_backbone
        self.assertEqual(m.type, "DiT4DiTVLA")
        self.assertIsNone(m.name_mapping)   # RoboCasa's mapping targets source names -> loads nothing
        self.assertTrue(m.strict_mapping)   # partial warm start must raise, not stay silently random
        # Inherited by inference_model; harmless there: from_pretrained returns early on None.
        self.assertIsNone(c.inference_model.pretrained_name_or_path)
        self.assertTrue(m.init_empty_weights)
        self.assertEqual(m.repeated_diffusion_steps, 4)
        self.assertFalse(m.freeze_vlm_backbone)
        self.assertEqual((head.action_dim, head.ori_action_dim, head.state_dim, head.action_horizon),
                         (32, 26, 64, 16))
        self.assertEqual(head.future_action_window_size, 15)
        self.assertEqual(bb.type, "Cosmos25BackbonePromptCache")
        self.assertFalse(bb.load_pretrained_weights)
        self.assertFalse(bb.drop_text_encoder)
        self.assertEqual(bb.num_frames_out, 9)
        self.assertEqual(c.inference_model.vlm_backbone.type, "Cosmos25BackbonePromptCache")
        self.assertTrue(c.inference_model.vlm_backbone.drop_text_encoder)
        self.assertFalse(c.inference_model.vlm_backbone.load_pretrained_weights)
        self.assertIsNone(c.inference_model.pretrained_name_or_path)
        self.assertTrue(c.inference_model.init_empty_weights)
        self.assertEqual(c.runner.max_steps, 150000)
        self.assertEqual(c.runner.save_iter_interval, 10000)
        self.assertEqual(c.runner.max_keep_ckpts, 4)
        self.assertEqual(c.runner.lr_scheduler.warmup_steps, 2000)
        self.assertEqual(c.runner.sharding_strategy, "no-shard")
        self.assertEqual(c.runner.pre_fsdp_param_dtype, "fp32")
        self.assertEqual(tuple(c.runner.metric.active_trackers), ("jsonl",))
        self.assertEqual(c.train_dataloader.per_device_batch_size, 4)
        self.assertTrue(c.runner.enable_gradient_checkpointing)
        ds = self._train_ds()
        self.assertEqual(ds.train_episode_fraction, 0.9)
        self.assertEqual((ds.frame_window_size, ds.frame_sample_stride, ds.action_window_size),
                         (9, 2, 16))
        for transforms in (ds.transforms, c.inference.dataset.transforms):
            self.assertNotIn("RobocasaGR1N15Bridge", _types(transforms))
        self.assertIsNone(c.get("eval"))
        self.assertNotIn("themis", c)

    def test_env_defaults_and_overrides(self):
        c = self.cfg
        self.assertEqual(c.model.pretrained_name_or_path,
                         "./checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/"
                         "step-200000-epoch-01-loss=0.0678.safetensors")
        self.assertEqual(c.model.vlm_backbone.base_model, "./checkpoints/Cosmos-Predict2.5-2B")
        self.assertEqual(self._train_ds().data_root_path,
                         "/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21")
        o = _load_cfg(FLUXVLA_OPENARM_MAX_STEPS="100", FLUXVLA_COSMOS_BASE="/x/cosmos",
                      FLUXVLA_DIT4DIT_INIT="/x/init.safetensors", FLUXVLA_OPENARM_DATASET="/x/ds",
                      FLUXVLA_DIT4DIT_BS="2", FLUXVLA_DIT4DIT_GRAD_CKPT="0")
        self.assertEqual(o.runner.max_steps, 100)
        self.assertEqual(o.model.vlm_backbone.base_model, "/x/cosmos")
        self.assertEqual(o.inference_model.vlm_backbone.base_model, "/x/cosmos")
        self.assertEqual(o.model.pretrained_name_or_path, "/x/init.safetensors")
        self.assertEqual(o.train_dataloader.dataset.datasets[0].data_root_path, "/x/ds")
        self.assertEqual(o.train_dataloader.per_device_batch_size, 2)
        self.assertFalse(o.runner.enable_gradient_checkpointing)
        prompt = [t for t in o.train_dataloader.dataset.datasets[0].transforms
                  if t.type == "ProcessCosmos25Prompt"][0]
        self.assertEqual(prompt.tokenizer.model_path, "/x/cosmos/tokenizer")

    def test_warm_start_precision_knobs(self):
        # Training transformer is built fp32 so the RoboCasa F32 weights load without a bf16 round
        # trip; the frozen text encoder / VAE stay bf16 (torch_dtype); serving stays bf16.
        self.assertEqual(self.cfg.model.vlm_backbone.torch_dtype, "bf16")
        self.assertEqual(self.cfg.model.vlm_backbone.transformer_torch_dtype, "fp32")
        self.assertIsNone(self.cfg.inference_model.vlm_backbone.transformer_torch_dtype)

    def test_train_transform_order(self):
        ds = self._train_ds()
        types = _types(ds.transforms)
        self.assertEqual(types[0], "ProcessParquetInputs")
        self.assertEqual(ds.transforms[0].video_keys,
                         ["observation.images.head", "observation.images.wrist_L",
                          "observation.images.wrist_R"])
        # Relative actions need the raw joint state, i.e. before sin/cos replaces it.
        self.assertLess(types.index("RelativeActions"), types.index("SinCosKeys"))
        self.assertLess(types.index("PrepareVideo"), types.index("NormalizeStatesAndActions"))
        rel = ds.transforms[types.index("RelativeActions")]
        self.assertEqual(rel.mask, DELTA_MASK)
        prompt = ds.transforms[types.index("ProcessCosmos25Prompt")]
        self.assertEqual(prompt.input_key, "task_description")
        video = ds.transforms[types.index("PrepareVideo")]
        self.assertEqual((video.num_views, video.frame_window_size, video.tile_direction),
                         (3, 9, "horizontal"))
        self.assertTrue(video.combine_view_masks)
        norm = ds.transforms[types.index("NormalizeStatesAndActions")]
        self.assertEqual((norm.action_dim, norm.valid_action_dim, norm.action_norm_type),
                         (32, 26, "min_max"))
        self.assertFalse(norm.normalize_states)
        self.assertTrue(norm.clip_norm)
        self.assertTrue(norm.mark_all_action_steps_valid)

    def test_stats_shape(self):
        stats = self.cfg._DATASET_STATISTICS["openarm_o6_pourwater"]
        for field in ("min", "max"):
            arr = np.asarray(stats["actions"][field])
            self.assertEqual(arr.shape, (16, 26), field)
        self.assertEqual(self.cfg.train_dataloader.dataset.dataset_statistics,
                         self.cfg._DATASET_STATISTICS)
        self.assertIn("states", stats)

    def test_inference_contract(self):
        inf = self.cfg.inference
        self.assertEqual(inf.dataset.type, "PrivateInferenceDataset")
        self.assertEqual(inf.dataset.img_keys, VIDEO_KEYS)
        self.assertEqual(inf.dataset.statistic_name, "openarm_o6_pourwater")
        self.assertEqual(inf.denormalize_action.action_dim, 26)
        self.assertEqual(inf.denormalize_action.delta_action_mask, DELTA_MASK)
        self.assertEqual(inf.denormalize_action.statistic_name, "openarm_o6_pourwater")
        self.assertEqual(self.cfg.inference_model.vla_head.action_horizon, 16)
        types = _types(inf.dataset.transforms)
        prompt = inf.dataset.transforms[types.index("ProcessCosmos25Prompt")]
        # PrivateInferenceDataset supplies `task_description` (parquet_dataset.py:678-680).
        self.assertEqual(prompt.input_key, "task_description")
        video = inf.dataset.transforms[types.index("PrepareVideo")]
        self.assertEqual((video.num_views, video.frame_window_size, video.tile_direction),
                         (3, 1, "horizontal"))
        sincos = inf.dataset.transforms[types.index("SinCosKeys")]
        train_sincos = [t for t in self._train_ds().transforms if t.type == "SinCosKeys"][0]
        self.assertEqual(_to_plain(sincos), _to_plain(train_sincos))

    def test_train_and_inference_resize_match(self):
        # One synthetic 480x640 frame through the train resize (between the prompt transform and
        # PrepareVideo) and the inference resize; they must agree on the [0, 1] scale.
        from fluxvla.engines import build_transform_from_cfg

        def resize_steps(transforms):
            types = _types(transforms)
            steps = transforms[types.index("ProcessCosmos25Prompt") + 1:types.index("PrepareVideo")]
            self.assertTrue(steps, "no resize transform between prompt and PrepareVideo")
            return [build_transform_from_cfg(_to_plain(t)) for t in steps]

        rng = np.random.default_rng(0)
        yy, xx = np.mgrid[0:480, 0:640]
        frame = ((xx * 0.37 + yy * 0.21) % 256)[..., None] + rng.integers(-40, 40, (480, 640, 3))
        frame = np.clip(frame, 0, 255).astype(np.uint8)            # HWC, as the robot/camera sends it

        def run(steps):
            data = {"images": [frame.transpose(2, 0, 1)]}           # both datasets hand over CHW
            for step in steps:
                data = step(data)
            return torch.as_tensor(np.asarray(data["images"]), dtype=torch.float32)

        train = run(resize_steps(self._train_ds().transforms))
        infer = run(resize_steps(self.cfg.inference.dataset.transforms))
        self.assertEqual(tuple(train.shape), (3, 224, 224))
        self.assertEqual(tuple(infer.shape), (3, 224, 224))
        # Both emit [0, 1]: Cosmos25Backbone maps to [-1, 1] only when video.min() >= 0, so [0, 1]
        # is always mapped correctly, while a [-1, 1] frame with no dark pixel would be mapped twice.
        for out in (train, infer):
            self.assertGreaterEqual(float(out.min()), 0.0)
            self.assertLessEqual(float(out.max()), 1.0)
        self.assertTrue(torch.allclose(train, infer, atol=1e-3),
                        float((train - infer).abs().max()))

        # Control: upstream's train (torch bilinear) vs eval (cv2 INTER_AREA) pair differs here.
        upstream_train = run([build_transform_from_cfg(dict(
            type="ResizeImages", height=224, width=224, backend="torch", scale_divisor=255.0,
            output_layout="flattened_chw"))])
        upstream_eval = run([build_transform_from_cfg(dict(
            type="ResizeImages", height=224, width=224, backend="cv2", interpolation="area",
            output_layout="flattened_chw"))]) / 255.0
        self.assertGreater(float((upstream_train - upstream_eval).abs().max()), 1e-3)


@unittest.skipUnless(_cosmos_base() is not None, "Cosmos-Predict2.5-2B config dir not available")
class DiT4DiTModelBuildTest(unittest.TestCase):
    """Builds the real config's models on meta tensors (no weights, no GPU)."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = _load_cfg(FLUXVLA_COSMOS_BASE=str(_cosmos_base()))

    @unittest.skipUnless(_init_ckpt() is not None, "RoboCasa DiT4DiT checkpoint not available")
    def test_warm_start_loads_every_key(self):
        header = _read_header()
        self.assertIsNone(self.cfg.model.name_mapping)
        model = _build_vla(self.cfg.model)
        state = model.state_dict()
        self.assertTrue(all(p.is_meta for p in model.parameters()))
        missing = set(state) - set(header)
        unexpected = set(header) - set(state)
        self.assertEqual(missing, CACHE_KEYS)       # the only keys the RoboCasa ckpt lacks
        self.assertEqual(unexpected, set())
        mismatched = {k: (tuple(state[k].shape), header[k][0]) for k in header
                      if tuple(state[k].shape) != header[k][0]}
        self.assertEqual(mismatched, {})

        # Same load path as BaseVLA.from_pretrained (name_mapping=None -> load_state_dict), with
        # meta stand-ins of the header's shapes/dtypes: strict passes (overlay tolerates exactly
        # the 3 cache buffers), and no checkpoint tensor is downcast.
        fake = {k: torch.empty(shape, dtype=dtype, device="meta") for k, (shape, dtype) in header.items()}
        result = model.load_state_dict(fake, strict=True)
        self.assertEqual((list(result.missing_keys), list(result.unexpected_keys)), ([], []))
        for name, param in model.named_parameters():
            self.assertEqual(param.dtype, header[name][1], name)

    @unittest.skipUnless(_init_ckpt() is not None, "RoboCasa DiT4DiT checkpoint not available")
    def test_strict_warm_start_raises_on_missing_transformer_key(self):
        # BaseVLA.from_pretrained with name_mapping=None hands the loaded dict to
        # _load_unmapped_pretrained_weights -> load_state_dict(strict=self.strict_mapping).
        # Drive that exact path with meta stand-ins of the header (no tensor data read).
        header = _read_header()
        fake = {k: torch.empty(shape, dtype=dtype, device="meta") for k, (shape, dtype) in header.items()}

        model = _build_vla(self.cfg.model)
        self.assertTrue(model.strict_mapping)
        model._load_unmapped_pretrained_weights(dict(fake))   # full RoboCasa set: loads cleanly

        dropped = sorted(k for k in fake if k.startswith("vlm_backbone.transformer."))[0]
        partial = {k: v for k, v in fake.items() if k != dropped}
        model = _build_vla(self.cfg.model)
        with self.assertRaisesRegex(RuntimeError, "Missing key"):
            model._load_unmapped_pretrained_weights(partial)

    def test_training_transformer_keeps_fp32_warm_start_values(self):
        # Tiny synthetic check of the real load/cast path (DiT4DiTVLA.load_state_dict casts every
        # value to the meta-built target dtype): fp32 values that bf16 cannot represent.
        model = _build_vla(self.cfg.model)
        state = model.state_dict()
        tr_keys = sorted((k for k in state if k.startswith("vlm_backbone.transformer.")),
                         key=lambda k: state[k].numel())[:3]
        head_key = min((k for k in state if k.startswith("vla_head.")), key=lambda k: state[k].numel())
        gen = torch.Generator().manual_seed(0)
        values = {k: torch.randn(tuple(state[k].shape), generator=gen, dtype=torch.float32) * 0.1 + 1e-3
                  for k in tr_keys + [head_key]}
        for v in values.values():
            self.assertFalse(torch.equal(v, v.to(torch.bfloat16).float()))   # not bf16-representable

        model.load_state_dict(dict(values), strict=False)
        params = dict(model.named_parameters())
        for k, v in values.items():
            self.assertEqual(params[k].dtype, torch.float32, k)
            self.assertTrue(torch.equal(params[k].detach(), v), k)
        # The runner's pre_fsdp_param_dtype='fp32' unification is then a no-op for these params,
        # while the frozen, FSDP-ignored text encoder / VAE stay bf16.
        for sub in ("text_encoder", "vae"):
            dts = {p.dtype for p in getattr(model.vlm_backbone, sub).parameters()}
            self.assertEqual(dts, {torch.bfloat16}, sub)

        # Control: the bf16 inference model rounds the same values (serving casts anyway).
        inf = _build_vla(self.cfg.inference_model)
        self.assertIsNone(inf.vlm_backbone.text_encoder)
        inf.load_state_dict({k: v for k, v in values.items() if k in tr_keys}, strict=False)
        inf_params = dict(inf.named_parameters())
        for k in tr_keys:
            self.assertEqual(inf_params[k].dtype, torch.bfloat16, k)
            self.assertFalse(torch.equal(inf_params[k].detach().float(), values[k]), k)


if __name__ == "__main__":
    unittest.main()
