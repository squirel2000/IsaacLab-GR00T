# agents/vla-trainbot/tests/test_fluxvla_dit4dit_plugin.py
"""Unit tests for the fluxvla_dit4dit TrainingPlugin -- pure (no-network) methods.

eval_client_config() is checked for its path string here; test_eval_intermediate.py pins that
the backend JSON exists."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness" / "core"))
sys.path.insert(0, str(HERE.parent / "harness" / "stages"))
sys.path.insert(0, str(HERE.parent.parent / "shared" / "tools" / "common"))

import importlib.util  # noqa: E402

import training_plugin as tp  # noqa: E402
import fluxvla_plugin as base_mod  # noqa: E402

# Loaded under a private module name (NOT `import plugin` / tp.load_plugin), same reason as
# test_fluxvla_gr00t_n17_plugin.py: every model's file is literally plugin.py.
PLUGIN_DIR = HERE.parent / "models" / "fluxvla_dit4dit"
_spec = importlib.util.spec_from_file_location("fluxvla_dit4dit_plugin_under_test",
                                               PLUGIN_DIR / "plugin.py")
flux = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = flux
_spec.loader.exec_module(flux)

WS = "/data/VLA/tingying/IsaacLab-GR00T"
CFG = {
    "repo_root": WS,
    "train_cwd": f"{WS}/engines/vla/FluxVLA",
    "env_activate": f"source {WS}/engines/vla/FluxVLA/.venv/bin/activate",
    "fluxvla_config": f"{WS}/engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py",
    "view_tool": f"{WS}/engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py",
    "h100_datasets_dir": "/data/VLA/datasets",
    "dataset_key": "OpenArm_O6_PourWater_Sim_Dataset_0519",
    "dataset_path": "/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21",
    "output_dir": f"{WS}/artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_warm_150ksched_0927",
    "max_steps": 150000,
    "gpu": 0,
}

# Real sample from a FluxVLA smoke run on Pegasus (same format for every FluxVLA plugin --
# task-12-brief.md).
LINE = ("=>> [Epoch 000] Global Step 000002 =>> LR :: 0.000050 - Loss :: 1.4323:   "
        "4%|         | 2/150000 [00:08<...")


def _plugin():
    return flux.Plugin()


def _load_n17_plugin():
    n17_dir = HERE.parent / "models" / "fluxvla_gr00t_n17"
    spec = importlib.util.spec_from_file_location("fluxvla_n17_for_dit4dit_comparison",
                                                   n17_dir / "plugin.py")
    n17 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(n17)
    return n17


class IdentityTests(unittest.TestCase):
    def test_is_a_concrete_training_plugin(self):
        self.assertIsInstance(flux.Plugin(), tp.TrainingPlugin)
        self.assertIsInstance(flux.Plugin(), base_mod.FluxVLAPluginBase)

    def test_is_selectable_by_model_dir_name(self):
        self.assertTrue((tp.MODELS_DIR / "fluxvla_dit4dit" / "plugin.py").is_file())

    def test_name_matches_evalbot_policy_registry(self):
        self.assertEqual(flux.Plugin.name, "fluxvla")

    def test_checkpoint_output_dir_is_fluxvla_dit4dit(self):
        self.assertEqual(flux.Plugin.checkpoint_output_dir, "artifacts/checkpoints/fluxvla/dit4dit/")

    def test_eval_client_config_is_the_dit4dit_backend_path(self):
        p = _plugin()
        self.assertEqual(p.eval_client_config(), Path(
            "agents/evalbot/harness/configs/fluxvla_dit4dit_openarm_o6_pourwater_clean.json"))

    def test_opts_out_of_remote_smoke_eval(self):
        self.assertFalse(flux.Plugin.supports_remote_eval)

    def test_reference_config_yaml_exists_and_has_required_keys(self):
        import yaml
        ref = yaml.safe_load((PLUGIN_DIR / "config.yaml").read_text(encoding="utf-8"))
        for key in ("train_cwd", "env_activate", "import_check", "fluxvla_config", "view_tool",
                    "h100_datasets_dir", "dataset_key", "dataset_path", "output_dir",
                    "max_steps", "force_gpu"):
            self.assertIn(key, ref)
        self.assertEqual(ref["max_steps"], 150000)
        self.assertEqual(ref["force_gpu"], 0)

    def test_example_config_block_has_the_same_keys_as_the_reference_copy(self):
        import yaml
        ref = yaml.safe_load((PLUGIN_DIR / "config.yaml").read_text(encoding="utf-8"))
        example = yaml.safe_load((HERE.parent / "harness" / "config" / "config.example.yaml")
                                 .read_text(encoding="utf-8"))
        block = example["models"]["fluxvla_dit4dit"]
        self.assertEqual(sorted(block), sorted(ref))
        self.assertEqual(example["active_model"], "gr00t_n17")   # template default untouched


class BuildTrainCommandTests(unittest.TestCase):
    def test_matches_the_dit4dit_config_and_max_steps(self):
        cmd = _plugin().build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        self.assertIn(f"--config {WS}/engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py", cmd)
        self.assertIn("FLUXVLA_OPENARM_MAX_STEPS=150000", cmd)

    def test_no_extra_env_when_batch_size_and_grad_ckpt_are_absent(self):
        cmd = _plugin().build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        self.assertNotIn("FLUXVLA_DIT4DIT_BS", cmd)
        self.assertNotIn("FLUXVLA_DIT4DIT_GRAD_CKPT", cmd)

    def test_per_device_batch_size_key_exports_fluxvla_dit4dit_bs(self):
        cmd = _plugin().build_train_command({**CFG, "per_device_batch_size": 8}, Path(CFG["dataset_path"]))
        self.assertIn("FLUXVLA_DIT4DIT_BS=8", cmd)

    def test_grad_checkpointing_key_exports_fluxvla_dit4dit_grad_ckpt(self):
        cmd = _plugin().build_train_command({**CFG, "grad_checkpointing": True}, Path(CFG["dataset_path"]))
        self.assertIn("FLUXVLA_DIT4DIT_GRAD_CKPT=1", cmd)
        cmd = _plugin().build_train_command({**CFG, "grad_checkpointing": False}, Path(CFG["dataset_path"]))
        self.assertIn("FLUXVLA_DIT4DIT_GRAD_CKPT=0", cmd)

    def test_per_device_batch_size_is_coerced_through_int(self):
        # A numeric string (e.g. from an env-var override) still works: int("8") == 8.
        cmd = _plugin().build_train_command({**CFG, "per_device_batch_size": "8"}, Path(CFG["dataset_path"]))
        self.assertIn("FLUXVLA_DIT4DIT_BS=8", cmd)

    def test_per_device_batch_size_rejects_non_int_like_values(self):
        with self.assertRaises((ValueError, TypeError)):
            _plugin().build_train_command({**CFG, "per_device_batch_size": "not-a-number"},
                                          Path(CFG["dataset_path"]))

    def test_grad_checkpointing_rejects_non_bool_values(self):
        # A quoted YAML string ('false') parses as str, not bool -- must fail loudly, not
        # silently export FLUXVLA_DIT4DIT_GRAD_CKPT=1 (truthy non-empty string).
        with self.assertRaises(SystemExit):
            _plugin().build_train_command({**CFG, "grad_checkpointing": "false"}, Path(CFG["dataset_path"]))
        with self.assertRaises(SystemExit):
            _plugin().build_train_command({**CFG, "grad_checkpointing": 1}, Path(CFG["dataset_path"]))


class ParseProgressLineTests(unittest.TestCase):
    def test_parses_step_total_loss_lr_from_real_sample(self):
        p = _plugin()
        p.metric_every_n_steps = 1
        rec = p.parse_progress_line(LINE)
        self.assertEqual(rec["step"], 2)
        self.assertEqual(rec["total"], 150000)
        self.assertAlmostEqual(rec["loss"], 1.4323)
        self.assertAlmostEqual(rec["lr"], 0.00005)

    def test_identical_to_the_n17_plugin_on_the_same_line(self):
        n17 = _load_n17_plugin()
        p_dit, p_n17 = _plugin(), n17.Plugin()
        p_dit.metric_every_n_steps = p_n17.metric_every_n_steps = 1
        self.assertEqual(p_dit.parse_progress_line(LINE), p_n17.parse_progress_line(LINE))


class N17GoldenStringTests(unittest.TestCase):
    """Pins fluxvla_gr00t_n17's build_train_command/package_checkpoint output to the exact
    strings the pre-refactor (self-contained) plugin body produced for this same fixed cfg
    (see task-1-report.md's byte-identical comparison) -- catches any future accidental
    change to FluxVLAPluginBase that N1.7's own test file wouldn't (it only checks
    substrings/fragments, not the whole line)."""

    N17_CFG = {
        "repo_root": WS,
        "train_cwd": f"{WS}/engines/vla/FluxVLA",
        "env_activate": f"source {WS}/engines/vla/FluxVLA/.venv/bin/activate",
        "fluxvla_config": f"{WS}/engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py",
        "view_tool": f"{WS}/engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py",
        "h100_datasets_dir": "/data/VLA/datasets",
        "dataset_key": "OpenArm_O6_PourWater_Sim_Dataset_0519",
        "dataset_path": "/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21",
        "output_dir": f"{WS}/artifacts/checkpoints/fluxvla/gr00t_n17/run_0925",
        "max_steps": 150000,
        "gpu": 0,
    }

    def test_build_train_command_matches_the_pre_refactor_string_exactly(self):
        p = _load_n17_plugin().Plugin()
        cmd = p.build_train_command(dict(self.N17_CFG), Path(self.N17_CFG["dataset_path"]))
        self.assertEqual(cmd, (
            "mkdir -p /data/tmp && CUDA_VISIBLE_DEVICES=0 TMPDIR=/data/tmp "
            "HF_HOME=/data/.cache/huggingface WANDB_MODE=disabled "
            "FLUXVLA_OPENARM_MAX_STEPS=150000 "
            f"FLUXVLA_OPENARM_DATASET={self.N17_CFG['dataset_path']} "
            "torchrun --standalone --nproc-per-node 1 scripts/train.py "
            f"--config {self.N17_CFG['fluxvla_config']} "
            f"--work-dir {self.N17_CFG['output_dir']}"
        ))

    def test_package_checkpoint_matches_the_pre_refactor_dict_exactly(self):
        p = _load_n17_plugin().Plugin()
        run = Path(self.N17_CFG["output_dir"])
        pkg = p.package_checkpoint(run, Path("run_0925.zip"))
        self.assertEqual(pkg, {
            "cleanup_cmd": "true",
            "zip_cmd": (
                "test -f run_0925/dataset_statistics.json && "
                "test -f run_0925/checkpoints/latest-checkpoint.safetensors && "
                "rm -f run_0925.zip && zip -r -n .safetensors run_0925.zip run_0925/ "
                "-x 'run_0925/checkpoints/*.pt' 'run_0925/checkpoints/step-*'"
            ),
            "keep_checkpoint": "checkpoints/latest-checkpoint.safetensors",
        })


class PackageCheckpointTests(unittest.TestCase):
    def test_zip_cmd_is_preceded_by_the_slim_command(self):
        p = _plugin()
        p.build_train_command(dict(CFG), Path(CFG["dataset_path"]))   # sets _fluxvla_python/_ws
        run = Path(CFG["output_dir"])
        pkg = p.package_checkpoint(run, Path("dit4dit_pourwater_warm_150ksched_0927.zip"))
        zip_cmd = pkg["zip_cmd"]
        slim_idx = zip_cmd.index(f"{WS}/engines/vla/FluxVLA/.venv/bin/python")
        zip_idx = zip_cmd.index("zip -n .safetensors")
        self.assertLess(slim_idx, zip_idx)
        self.assertIn(f"{WS}/engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py", zip_cmd)
        self.assertIn(f"{run}/checkpoints/latest-checkpoint.safetensors", zip_cmd)
        self.assertIn(f"{run}/checkpoints/slim-latest.safetensors", zip_cmd)
        self.assertNotIn("--prompt", zip_cmd)

    def test_zips_only_the_slim_checkpoint_and_dataset_statistics(self):
        p = _plugin()
        p.build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        run = Path(CFG["output_dir"])
        pkg = p.package_checkpoint(run, Path("run.zip"))
        base = run.name
        self.assertIn(f"{base}/checkpoints/slim-latest.safetensors", pkg["zip_cmd"])
        self.assertIn(f"{base}/dataset_statistics.json", pkg["zip_cmd"])
        # Whole-dir zip -r (N1.7's default) is NOT used -- only the two named files.
        self.assertNotIn("zip -r", pkg["zip_cmd"])
        self.assertEqual(pkg["keep_checkpoint"], "checkpoints/slim-latest.safetensors")

    def test_pre_package_cmd_raises_without_a_prior_build_train_command_call(self):
        p = _plugin()
        with self.assertRaises(SystemExit):
            p.pre_package_cmd(Path(CFG["output_dir"]), Path(CFG["output_dir"]) / "checkpoints" /
                              "latest-checkpoint.safetensors")

    @unittest.skipUnless(shutil.which("zip") and shutil.which("bash"), "needs zip + bash")
    def test_zip_fails_loudly_when_the_slim_step_fails(self):
        # A failing pre_package_cmd (the real slim tool erroring out) must fail the whole
        # zip_cmd -- not silently zip a STALE slim-latest.safetensors left over from a
        # previous run.
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            run = d / "remote" / "run_0927"
            ck = run / "checkpoints"
            ck.mkdir(parents=True)
            (run / "dataset_statistics.json").write_text("{}")
            (ck / "latest-checkpoint.safetensors").write_bytes(b"FULL" * 16)
            (ck / "slim-latest.safetensors").write_bytes(b"STALE")   # pre-existing, stale

            p = _plugin()
            p.build_train_command(dict(CFG), Path(CFG["dataset_path"]))
            p.pre_package_cmd = lambda run_dir, ckpt: "false"   # simulates a failing slim step

            pkg = p.package_checkpoint(run, Path("run_0927.zip"))
            r = subprocess.run(["bash", "-c", pkg["zip_cmd"]], cwd=run.parent,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse((run.parent / "run_0927.zip").exists())

    @unittest.skipUnless(shutil.which("zip") and shutil.which("bash"), "needs zip + bash")
    def test_package_then_extract_round_trip(self):
        import downloader
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            run = d / "remote" / "run_0927"
            ck = run / "checkpoints"
            ck.mkdir(parents=True)
            (run / "dataset_statistics.json").write_text("{}")
            (ck / "latest-checkpoint.safetensors").write_bytes(b"FULL" * 16)

            p = _plugin()
            p.build_train_command(dict(CFG), Path(CFG["dataset_path"]))

            def _fake_pre_package_cmd(run_dir, ckpt):
                # Stand-in for the real slim tool (needs torch/fluxvla): just materializes
                # the slim file so the zip step under test has something to zip. No `#`
                # (bash comment) in the returned fragment -- package_checkpoint chains it
                # with `&& zip_cmd` on one line.
                dst = run_dir / "checkpoints" / "slim-latest.safetensors"
                dst.write_bytes(b"SLIM")
                return "true"
            p.pre_package_cmd = _fake_pre_package_cmd

            pkg = p.package_checkpoint(run, Path("run_0927.zip"))
            r = subprocess.run(["bash", "-c", pkg["zip_cmd"]], cwd=run.parent,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            extracted = downloader.extract_to_checkpoint_dir(run.parent / "run_0927.zip",
                                                             str(d / "local"))
            ckpt = p.local_eval_checkpoint(extracted)
            self.assertTrue(ckpt.is_file())
            self.assertEqual(ckpt.read_bytes(), b"SLIM")
            self.assertTrue((ckpt.parent.parent / "dataset_statistics.json").is_file())
            # The big original safetensors was never zipped -- confirms "only" the slim
            # file + dataset_statistics.json ship.
            self.assertEqual(sorted(p2.name for p2 in (extracted / "checkpoints").iterdir()),
                             ["slim-latest.safetensors"])


if __name__ == "__main__":
    unittest.main()
