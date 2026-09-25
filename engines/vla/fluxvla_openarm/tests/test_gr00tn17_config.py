import unittest
from pathlib import Path

from mmengine import Config

CFG = Path(__file__).resolve().parents[1] / "configs" / "gr00tn17_openarm_o6_pourwater.py"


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
