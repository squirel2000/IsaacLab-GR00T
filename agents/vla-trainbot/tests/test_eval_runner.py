import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "web"))

import eval_runner


class FakePlugin:
    """Small stand-in for the TrainingPlugin shape (see test_training_plugin.py's
    FakePlugin) — enough of eval_runner's surface for build_eval_config/run."""
    name = "fake_model"

    def eval_client_config(self):
        return Path("agents/evalbot/harness/configs/fake_model_openarm_o6.json")


class TestParseEvalLog(unittest.TestCase):
    def test_counts_success_and_rate(self):
        log = (
            "Episode 0 finished after 120 steps (Success: True, Terminated: tensor([True]), Truncated: tensor([False]))\n"
            "some unrelated line\n"
            "Episode 1 finished after 400 steps (Success: False, Terminated: tensor([False]), Truncated: tensor([True]))\n"
            "Episode 2 finished after 90 steps (Success: True, Terminated: tensor([True]), Truncated: tensor([False]))\n"
        )
        r = eval_runner.parse_eval_log(log)
        self.assertEqual(r["n"], 3)
        self.assertEqual(r["success"], 2)
        self.assertAlmostEqual(r["rate"], 2 / 3)

    def test_empty_log(self):
        self.assertEqual(eval_runner.parse_eval_log(""), {"n": 0, "success": 0, "rate": 0.0})


class TestBuildEvalConfig(unittest.TestCase):
    def test_one_run_points_at_checkpoint(self):
        import yaml
        cfg = {"eval": {"smoke_episodes": 50}}
        plugin = FakePlugin()
        spec = yaml.safe_load(
            eval_runner.build_eval_config(cfg, "/data/ckpt/gr00t/myrun", "myrun", plugin))
        self.assertEqual(spec["defaults"]["target"], 50)
        self.assertTrue(spec["defaults"]["headless"])
        self.assertEqual(len(spec["runs"]), 1)
        self.assertEqual(spec["runs"][0]["checkpoint"], "/data/ckpt/gr00t/myrun")
        self.assertEqual(spec["runs"][0]["tag"], "myrun")
        self.assertEqual(spec["runs"][0]["policy"], plugin.name)
        self.assertEqual(spec["runs"][0]["config"], str(plugin.eval_client_config()))

    def test_multitask_overridable_defaults_true(self):
        # Same bug/fix as local_eval.py's LOCAL_EVAL stage (found live 2026-09-19): a
        # hardcoded "multitask": True crashes evalbot's gr00t_infer_agent.py on
        # single-task scenes (e.g. pour-water) that lack the can-sorting-specific
        # target_object_color obs key.
        import yaml
        plugin = FakePlugin()
        default_spec = yaml.safe_load(
            eval_runner.build_eval_config({"eval": {}}, "/ckpt", "run1", plugin))
        self.assertTrue(default_spec["defaults"]["multitask"])

        pourwater_spec = yaml.safe_load(eval_runner.build_eval_config(
            {"eval": {"multitask": False}}, "/ckpt", "run1", plugin))
        self.assertFalse(pourwater_spec["defaults"]["multitask"])

    def test_pov_list_overridable_defaults_head_only(self):
        # Same bug/fix as local_eval.py's LOCAL_EVAL stage (found live 2026-09-19).
        import yaml
        plugin = FakePlugin()
        default_spec = yaml.safe_load(
            eval_runner.build_eval_config({"eval": {}}, "/ckpt", "run1", plugin))
        self.assertEqual(default_spec["defaults"]["pov_list"], ["head"])

        pourwater_spec = yaml.safe_load(eval_runner.build_eval_config(
            {"eval": {"pov_list": ["head", "wrist_L", "wrist_R"]}}, "/ckpt", "run1", plugin))
        self.assertEqual(pourwater_spec["defaults"]["pov_list"], ["head", "wrist_L", "wrist_R"])


class TestSkipWhenDisabled(unittest.TestCase):
    def test_run_noops_and_records_skip(self):
        rec = {}

        class FakeState:
            profile = "gr00t_n17"
            def get(self, *a, **k):
                return None
            def record_outputs(self, **kw):
                rec.update(kw)

        # eval.enabled false -> must return immediately (no network) and record the skip.
        eval_runner.run({"eval": {"enabled": False}}, FakeState(), FakePlugin())
        self.assertTrue(rec.get("eval_skipped"))


if __name__ == "__main__":
    unittest.main()
