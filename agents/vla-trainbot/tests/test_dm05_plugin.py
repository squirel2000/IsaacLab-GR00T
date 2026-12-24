# agents/vla-trainbot/tests/test_dm05_plugin.py
"""Unit tests for the dm05 TrainingPlugin — the pure (no-network) methods only."""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "shared" / "tools" / "common"))

# NOTE: loaded under a name other than the generic "plugin" (via spec_from_file_location,
# not `sys.path.insert` + `import plugin`) on purpose. models/gr00t_n17/plugin.py and
# models/dm05/plugin.py are BOTH literally named `plugin.py`, and
# tests/test_gr00t_n17_plugin.py does a bare `import plugin as gr00t_plugin`. Running the
# full suite via `unittest discover` loads every test module into the SAME process, so a
# bare `import plugin` here would collide with that one through the shared
# `sys.modules["plugin"]` cache -- whichever test file imports first "wins" the name and
# the other silently gets the wrong model's plugin (observed: this caused
# test_gr00t_n17_plugin's tests to run against dm05's Plugin instead of gr00t's). The
# production path (training_plugin.load_plugin) avoids this via `importlib.reload`, which
# re-resolves the module against `sys.path` at reload time -- but replicating that here
# would still depend on import order across two independently-owned test files. Loading
# by explicit file path under a private module name sidesteps the shared-name collision
# entirely, regardless of run order or which other test files are discovered alongside it.
_PLUGIN_PATH = Path(__file__).resolve().parent.parent / "models" / "dm05" / "plugin.py"
_spec = importlib.util.spec_from_file_location("dm05_plugin_under_test", _PLUGIN_PATH)
dm05_plugin = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = dm05_plugin
_spec.loader.exec_module(dm05_plugin)


class BuildTrainCommandTests(unittest.TestCase):
    def test_wraps_launch_lora_with_positional_args(self):
        p = dm05_plugin.Plugin()
        cfg = {
            "dataset_name": "openarm_o6_pourwater",
            "output_dir": "/data/VLA/tingying/dm05_runs/pourwater_lora_3cam",
            "num_steps": 30000,
            "save_steps": 5000,
            "nproc_per_node": 1,
            "opendm_repo": "/data/VLA/tingying/opendm",
            "image_dir": "/data/VLA/tingying/datasets/pourwater/",
            "opendm_data_path": "/data/VLA/tingying/dm05_dataset_configs",
        }
        cmd = p.build_train_command(cfg, Path("/data/VLA/tingying/datasets/pour_water"))
        self.assertIn("launch_lora.sh", cmd)
        self.assertIn("openarm_o6_pourwater", cmd)
        self.assertIn("30000", cmd)
        self.assertIn("5000", cmd)


class ResolveBestCheckpointTests(unittest.TestCase):
    def test_lora_checkpoint_is_the_output_dir_itself(self):
        # LoRA runs write directly into output_dir (no nested checkpoint-<N>/ the way
        # HF-Trainer full fine-tunes do) -- confirm this against launch_lora.sh's own
        # --trainer-config.output-dir usage (it's the sole, final destination).
        p = dm05_plugin.Plugin()
        run_dir = Path("/data/VLA/tingying/dm05_runs/pourwater_lora_3cam")
        self.assertEqual(p.resolve_best_checkpoint(run_dir), run_dir)


class EvalClientConfigTests(unittest.TestCase):
    def test_points_at_existing_dm05_config(self):
        p = dm05_plugin.Plugin()
        self.assertEqual(str(p.eval_client_config()),
                         "agents/evalbot/harness/configs/dm05_openarm_o6.json")


class ParseProgressLineTests(unittest.TestCase):
    """OpenDM's DMTrainer (engines/vla/opendm/opendm/trainer/trainer.py) subclasses
    transformers.Trainer and only overrides log() to inject `step` and its own
    loss_cache (*_loss) keys into the SAME `logs` dict before calling super().log() --
    it never calls print()/logger for per-step progress itself. That dict is then
    printed verbatim by transformers' stock ProgressCallback.on_log() (site-packages
    transformers/trainer_callback.py) as `training_bar.write(str(shallow_logs))`, with
    float values formatted via Python's `.4g`. This is the identical HF-Trainer
    dict-repr line GR00T's plugin already parses, just with an extra 'step' key
    included directly in the dict (harmless -- the existing regexes don't look for it
    there) and unchanged field names for loss/grad_norm/learning_rate/eval_loss."""

    def test_parses_a_real_opendm_style_log_line(self):
        p = dm05_plugin.Plugin()
        line = "{'loss': 1.234, 'grad_norm': 0.5678, 'learning_rate': 9.5e-06, 'step': 10, 'epoch': 0.03}"
        result = p.parse_progress_line(line)
        self.assertEqual(result["loss"], 1.234)
        self.assertEqual(result["lr"], 9.5e-06)
        self.assertEqual(result["grad_norm"], 0.5678)

    def test_parses_the_tqdm_progress_bar_line_separately(self):
        p = dm05_plugin.Plugin()
        line = " 10%|#         | 10/100 [00:05<00:45,  2.00it/s]"
        result = p.parse_progress_line(line)
        self.assertIsNone(result)  # no loss/eval_loss on this line -> no progress signal

    def test_parses_eval_loss_line(self):
        p = dm05_plugin.Plugin()
        line = "{'eval_loss': 0.4321, 'step': 20, 'epoch': 0.06}"
        result = p.parse_progress_line(line)
        self.assertEqual(result["eval_loss"], 0.4321)

    def test_non_progress_line_returns_none(self):
        p = dm05_plugin.Plugin()
        self.assertIsNone(p.parse_progress_line("Saving checkpoint at step 10"))


class PrepareDatasetUploadsConfigTests(unittest.TestCase):
    def test_uploads_dataset_registration_once(self):
        # NOTE: patched via dm05_plugin.pg/dm05_plugin.convert (mock.patch.object on the names
        # this test file already imported), not string targets like "plugin.pg.sh" -- this test
        # module deliberately loads plugin.py under a private module name (dm05_plugin) instead
        # of the real "plugin" name specifically to dodge the collision with
        # test_gr00t_n17_plugin.py's own bare `import plugin` (see this file's header comment).
        # A string-based mock.patch("plugin. ...") target triggers a FRESH lazy `import plugin`
        # at patch time, which -- when the full suite runs in one process -- resolves to
        # whichever test module's top-level `import plugin` already won the sys.modules["plugin"]
        # slot (observed: gr00t_n17's, since it imports "plugin" eagerly at collection time),
        # silently patching an unrelated module and leaving `p`'s own attributes untouched.
        p = dm05_plugin.Plugin()
        fake_session = object()
        calls = []
        with mock.patch.object(dm05_plugin.pg, "sh",
                                side_effect=lambda s, cmd, **kw: (calls.append(cmd), ("MISSING", 0))[1]), \
             mock.patch.object(dm05_plugin.pg, "put_file") as m_put, \
             mock.patch.object(dm05_plugin.convert, "convert", return_value=1):
            p.prepare_dataset_registration(fake_session, {"opendm_data_path": "/data/VLA/tingying/dm05_dataset_configs"})
        m_put.assert_called_once()
        self.assertIn("dm05_dataset_configs", m_put.call_args[0][-1])


class PrepareDatasetCallsReuseCheckTests(unittest.TestCase):
    def test_prepare_dataset_checks_pegasus_before_converting(self):
        p = dm05_plugin.Plugin()
        fake_session = object()
        # See PrepareDatasetUploadsConfigTests above for why every patch target here goes
        # through dm05_plugin.* rather than a "plugin.*" string.
        with mock.patch.object(dm05_plugin.Plugin, "prepare_dataset_registration"), \
             mock.patch.object(dm05_plugin.dataset_fetch, "ensure_dataset_on_pegasus",
                        return_value="/data/VLA/datasets/pour_water") as m_fetch, \
             mock.patch.object(dm05_plugin.convert, "convert", return_value=1), \
             mock.patch.object(dm05_plugin.pg, "sh", return_value=("EXISTS", 0)):
            p.prepare_dataset("pour_water", {
                "jsonl_dir": "/tmp/nonexistent-jsonl-dir-for-test",
                "image_dir": "/data/VLA/tingying/datasets/pourwater/",
                "h100_datasets_dir": "/data/VLA/datasets",
                "opendm_data_path": "/data/VLA/tingying/dm05_dataset_configs",
                "remote_jsonl_dir": "/data/VLA/datasets/pour_water_jsonl",
            }, s=fake_session)
        m_fetch.assert_called_once_with(fake_session, "pour_water",
                                        {"h100_datasets_dir": "/data/VLA/datasets"}, {})


if __name__ == "__main__":
    unittest.main()
