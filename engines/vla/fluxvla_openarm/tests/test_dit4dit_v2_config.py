"""DiT4DiT pour-water v2 config: v1 + train-only AugVideo + train-only StateDropout + 20K schedule.

Checks the approved v2 recipe values (task-v2-brief.md), that the ONLY differences from v1 are
those, that the inference side is structurally identical to v1, and that the train image
pipeline applies one crop/jitter per sample shared by all 9 frames x 3 views.

CPU only, no weights. Run:
    PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_dit4dit_v2_config.py -v
"""
import os
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch
from mmengine import Config

# Same CPU-only shim as test_dit4dit_config.py / tools/smoke_dataloader.py.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
CFG_V1 = OVERLAY / "configs" / "dit4dit_openarm_o6_pourwater.py"
CFG_V2 = OVERLAY / "configs" / "dit4dit_openarm_o6_pourwater_v2.py"
_ENV_KEYS = ("FLUXVLA_OPENARM_DATASET", "FLUXVLA_OPENARM_MAX_STEPS", "FLUXVLA_DIT4DIT_INIT",
             "FLUXVLA_COSMOS_BASE", "FLUXVLA_DIT4DIT_BS", "FLUXVLA_DIT4DIT_GRAD_CKPT")

AUG_VIDEO = dict(type="AugVideo", crop_scale=(0.9, 1.0), brightness_range=(0.8, 1.2),
                 contrast_range=(0.8, 1.2), saturation_range=(0.8, 1.2), hue_delta=0.05,
                 prob=1.0)
STATE_DROPOUT = dict(type="StateDropout", keys=("states",), prob=0.2)
V2_ONLY = ("AugVideo", "StateDropout")


def _load(path, **env):
    clean = {k: v for k, v in os.environ.items() if k not in _ENV_KEYS}
    clean.update(env)
    with mock.patch.dict(os.environ, clean, clear=True):
        return Config.fromfile(str(path))


def _plain(obj):
    """Config/ConfigDict -> plain python, tuples as lists (mmengine keeps tuples, JSON-like compare)."""
    if hasattr(obj, "to_dict"):
        obj = obj.to_dict()
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


def _types(transforms):
    return [t["type"] for t in transforms]


def _train_transforms(cfg):
    return cfg.train_dataloader.dataset.datasets[0].transforms


class LazyImportDetectionTest(unittest.TestCase):
    def test_v2_config_is_not_lazy_even_when_stdlib_looks_foreign(self):
        import mmengine.config.config as mm_config
        with mock.patch.object(mm_config, "_is_builtin_module",
                               lambda name: name.startswith("mmengine.config")):
            self.assertFalse(Config._is_lazy_import(str(CFG_V2)))


class DiT4DiTV2RecipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v1 = _load(CFG_V1)
        cls.v2 = _load(CFG_V2)

    def test_schedule_and_checkpointing(self):
        r = self.v2.runner
        self.assertEqual(r.max_steps, 20000)
        self.assertEqual(r.lr_scheduler.warmup_steps, 1000)
        self.assertEqual(r.lr_scheduler.type, "linear-warmup+cosine-decay")
        self.assertEqual(r.lr_scheduler.min_lr, 5e-7)
        self.assertEqual(r.save_iter_interval, 2000)
        self.assertEqual(r.max_keep_ckpts, 5)
        self.assertEqual(_load(CFG_V2, FLUXVLA_OPENARM_MAX_STEPS="123").runner.max_steps, 123)

    def test_unchanged_recipe_items(self):
        c = self.v2
        opt = c.runner.optimizer
        self.assertEqual(opt.lr, 3e-5)
        self.assertEqual(dict(opt.paramwise_learning_rate),
                         {"vlm_backbone.transformer": 1e-5, "vla_head": 1e-4})
        self.assertEqual(c.model.vla_head.diffusion_model_cfg.dropout, 0.2)
        self.assertEqual(c.train_dataloader.per_device_batch_size, 4)
        self.assertTrue(c.runner.enable_gradient_checkpointing)
        bb = c.model.vlm_backbone
        self.assertTrue(bb.trainable)
        self.assertEqual(list(bb.frozen_submodules), ["text_encoder", "vae"])
        self.assertFalse(c.model.freeze_vlm_backbone)
        self.assertEqual(bb.transformer_torch_dtype, "fp32")
        self.assertFalse(bb.drop_text_encoder)
        self.assertTrue(c.model.strict_mapping)
        self.assertIsNone(c.model.name_mapping)
        self.assertEqual(c.model.pretrained_name_or_path,
                         "./checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/"
                         "step-200000-epoch-01-loss=0.0678.safetensors")
        self.assertTrue(c.inference_model.vlm_backbone.drop_text_encoder)
        self.assertIsNone(c.inference_model.vlm_backbone.transformer_torch_dtype)

    def test_model_and_inference_identical_to_v1(self):
        self.assertEqual(_plain(self.v2.model), _plain(self.v1.model))
        self.assertEqual(_plain(self.v2.inference_model), _plain(self.v1.inference_model))
        # The whole serve-side pipeline (transforms + denormalization): no aug, no dropout.
        self.assertEqual(_plain(self.v2.inference), _plain(self.v1.inference))
        for t in _types(self.v2.inference.dataset.transforms):
            self.assertNotIn(t, V2_ONLY)

    def test_runner_differs_from_v1_only_in_the_schedule(self):
        r1, r2 = _plain(self.v1.runner), _plain(self.v2.runner)
        for r in (r1, r2):
            for key in ("max_steps", "save_iter_interval", "max_keep_ckpts"):
                r.pop(key)
            r["lr_scheduler"].pop("warmup_steps")
        self.assertEqual(r1, r2)

    def test_dataloader_differs_from_v1_only_by_the_two_train_transforms(self):
        d1, d2 = _plain(self.v1.train_dataloader), _plain(self.v2.train_dataloader)
        t2 = d2["dataset"]["datasets"][0].pop("transforms")
        t1 = d1["dataset"]["datasets"][0].pop("transforms")
        self.assertEqual(d1, d2)
        self.assertEqual([t for t in t2 if t["type"] not in V2_ONLY], t1)
        self.assertEqual(sorted(t["type"] for t in t2 if t["type"] in V2_ONLY), sorted(V2_ONLY))

    def test_aug_video_values_and_placement(self):
        transforms = _train_transforms(self.v2)
        types = _types(transforms)
        self.assertEqual(types.count("AugVideo"), 1)
        aug = transforms[types.index("AugVideo")]
        self.assertEqual(_plain(aug), _plain(AUG_VIDEO))
        # On the resized, [0, 1] float32 flattened-CHW [27, 224, 224] stack: after the shared
        # resize+normalize, before PrepareVideo tiles/reorders it.
        self.assertEqual(types.index("AugVideo"), types.index("NormalizeImages") + 1)
        self.assertEqual(types.index("PrepareVideo"), types.index("AugVideo") + 1)

    def test_state_dropout_values_and_placement(self):
        transforms = _train_transforms(self.v2)
        types = _types(transforms)
        self.assertEqual(types.count("StateDropout"), 1)
        sd = transforms[types.index("StateDropout")]
        self.assertEqual(_plain(sd), _plain(STATE_DROPOUT))
        # Right after SinCosKeys: zeroing the raw angles would encode a real pose.
        self.assertEqual(types.index("StateDropout"), types.index("SinCosKeys") + 1)
        self.assertLess(types.index("StateDropout"), types.index("NormalizeStatesAndActions"))

    def test_overlay_registers_state_dropout(self):
        from fluxvla.engines import TRANSFORMS
        self.assertIsNotNone(TRANSFORMS.get("StateDropout"))


class DiT4DiTV2ImagePipelineTest(unittest.TestCase):
    """The train image steps (ResizeImages -> NormalizeImages -> AugVideo -> PrepareVideo) built
    from the v2 config, on a synthetic 3-view x 9-frame window of 480x640 uint8 frames."""

    @classmethod
    def setUpClass(cls):
        from fluxvla.engines import build_transform_from_cfg
        v2 = _load(CFG_V2)
        transforms = _train_transforms(v2)
        types = _types(transforms)
        steps = transforms[types.index("ResizeImages"):types.index("PrepareVideo") + 1]
        assert _types(steps) == ["ResizeImages", "NormalizeImages", "AugVideo", "PrepareVideo"], \
            _types(steps)
        cls.steps = [build_transform_from_cfg(_plain(t)) for t in steps]
        no_aug = [t for t in steps if t["type"] != "AugVideo"]
        cls.no_aug_steps = [build_transform_from_cfg(_plain(t)) for t in no_aug]

    @staticmethod
    def _frame(seed=0):
        rng = np.random.default_rng(seed)
        yy, xx = np.mgrid[0:480, 0:640]
        frame = ((xx * 0.37 + yy * 0.21) % 256)[..., None] + rng.integers(-40, 40, (480, 640, 3))
        return np.clip(frame, 0, 255).astype(np.uint8).transpose(2, 0, 1)     # CHW

    def _run(self, steps, frames, seed):
        np.random.seed(seed)
        torch.manual_seed(seed)
        data = {"images": [f.copy() for f in frames]}
        for step in steps:
            data = step(data)
        return np.asarray(data["images"])

    def test_output_shape_dtype_and_range(self):
        frames = [self._frame(i) for i in range(27)]
        out = self._run(self.steps, frames, seed=0)
        self.assertEqual(out.shape, (3, 9, 224, 672))
        self.assertEqual(out.dtype, np.float32)
        # Cosmos25Backbone maps [0, 1] -> [-1, 1] only when video.min() >= 0.
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)

    def test_one_crop_and_jitter_shared_by_all_frames_and_views(self):
        # 27 identical input frames: a per-frame or per-view draw would make them differ.
        frames = [self._frame(0)] * 27
        out = self._run(self.steps, frames, seed=3)                           # [3, 9, 224, 672]
        tiles = out.reshape(3, 9, 224, 3, 224)
        ref = tiles[:, 0, :, 0, :]
        for t in range(9):
            for v in range(3):
                np.testing.assert_array_equal(tiles[:, t, :, v, :], ref)
        # ... and the augmentation actually did something.
        clean = self._run(self.no_aug_steps, frames, seed=3)
        self.assertGreater(float(np.abs(out - clean).max()), 0.05)

    def test_augmentation_varies_across_samples(self):
        frames = [self._frame(0)] * 27
        a = self._run(self.steps, frames, seed=1)
        b = self._run(self.steps, frames, seed=2)
        self.assertGreater(float(np.abs(a - b).mean()), 1e-3)



class SmokeToolHelpersTest(unittest.TestCase):
    """tools/smoke_dataloader.py's v2 additions (state-dropout rate check, PNG tile)."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("smoke_dataloader_under_test",
                                                      OVERLAY / "tools" / "smoke_dataloader.py")
        cls.smoke = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.smoke)

    def test_state_dropout_prob_is_read_from_the_train_pipeline(self):
        self.assertEqual(self.smoke._state_dropout_prob(_load(CFG_V2)), 0.2)
        self.assertIsNone(self.smoke._state_dropout_prob(_load(CFG_V1)))

    def test_rate_check(self):
        check = self.smoke._check_state_dropout_rate
        check(60, 300, 0.2)
        check(0, 300, None)
        with self.assertRaises(AssertionError):
            check(3, 300, 0.2)
        with self.assertRaises(AssertionError):
            check(1, 300, None)       # all-zero states without a StateDropout

    def test_first_last_tile(self):
        video = np.zeros((3, 9, 4, 6), dtype=np.float32)
        video[:, 0] = 1.0
        tile = self.smoke.first_last_tile(video)
        self.assertEqual((tile.shape, tile.dtype), ((8, 6, 3), np.uint8))
        self.assertTrue(np.all(tile[:4] == 255) and np.all(tile[4:] == 0))


if __name__ == "__main__":
    unittest.main()
