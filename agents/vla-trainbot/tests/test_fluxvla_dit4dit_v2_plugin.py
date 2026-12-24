# agents/vla-trainbot/tests/test_fluxvla_dit4dit_v2_plugin.py
"""Unit tests for the fluxvla_dit4dit_v2 TrainingPlugin (DiT4DiT v2 recipe: aug + state dropout
+ 20K schedule).

v2 differs from fluxvla_dit4dit ONLY in its overlay config and evalbot backend JSON; the slim
pre-package, packaging and progress parsing must be byte-identical to v1's."""
import importlib.util
import sys
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "harness" / "core"))
sys.path.insert(0, str(HERE.parent.parent / "shared" / "tools" / "common"))

import training_plugin as tp  # noqa: E402
import fluxvla_plugin as base_mod  # noqa: E402
import fluxvla_dit4dit_plugin as dit_base  # noqa: E402


def _load(model_dir: str, alias: str):
    # Private module names: every model's file is literally plugin.py.
    spec = importlib.util.spec_from_file_location(alias, HERE.parent / "models" / model_dir / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


v2 = _load("fluxvla_dit4dit_v2", "fluxvla_dit4dit_v2_plugin_under_test")
v1 = _load("fluxvla_dit4dit", "fluxvla_dit4dit_plugin_for_v2_comparison")
PLUGIN_DIR = HERE.parent / "models" / "fluxvla_dit4dit_v2"

WS = "/data/VLA/tingying/IsaacLab-GR00T"
V2_CONFIG_REL = "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater_v2.py"
V2_OUTPUT = f"{WS}/artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_v2_aug_sd_20k_0928"
CFG = {
    "repo_root": WS,
    "train_cwd": f"{WS}/engines/vla/FluxVLA",
    "env_activate": f"source {WS}/engines/vla/FluxVLA/.venv/bin/activate",
    "fluxvla_config": f"{WS}/{V2_CONFIG_REL}",
    "view_tool": f"{WS}/engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py",
    "h100_datasets_dir": "/data/VLA/datasets",
    "dataset_key": "OpenArm_O6_PourWater_Sim_Dataset_0519",
    "dataset_path": "/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21",
    "output_dir": V2_OUTPUT,
    "max_steps": 20000,
    "gpu": 0,
    "per_device_batch_size": 4,
    "grad_checkpointing": True,
    "auto_resume": True,
}
LINE = ("=>> [Epoch 000] Global Step 000020 =>> LR :: 0.000050 - Loss :: 1.4323:   "
        "4%|         | 20/20000 [00:08<...")


class IdentityTests(unittest.TestCase):
    def test_is_a_dit4dit_plugin(self):
        p = v2.Plugin()
        self.assertIsInstance(p, tp.TrainingPlugin)
        self.assertIsInstance(p, base_mod.FluxVLAPluginBase)
        self.assertIsInstance(p, dit_base.FluxVLADiT4DiTPluginBase)

    def test_v1_plugin_is_the_same_shared_base(self):
        self.assertIsInstance(v1.Plugin(), dit_base.FluxVLADiT4DiTPluginBase)

    def test_selectable_by_model_dir_name(self):
        self.assertTrue((tp.MODELS_DIR / "fluxvla_dit4dit_v2" / "plugin.py").is_file())
        # The real loader (import as module `plugin`) -- then undo its sys.path/sys.modules
        # side effects so other test modules' own `import plugin` still get their model.
        saved_path, saved_plugin = list(sys.path), sys.modules.pop("plugin", None)
        try:
            self.assertIsInstance(tp.load_plugin("fluxvla_dit4dit_v2"),
                                  dit_base.FluxVLADiT4DiTPluginBase)
        finally:
            sys.path[:] = saved_path
            sys.modules.pop("plugin", None)
            if saved_plugin is not None:
                sys.modules["plugin"] = saved_plugin

    def test_plugin_does_not_import_another_plugin_module(self):
        src = (PLUGIN_DIR / "plugin.py").read_text(encoding="utf-8")
        self.assertNotIn("models/fluxvla_dit4dit/", src)
        self.assertNotIn("import plugin", src)

    def test_name_and_output_dir(self):
        self.assertEqual(v2.Plugin.name, "fluxvla")
        self.assertEqual(v2.Plugin.checkpoint_output_dir, "artifacts/checkpoints/fluxvla/dit4dit/")
        self.assertFalse(v2.Plugin.supports_remote_eval)

    def test_points_at_the_v2_config_and_backend_json(self):
        self.assertEqual(v2.Plugin.fluxvla_config_rel, V2_CONFIG_REL)
        self.assertTrue((REPO / V2_CONFIG_REL).is_file())
        path = v2.Plugin().eval_client_config()
        self.assertEqual(path, Path("agents/evalbot/harness/configs/"
                                    "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json"))
        self.assertTrue((REPO / path).is_file())
        # v1 unchanged
        self.assertEqual(v1.Plugin.fluxvla_config_rel,
                         "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py")
        self.assertEqual(v1.Plugin().eval_client_config().name,
                         "fluxvla_dit4dit_openarm_o6_pourwater_clean.json")


class ConfigBlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = yaml.safe_load((PLUGIN_DIR / "config.yaml").read_text(encoding="utf-8"))
        cls.example = yaml.safe_load((HERE.parent / "harness" / "config" / "config.example.yaml")
                                     .read_text(encoding="utf-8"))

    def test_reference_copy_values(self):
        ref = self.ref
        self.assertEqual(ref["max_steps"], 20000)
        self.assertEqual(ref["per_device_batch_size"], 4)
        self.assertIs(ref["grad_checkpointing"], True)
        self.assertEqual(ref["force_gpu"], 0)
        self.assertIs(ref["auto_resume"], True)
        self.assertEqual(ref["output_dir"], V2_OUTPUT)
        self.assertTrue(ref["fluxvla_config"].endswith("/" + V2_CONFIG_REL))

    def test_example_block_matches_v1_block_except_the_v2_keys(self):
        models = self.example["models"]
        b1, b2 = dict(models["fluxvla_dit4dit"]), dict(models["fluxvla_dit4dit_v2"])
        self.assertEqual(sorted(b2), sorted(self.ref))
        self.assertEqual(b2["max_steps"], 20000)
        self.assertTrue(b2["output_dir"].endswith(
            "/artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_v2_aug_sd_20k_0928"))
        self.assertTrue(b2["fluxvla_config"].endswith("/" + V2_CONFIG_REL))
        for key in ("output_dir", "max_steps", "fluxvla_config"):
            b1.pop(key)
            b2.pop(key)
        self.assertEqual(b1, b2)   # dataset keys, bs, grad-ckpt, force_gpu, auto_resume unchanged
        self.assertEqual(self.example["active_model"], "gr00t_n17")


class SameBehaviourAsV1Tests(unittest.TestCase):
    def _pair(self):
        a, b = v1.Plugin(), v2.Plugin()
        a.build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        b.build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        return a, b

    def test_build_train_command_identical_for_the_same_cfg(self):
        a, b = self._pair()
        cmd = b.build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        self.assertEqual(cmd, a.build_train_command(dict(CFG), Path(CFG["dataset_path"])))
        self.assertIn(f"--config {WS}/{V2_CONFIG_REL}", cmd)
        self.assertIn("FLUXVLA_OPENARM_MAX_STEPS=20000", cmd)
        self.assertIn("FLUXVLA_DIT4DIT_BS=4", cmd)
        self.assertIn("FLUXVLA_DIT4DIT_GRAD_CKPT=1", cmd)
        self.assertIn("--resume-from", cmd)

    def test_packaging_identical_to_v1(self):
        a, b = self._pair()
        run = Path(V2_OUTPUT)
        dest = Path("dit4dit_pourwater_v2_aug_sd_20k_0928.zip")
        self.assertEqual(b.package_checkpoint(run, dest), a.package_checkpoint(run, dest))
        self.assertEqual(b.pre_package_cmd(run, run / "x"), a.pre_package_cmd(run, run / "x"))
        self.assertIn("slim_dit4dit_checkpoint.py", b.package_checkpoint(run, dest)["zip_cmd"])
        self.assertEqual(b.local_eval_checkpoint(Path("/l/run")),
                         Path("/l/run/checkpoints/slim-latest.safetensors"))

    def test_parse_progress_line_identical_to_v1(self):
        a, b = v1.Plugin(), v2.Plugin()
        a.metric_every_n_steps = b.metric_every_n_steps = 1
        rec = b.parse_progress_line(LINE)
        self.assertEqual(rec, a.parse_progress_line(LINE))
        self.assertEqual((rec["step"], rec["total"]), (20, 20000))

    def test_grad_ckpt_error_names_the_v2_model_block(self):
        with self.assertRaises(SystemExit) as ctx:
            v2.Plugin().build_train_command({**CFG, "grad_checkpointing": "true"},
                                            Path(CFG["dataset_path"]))
        self.assertIn("models.fluxvla_dit4dit_v2.grad_checkpointing", str(ctx.exception))
        with self.assertRaises(SystemExit) as ctx:
            v1.Plugin().build_train_command({**CFG, "grad_checkpointing": "true"},
                                            Path(CFG["dataset_path"]))
        self.assertIn("models.fluxvla_dit4dit.grad_checkpointing", str(ctx.exception))


class RealConfigYamlTests(unittest.TestCase):
    """The gitignored live harness/config/config.yaml (skipped where it is absent)."""

    PATH = HERE.parent / "harness" / "config" / "config.yaml"

    @unittest.skipUnless(PATH.is_file(), "no local harness/config/config.yaml")
    def test_live_block_present_and_v1_untouched(self):
        cfg = yaml.safe_load(self.PATH.read_text(encoding="utf-8"))
        b1, b2 = dict(cfg["models"]["fluxvla_dit4dit"]), dict(cfg["models"]["fluxvla_dit4dit_v2"])
        # max_steps / force_gpu are live operational knobs of the v2 run (it was resumed past
        # 20K), so only their presence is pinned here, not their values.
        self.assertGreaterEqual(b2["max_steps"], 20000)
        self.assertIn(b2["force_gpu"], (0, 1))
        self.assertEqual(b2["output_dir"], V2_OUTPUT)
        self.assertEqual(b2["fluxvla_config"], f"{WS}/{V2_CONFIG_REL}")
        self.assertEqual((b2["per_device_batch_size"], b2["grad_checkpointing"], b2["auto_resume"]),
                         (4, True, True))
        self.assertEqual(b1["fluxvla_config"],
                         f"{WS}/engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py")
        for key in ("output_dir", "max_steps", "fluxvla_config", "force_gpu"):
            b1.pop(key)
            b2.pop(key)
        self.assertEqual(b1, b2)


if __name__ == "__main__":
    unittest.main()
