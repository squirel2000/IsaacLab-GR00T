import unittest
from pathlib import Path

import torch
from mmengine import Config

# The config imports fluxvla_ext (-> fluxvla) at parse time; fluxvla's radio_model.py probes the
# GPU compute capability at import, so CPU-only runs need the same shim as tools/smoke_dataloader.py.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

CFG = Path(__file__).resolve().parents[1] / "configs" / "gr00tn17_openarm_o6_pourwater.py"


class LazyImportDetectionTest(unittest.TestCase):
    def test_config_is_not_lazy_even_when_stdlib_looks_foreign(self):
        # On Pegasus the venv's Python is uv-managed: its stdlib lives outside both the venv
        # prefix and the system prefix, so mmengine's _is_builtin_module() calls json/os
        # "non-builtin" and a top-level `import json` flips the file into lazy-import mode
        # (ConfigParsingError: `_base_` inheritance chain type mismatch). Simulate that.
        from unittest import mock
        import mmengine.config.config as mm_config
        with mock.patch.object(mm_config, "_is_builtin_module",
                               lambda name: name.startswith("mmengine.config")):
            self.assertFalse(Config._is_lazy_import(str(CFG)))


class Gr00tN17ConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config.fromfile(str(CFG))

    def test_recipe_matches_baseline(self):
        c = self.cfg
        self.assertEqual(c.runner.optimizer.lr, 5e-5)
        self.assertEqual(c.runner.optimizer.weight_decay, 1e-5)
        self.assertEqual(c.runner.lr_scheduler.warmup_ratio, 0.05)
        self.assertEqual(c.train_dataloader.per_device_batch_size * c.runner.grad_accumulation_steps, 32)
        self.assertTrue(c.model.freeze_vlm_backbone)
        self.assertTrue(c.model.vlm_backbone.load_bf16)
        self.assertTrue(c.runner.keep_params_fp32)   # fp32 head masters; frozen bf16 backbone is FSDP-ignored
        self.assertEqual(c.model.type, "GrootN17VLABf16FrozenBackbone")
        self.assertEqual(c.inference_model.type, "GrootN17VLABf16FrozenBackbone")
        self.assertEqual(c.runner.max_steps, 150000)
        self.assertEqual(c.model.state_dropout_prob, 0.2)
        self.assertEqual(c.train_dataloader.dataset.datasets[0].train_episode_fraction, 0.9)

    def test_embodiment_and_statistics(self):
        pk = self.cfg.model.processor_kwargs
        self.assertEqual(pk.embodiment_id_mapping, {"openarm_o6": 10})
        rel = pk.statistics["openarm_o6"]["relative_action"]["left_arm"]["min"]
        self.assertEqual((len(rel), len(rel[0])), (40, 7))
        act = pk.modality_configs["openarm_o6"]["action"]
        self.assertEqual(act["delta_indices"], list(range(40)))
        self.assertEqual([a["rep"] for a in act["action_configs"]],
                         ["RELATIVE", "RELATIVE", "ABSOLUTE", "ABSOLUTE"])

    def test_train_dataset_reads_our_view(self):
        ds = self.cfg.train_dataloader.dataset.datasets[0]
        self.assertEqual(ds.action_key, "action")
        proc = ds.transforms[0]
        self.assertEqual(proc.video_keys, ["observation.images.head", "observation.images.wrist_L",
                                           "observation.images.wrist_R"])
        rel = [t for t in ds.transforms if t.type == "RelativeActions"][0]
        self.assertEqual(rel.mask, [True] * 14 + [False] * 12)

    def test_inference_contract_matches_adapter(self):
        inf = self.cfg.inference
        self.assertEqual(inf.dataset.img_keys, ["camera_head", "camera_wrist_L", "camera_wrist_R"])
        self.assertEqual(inf.dataset.embodiment_id, 10)
        self.assertEqual(inf.denormalize_action.action_dim, 26)
        self.assertEqual(inf.denormalize_action.delta_action_mask, [True] * 14 + [False] * 12)
        self.assertEqual(inf.denormalize_action.statistic_name, "openarm_o6_pourwater")
        self.assertEqual(inf.dataset.statistic_name, "openarm_o6_pourwater")


if __name__ == "__main__":
    unittest.main()
