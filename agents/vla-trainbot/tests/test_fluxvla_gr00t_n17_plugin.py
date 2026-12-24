# agents/vla-trainbot/tests/test_fluxvla_gr00t_n17_plugin.py
"""Unit tests for the fluxvla_gr00t_n17 TrainingPlugin — pure (no-network) methods, plus
one local end-to-end packaging round trip (real `zip` binary -> downloader extraction ->
the exact file layout evalbot's run_eval.check_fluxvla_checkpoint demands)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness" / "core"))
sys.path.insert(0, str(HERE.parent / "harness" / "stages"))
sys.path.insert(0, str(HERE.parent.parent / "shared" / "tools" / "common"))

import importlib.util  # noqa: E402

import training_plugin as tp  # noqa: E402

# Loaded under a private module name (NOT `import plugin` / tp.load_plugin): every model's
# file is literally plugin.py, and load_plugin's importlib.reload re-executes whatever
# module object already owns sys.modules["plugin"] -- that would silently swap the Plugin
# class out from under test_gr00t_n17_plugin.py in the same discover run. Same approach as
# test_dm05_plugin.py.
PLUGIN_DIR = HERE.parent / "models" / "fluxvla_gr00t_n17"
_spec = importlib.util.spec_from_file_location("fluxvla_gr00t_n17_plugin_under_test",
                                               PLUGIN_DIR / "plugin.py")
flux = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = flux
_spec.loader.exec_module(flux)

WS = "/data/VLA/tingying/IsaacLab-GR00T"
CFG = {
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

# Real samples from a 50-step FluxVLA smoke run on Pegasus (task-12-brief.md).
LINE = ("=>> [Epoch 000] Global Step 000002 =>> LR :: 0.000050 - Loss :: 1.4323:   "
        "4%|         | 2/50 [00:08<02:..")


def _plugin():
    return flux.Plugin()


class IdentityTests(unittest.TestCase):
    def test_is_a_concrete_training_plugin(self):
        self.assertIsInstance(flux.Plugin(), tp.TrainingPlugin)

    def test_is_selectable_by_model_dir_name(self):
        # pipeline_runner.add_run_args offers every models/<name>/ that has a plugin.py.
        self.assertTrue((tp.MODELS_DIR / "fluxvla_gr00t_n17" / "plugin.py").is_file())

    def test_name_matches_evalbot_policy_registry(self):
        # plugin.name is written verbatim as the eval YAML's `policy:`; evalbot's
        # policy_client_factory registers the FluxVLA adapter as "fluxvla".
        self.assertEqual(flux.Plugin.name, "fluxvla")

    def test_checkpoint_output_dir_is_fluxvla_gr00t_n17(self):
        self.assertEqual(flux.Plugin.checkpoint_output_dir, "artifacts/checkpoints/fluxvla/gr00t_n17/")

    def test_eval_client_config_is_the_clean_pourwater_backend(self):
        p = _plugin()
        self.assertEqual(p.eval_client_config(), Path(
            "agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json"))
        repo_root = HERE.parents[2]
        self.assertTrue((repo_root / p.eval_client_config()).is_file())

    def test_opts_out_of_remote_smoke_eval(self):
        # No FluxVLA Isaac Sim path exists on Pegasus.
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
        block = example["models"]["fluxvla_gr00t_n17"]
        self.assertEqual(sorted(block), sorted(ref))
        self.assertEqual(example["active_model"], "gr00t_n17")   # template default untouched


class BuildTrainCommandTests(unittest.TestCase):
    def test_matches_the_verified_launch_command(self):
        cmd = _plugin().build_train_command(dict(CFG), Path(CFG["dataset_path"]))
        for frag in ("CUDA_VISIBLE_DEVICES=0", "TMPDIR=/data/tmp",
                     "HF_HOME=/data/.cache/huggingface", "WANDB_MODE=disabled",
                     "FLUXVLA_OPENARM_MAX_STEPS=150000",
                     f"FLUXVLA_OPENARM_DATASET={CFG['dataset_path']}",
                     "torchrun --standalone --nproc-per-node 1 scripts/train.py",
                     f"--config {CFG['fluxvla_config']}",
                     f"--work-dir {CFG['output_dir']}"):
            self.assertIn(frag, cmd)
        self.assertNotIn("--resume-from", cmd)       # auto_resume defaults off

    def test_gpu_comes_from_injected_cfg(self):
        cmd = _plugin().build_train_command({**CFG, "gpu": 1}, Path(CFG["dataset_path"]))
        self.assertIn("CUDA_VISIBLE_DEVICES=1", cmd)

    def test_dataset_path_argument_wins(self):
        cmd = _plugin().build_train_command(dict(CFG), Path("/other/view"))
        self.assertIn("FLUXVLA_OPENARM_DATASET=/other/view", cmd)

    def test_auto_resume_appends_conditional_resume_from_latest_pt(self):
        cmd = _plugin().build_train_command({**CFG, "auto_resume": True}, Path(CFG["dataset_path"]))
        latest = f"{CFG['output_dir']}/checkpoints/latest-checkpoint.pt"
        self.assertIn(f"--resume-from {latest}", cmd)
        self.assertIn(f"-f {latest}", cmd)           # only when the file actually exists

    def test_auto_resume_shell_fragment_is_empty_without_a_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            cmd = _plugin().build_train_command({**CFG, "auto_resume": True, "output_dir": d},
                                                Path("/x"))
            frag = cmd[cmd.index("$("):]
            out = subprocess.run(["bash", "-c", f"echo ARGS:{frag}"], capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), "ARGS:")
            (Path(d) / "checkpoints").mkdir()
            (Path(d) / "checkpoints" / "latest-checkpoint.pt").write_text("x")
            out = subprocess.run(["bash", "-c", f"echo ARGS:{frag}"], capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(),
                             f"ARGS:--resume-from {d}/checkpoints/latest-checkpoint.pt")


class ParseProgressLineTests(unittest.TestCase):
    def test_parses_step_total_loss_lr_from_real_sample(self):
        p = _plugin()
        p.metric_every_n_steps = 1
        rec = p.parse_progress_line(LINE)
        self.assertEqual(rec["step"], 2)
        self.assertEqual(rec["total"], 50)
        self.assertAlmostEqual(rec["loss"], 1.4323)
        self.assertAlmostEqual(rec["lr"], 0.00005)

    def test_strips_ansi_codes(self):
        p = _plugin()
        p.metric_every_n_steps = 1
        rec = p.parse_progress_line("\x1b[A\x1b[2K" + LINE + "\x1b[0m")
        self.assertEqual(rec["step"], 2)
        self.assertAlmostEqual(rec["loss"], 1.4323)

    def test_status_line_without_loss_returns_none(self):
        # VLAMetric.get_status() before the first loss: "... =>> LR :: 0.000050"
        self.assertIsNone(_plugin().parse_progress_line(
            "=>> [Epoch 000] Global Step 000000 =>> LR :: 0.000050:   0%|  | 0/50 [00:00<?"))

    def test_unrelated_lines_return_none(self):
        p = _plugin()
        for line in ("", "[wrapper] training begins", "Loading checkpoint shards: 2/2 [00:01<00:00]",
                     "{'loss': 0.5, 'learning_rate': 1e-4}"):
            self.assertIsNone(p.parse_progress_line(line), line)

    def test_truncated_tail_of_a_log_chunk_is_not_parsed_as_a_wrong_value(self):
        # A fetch() chunk can end mid-line; "Loss :: 1.43" (cut from 1.4323) must not be
        # recorded -- tqdm redraws the full line on the next step anyway.
        p = _plugin()
        p.metric_every_n_steps = 1
        self.assertIsNone(p.parse_progress_line(LINE[:LINE.index("1.4323") + 4]))
        self.assertIsNone(p.parse_progress_line("=>> [Epoch 000] Global Step 0000"))

    def test_decimates_to_every_n_steps_but_keeps_the_final_step(self):
        p = _plugin()
        self.assertEqual(p.metric_every_n_steps, 10)
        mk = lambda s: (f"=>> [Epoch 000] Global Step {s:06d} =>> LR :: 0.000050 - "
                        f"Loss :: 1.0000:  1%| | {s}/55 [00:08<02:..")
        kept = [s for s in range(1, 56) if p.parse_progress_line(mk(s))]
        self.assertEqual(kept, [10, 20, 30, 40, 50, 55])

    def test_extract_metrics_splits_carriage_return_redraws(self):
        import training_monitor as tm
        p = _plugin()
        p.metric_every_n_steps = 1
        text = "\r".join(LINE.replace("000002", f"{s:06d}").replace("2/50", f"{s}/50")
                         for s in (1, 2, 3)) + "\n"
        recs, last_step, last_total = tm.extract_metrics(p, text, train_total=50)
        self.assertEqual([r["step"] for r in recs], [1, 2, 3])
        self.assertEqual((last_step, last_total), (3, 50))


class CheckpointLayoutTests(unittest.TestCase):
    def test_resolve_best_checkpoint_is_the_run_dir(self):
        run = Path(CFG["output_dir"])
        self.assertEqual(_plugin().resolve_best_checkpoint(run), run)

    def test_local_eval_checkpoint_is_the_latest_safetensors_file(self):
        run = Path("/x/artifacts/checkpoints/fluxvla/gr00t_n17/run_0925")
        self.assertEqual(_plugin().local_eval_checkpoint(run),
                         run / "checkpoints" / "latest-checkpoint.safetensors")

    def test_package_keeps_optimizer_state_remote_and_dereferences_symlinks(self):
        pkg = _plugin().package_checkpoint(Path(CFG["output_dir"]), Path("run_0925.zip"))
        self.assertEqual(pkg["cleanup_cmd"], "true")   # .pt stays remote for resume
        self.assertNotIn(" -y ", pkg["zip_cmd"])        # -y would store the symlink itself
        self.assertIn("run_0925/checkpoints/*.pt", pkg["zip_cmd"])
        self.assertIn("run_0925/checkpoints/step-*", pkg["zip_cmd"])

    @unittest.skipUnless(shutil.which("zip") and shutil.which("bash"), "needs zip + bash")
    def test_package_then_extract_round_trip_satisfies_check_fluxvla_checkpoint(self):
        import downloader
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            run = d / "remote" / "run_0925"
            ck = run / "checkpoints"
            ck.mkdir(parents=True)
            (run / "dataset_statistics.json").write_text("{}")
            (run / "config.json").write_text("{}")
            (run / "run-metrics.jsonl").write_text("")
            step = "step-000050-epoch-00-loss=1.1013"
            (ck / f"{step}.safetensors").write_bytes(b"W" * 64)
            (ck / f"{step}.pt").write_bytes(b"O" * 256)
            os.symlink(ck / f"{step}.safetensors", ck / "latest-checkpoint.safetensors")  # absolute
            os.symlink(ck / f"{step}.pt", ck / "latest-checkpoint.pt")

            pkg = _plugin().package_checkpoint(run, Path("run_0925.zip"))
            r = subprocess.run(["bash", "-c", pkg["zip_cmd"]], cwd=run.parent,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            extracted = downloader.extract_to_checkpoint_dir(run.parent / "run_0925.zip",
                                                             str(d / "local"))
            self.assertEqual(extracted, d / "local" / "run_0925")
            ckpt = _plugin().local_eval_checkpoint(extracted)
            # run_eval.check_fluxvla_checkpoint's exact contract:
            self.assertTrue(ckpt.is_file() and not ckpt.is_symlink())
            self.assertEqual(ckpt.read_bytes(), b"W" * 64)
            self.assertTrue((ckpt.parent.parent / "dataset_statistics.json").is_file())
            self.assertEqual(sorted(p.name for p in (extracted / "checkpoints").iterdir()),
                             ["latest-checkpoint.safetensors"])

    @unittest.skipUnless(shutil.which("zip") and shutil.which("bash"), "needs zip + bash")
    def test_package_fails_loudly_when_inference_files_are_missing(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "run_0925"
            (run / "checkpoints").mkdir(parents=True)
            (run / "dataset_statistics.json").write_text("{}")
            pkg = _plugin().package_checkpoint(run, Path("run_0925.zip"))
            r = subprocess.run(["bash", "-c", pkg["zip_cmd"]], cwd=run.parent,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class PrepareDatasetTests(unittest.TestCase):
    def test_without_session_returns_view_path_and_touches_nothing(self):
        with mock.patch.object(flux.dataset_fetch, "ensure_dataset_on_pegasus") as ens, \
             mock.patch.object(flux.pg, "sh") as sh:
            self.assertEqual(_plugin().prepare_dataset(CFG["dataset_key"], dict(CFG)),
                             Path(CFG["dataset_path"]))
        ens.assert_not_called()
        sh.assert_not_called()

    def test_existing_view_is_reused(self):
        with mock.patch.object(flux.dataset_fetch, "ensure_dataset_on_pegasus",
                               return_value="/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519") as ens, \
             mock.patch.object(flux.pg, "sh", return_value=("EXISTS\n", 0)) as sh:
            out = _plugin().prepare_dataset(CFG["dataset_key"], dict(CFG), s=object())
        self.assertEqual(out, Path(CFG["dataset_path"]))
        ens.assert_called_once()
        self.assertEqual(sh.call_count, 1)
        self.assertIn("meta/episodes_stats.jsonl", sh.call_args_list[0].args[1])

    def test_missing_view_is_built_from_the_source_then_rechecked(self):
        replies = iter([("MISSING\n", 0), ("built\n", 0), ("EXISTS\n", 0)])
        with mock.patch.object(flux.dataset_fetch, "ensure_dataset_on_pegasus",
                               return_value="/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519"), \
             mock.patch.object(flux.pg, "sh", side_effect=lambda *a, **k: next(replies)) as sh:
            out = _plugin().prepare_dataset(CFG["dataset_key"], dict(CFG), s=object())
        self.assertEqual(out, Path(CFG["dataset_path"]))
        build = sh.call_args_list[1].args[1]
        self.assertIn(CFG["env_activate"], build)
        self.assertIn(f"python {CFG['view_tool']} "
                      f"/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 "
                      f"{CFG['dataset_path']}", build)

    def test_view_still_missing_after_build_raises(self):
        replies = iter([("MISSING\n", 0), ("boom\n", 1), ("MISSING\n", 0)])
        with mock.patch.object(flux.dataset_fetch, "ensure_dataset_on_pegasus", return_value="/src"), \
             mock.patch.object(flux.pg, "sh", side_effect=lambda *a, **k: next(replies)):
            with self.assertRaises(SystemExit):
                _plugin().prepare_dataset(CFG["dataset_key"], dict(CFG), s=object())


class BuildFinetuneCfgTests(unittest.TestCase):
    def test_shared_wrapper_cfg_for_fluxvla(self):
        import training_monitor as tm
        config = {"pegasus": {"state_root": "/data/VLA/tingying/pegasus_runs"},
                  "training": {"monitor_interval_sec": 60}}
        p = _plugin()
        cfg = tm.build_finetune_cfg(config, dict(CFG), p, 0, Path(CFG["dataset_path"]))
        self.assertEqual(cfg["zip_name"], "run_0925.zip")
        self.assertEqual(cfg["zip_parent"], f"{WS}/artifacts/checkpoints/fluxvla/gr00t_n17")
        self.assertEqual(cfg["train_cwd"], CFG["train_cwd"])
        self.assertEqual(cfg["conda_activate"], CFG["env_activate"])
        self.assertTrue(cfg["local_dir"].endswith("artifacts/checkpoints/fluxvla/gr00t_n17"))
        self.assertEqual(cfg["max_steps"], 150000)


if __name__ == "__main__":
    unittest.main()
