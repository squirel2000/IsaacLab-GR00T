# agents/vla-trainbot/tests/test_gr00t_n17_plugin.py
"""Unit tests for the gr00t_n17 TrainingPlugin — the pure (no-network) methods only."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "shared" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "models" / "gr00t_n17"))

import plugin as gr00t_plugin


class PluginNameTests(unittest.TestCase):
    def test_name_matches_evalbot_policy_registry_not_the_model_dir(self):
        # Real bug found live (2026-09-19): agents/evalbot/harness/utils/
        # policy_client_factory.py only registers "gr00t" (one adapter across N1.5/N1.6/
        # N1.7, differentiated via eval_client_config()'s own "version" field) -- it does
        # NOT know "gr00t_n17" (that's the models/ dir name, a separate concept used for
        # --model selection). plugin.name feeds directly into eval_runner.py/
        # local_eval.py's "policy" field, so it must be "gr00t".
        self.assertEqual(gr00t_plugin.Plugin.name, "gr00t")


class BuildTrainCommandTests(unittest.TestCase):
    def test_substitutes_placeholders(self):
        p = gr00t_plugin.Plugin()
        cfg = {
            "dataset_path": "/data/VLA/datasets/foo",
            "output_dir": "/data/VLA/experiments/foo-run",
            "max_steps": 300000,
            "gpu": 0,
            "train_cmd_template": (
                "CUDA_VISIBLE_DEVICES={gpu} DATASET_PATH={dataset_path} "
                "OUTPUT_DIR={output_dir} MAX_STEPS={max_steps}"
            ),
        }
        cmd = p.build_train_command(cfg, Path("/data/VLA/datasets/foo"))
        self.assertIn("DATASET_PATH=/data/VLA/datasets/foo", cmd)
        self.assertIn("OUTPUT_DIR=/data/VLA/experiments/foo-run", cmd)
        self.assertIn("MAX_STEPS=300000", cmd)
        self.assertNotIn("{gpu}", cmd)   # every placeholder substituted

    def test_missing_template_raises(self):
        p = gr00t_plugin.Plugin()
        with self.assertRaises(SystemExit):
            p.build_train_command({}, Path("/tmp"))


class ParseProgressLineTests(unittest.TestCase):
    def test_parses_loss_line(self):
        p = gr00t_plugin.Plugin()
        rec = p.parse_progress_line("{'loss': 0.4821, 'grad_norm': 1.02, 'learning_rate': 1e-4}")
        self.assertAlmostEqual(rec["loss"], 0.4821)
        self.assertAlmostEqual(rec["lr"], 1e-4)
        self.assertAlmostEqual(rec["grad_norm"], 1.02)

    def test_non_progress_line_returns_none(self):
        p = gr00t_plugin.Plugin()
        self.assertIsNone(p.parse_progress_line("some unrelated log line"))


class ResolveBestCheckpointTests(unittest.TestCase):
    def test_picks_named_max_steps_checkpoint(self, tmp_path=None):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            (run_dir / "checkpoint-150000").mkdir()
            (run_dir / "checkpoint-300000").mkdir()
            p = gr00t_plugin.Plugin()
            p._max_steps = 300000
            got = p.resolve_best_checkpoint(run_dir)
            self.assertEqual(got.name, "checkpoint-300000")

    def test_raises_if_called_before_max_steps_is_set(self):
        p = gr00t_plugin.Plugin()   # fresh instance: _max_steps still None
        with self.assertRaises(SystemExit):
            p.resolve_best_checkpoint(Path("/tmp/some_run_dir"))


class PrepareDatasetCallsReuseCheckTests(unittest.TestCase):
    def test_prepare_dataset_checks_pegasus_before_returning_path(self):
        p = gr00t_plugin.Plugin()
        fake_session = object()
        with mock.patch("plugin.dataset_fetch.ensure_dataset_on_pegasus",
                        return_value="/data/VLA/datasets/pour_water") as m_fetch:
            result = p.prepare_dataset("pour_water", {
                "dataset_path": "/data/VLA/datasets/pour_water",
                "h100_datasets_dir": "/data/VLA/datasets",
            }, s=fake_session)
        m_fetch.assert_called_once_with(fake_session, "pour_water",
                                        {"h100_datasets_dir": "/data/VLA/datasets"}, {})
        self.assertEqual(result, Path("/data/VLA/datasets/pour_water"))
