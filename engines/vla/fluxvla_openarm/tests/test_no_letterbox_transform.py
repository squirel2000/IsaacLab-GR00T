"""The overlay's no-letterbox N1.7 image augmentation must reproduce Isaac-GR00T's
`letter_box_transform=False` pipeline (the baseline checkpoint's setting), while FluxVLA's
own GrootN17ImageAugmentation hard-codes LetterBoxPad (the pre-f72a861 upstream behaviour).

Run: PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" conda run -n fluxvla python engines/vla/fluxvla_openarm/tests/test_no_letterbox_transform.py -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import torch

# Same CPU-only shim as tools/smoke_dataloader.py: fluxvla's radio_model.py probes the GPU
# compute capability at import time.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OVERLAY))

from fluxvla.transforms.groot_n17_albumentations import build_image_transformations  # noqa: E402
from fluxvla_ext.no_letterbox import build_image_transformations_no_letterbox  # noqa: E402

KW = dict(image_target_size=(256, 256), image_crop_size=(230, 230), random_rotation_angle=None,
          color_jitter_params=dict(brightness=0.3, contrast=0.4, saturation=0.5, hue=0.08),
          shortest_image_edge=256, crop_fraction=0.95)


def frame(h=480, w=640):
    rng = np.random.default_rng(0)
    return rng.integers(0, 255, (h, w, 3), dtype=np.uint8)


class NoLetterboxTest(unittest.TestCase):
    def test_upstream_fluxvla_letterboxes_to_square(self):
        _, ev = build_image_transformations(**KW)
        self.assertEqual(ev(image=frame())["image"].shape[:2], (256, 256))

    def test_eval_keeps_aspect_ratio_like_isaac_gr00t(self):
        _, ev = build_image_transformations_no_letterbox(**KW)
        out = ev(image=frame())["image"]
        # 480x640 -> shortest edge 256 (256x341) -> 0.95 center crop -> shortest edge 256.
        self.assertEqual(out.shape[0], 256)
        self.assertGreater(out.shape[1], 330)
        self.assertEqual(int((out.reshape(-1, 3).sum(1) == 0).sum()), 0,
                         "no black letterbox rows/cols expected")

    def test_train_has_no_letterbox_and_keeps_jitter(self):
        tr, _ = build_image_transformations_no_letterbox(**KW)
        names = [type(t).__name__ for t in tr.transforms]
        self.assertNotIn("LetterBoxPad", names)
        self.assertEqual(names[:3], ["SmallestMaxSize", "FractionalRandomCrop", "SmallestMaxSize"])
        self.assertIn("ColorJitter", names)

    def test_registered_augmentation_uses_no_letterbox_transforms(self):
        from fluxvla.engines import build_transform_from_cfg  # registry lookup
        import fluxvla_ext.no_letterbox  # noqa: F401  (registers the class)
        from mmengine import Config
        cfg = Config.fromfile(str(OVERLAY / "configs" / "gr00tn17_openarm_o6_pourwater.py"))
        aug_types = [t.type for t in cfg.train_dataloader.dataset.datasets[0].transforms
                     if "ImageAugmentation" in t.type]
        inf_types = [t.type for t in cfg.inference.dataset.transforms if "ImageAugmentation" in t.type]
        self.assertEqual(aug_types, ["GrootN17ImageAugmentationNoLetterbox"])
        self.assertEqual(inf_types, ["GrootN17ImageAugmentationNoLetterbox"])
        aug_cfg = [t for t in cfg.inference.dataset.transforms if "ImageAugmentation" in t.type][0]
        aug = build_transform_from_cfg(aug_cfg)
        self.assertEqual(aug.eval_image_transform(image=frame())["image"].shape[0], 256)
        self.assertGreater(aug.eval_image_transform(image=frame())["image"].shape[1], 330)

    def test_uses_resolved_metadata_processor_kwargs_not_raw_kwargs(self):
        """Review M6: sizes must come from resolve_groot_n17_metadata (as the parent's do), so a
        processor_path whose processor_config differs from the raw kwargs cannot diverge."""
        from unittest import mock
        import importlib
        qvai = importlib.import_module("fluxvla.transforms.qwen_vl_action_inputs")
        from fluxvla_ext.no_letterbox import GrootN17ImageAugmentationNoLetterbox
        real = qvai.resolve_groot_n17_metadata

        def resolved_differently(*args, **kwargs):
            meta = real(*args, **kwargs)
            meta = dict(meta)
            meta["processor_kwargs"] = dict(meta["processor_kwargs"], shortest_image_edge=128)
            return meta

        from mmengine import Config
        cfg = Config.fromfile(str(OVERLAY / "configs" / "gr00tn17_openarm_o6_pourwater.py"))
        aug_cfg = [t for t in cfg.inference.dataset.transforms if "ImageAugmentation" in t.type][0]
        pk = aug_cfg.processor_kwargs.to_dict()
        self.assertEqual(pk["shortest_image_edge"], 256)     # raw kwargs say 256 ...
        with mock.patch.object(qvai, "resolve_groot_n17_metadata", resolved_differently):
            aug = GrootN17ImageAugmentationNoLetterbox(
                embodiment_tag="openarm_o6", train_mode=False, processor_kwargs=pk)
        # ... but the resolved metadata (what the parent class builds from) says 128
        self.assertEqual(aug.eval_image_transform(image=frame())["image"].shape[0], 128)


if __name__ == "__main__":
    unittest.main()
