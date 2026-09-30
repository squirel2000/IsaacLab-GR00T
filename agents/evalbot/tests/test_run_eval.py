"""Tests for the cross-backend wiring in run_eval.py that a dm05 (HTTP/Flask) run needs
alongside the incumbent ZMQ backends (gr00t/starvla/rldx): the dataset-name flag DM0.5
needs to serve our state_desc instead of its own "demo" default, the OPENDM_DATA_PATH
export that makes that dataset importable at all, and the per-backend server_ready_string
override (a Flask server never prints GR00T's ready string).

Same convention as test_dm05_client_adapter.py: unittest, explicit sys.path setup
(run_eval.py imports numpy-free stdlib + yaml + the local `analysis` package, all
present under env_isaaclab), no pytest.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import run_eval


class ServerCmdDm05Test(unittest.TestCase):
    """C1: the dm05 server must be launched with --data-config.dataset-name, or it
    silently serves under OpenDM's built-in 14-dim ALOHA state_desc (dataset_name
    defaults to "demo" inside OpenDM, and "demo" is always registered)."""

    def test_dataset_name_defaults_to_openarm_o6_pourwater(self):
        cfg = {"port": 7891}
        cmd = run_eval.server_cmd("dm05", cfg, Path("/ckpt"))
        self.assertIn("--data-config.dataset-name", cmd)
        i = cmd.index("--data-config.dataset-name")
        self.assertEqual(cmd[i + 1], "openarm_o6_pourwater")

    def test_dataset_name_is_overridable_from_config(self):
        cfg = {"port": 7891, "dataset_name": "some_other_dataset"}
        cmd = run_eval.server_cmd("dm05", cfg, Path("/ckpt"))
        i = cmd.index("--data-config.dataset-name")
        self.assertEqual(cmd[i + 1], "some_other_dataset")

    def test_other_backends_unaffected(self):
        # gr00t/starvla/rldx dispatch must stay untouched by the dm05-only flag.
        cmd = run_eval.server_cmd("gr00t", {"port": 5555, "embodiment_tag": "new_embodiment"}, Path("/ckpt"))
        self.assertNotIn("--data-config.dataset-name", cmd)


class ServerWorkdirActivateDm05Test(unittest.TestCase):
    """C2: the dm05 activation string must export OPENDM_DATA_PATH, or the dataset
    registered by task 3 (openarm_o6_dataset.py) is never imported by OpenDM's loader
    and the C1 fix above has nothing to resolve --data-config.dataset-name against."""

    def test_exports_opendm_data_path_pointing_at_the_registration_dir(self):
        cfg = {"opendm_repo": "engines/vla/opendm"}
        env = {"conda_sh": "/opt/conda/etc/profile.d/conda.sh"}
        _, activate = run_eval.server_workdir_activate("dm05", cfg, env)
        self.assertIn("export OPENDM_DATA_PATH=", activate)
        # agents/dm05-trainbot was retired; the registration file now lives under
        # agents/vla-trainbot/models/dm05/configs/ (found + fixed live 2026-09-25 when the
        # stale reference caused a real AssertionError in Task 11's dm05 LOCAL_EVAL).
        expected = str(run_eval.resolve_path("agents/vla-trainbot/models/dm05/configs"))
        self.assertIn(expected, activate)

    def test_other_backends_do_not_export_it(self):
        env = {"conda_sh": "/opt/conda/etc/profile.d/conda.sh"}
        _, activate = run_eval.server_workdir_activate("gr00t", {}, env)
        self.assertNotIn("OPENDM_DATA_PATH", activate)


class ResolveReadyStringTest(unittest.TestCase):
    """C3: server_ready_string must be overridable per backend config, because a Flask/
    Werkzeug server (DM0.5) never prints GR00T ZMQ's "Server is ready and listening". A
    global-only default would make wait_ready() poll the full server_ready_timeout_s for
    every dm05 run while the server is healthy, and log "SERVER NOT READY -- skipping"
    -- zero episodes collected, no exception raised. Pinned in a test so the next edit to
    this code path can't silently revert the per-backend override."""

    def test_config_value_wins_over_the_global_default(self):
        defaults = {"server_ready_string": "Server is ready and listening"}
        cfg = {"server_ready_string": "Running on http://"}
        self.assertEqual(run_eval.resolve_ready_string(cfg, defaults), "Running on http://")

    def test_config_without_the_key_falls_back_to_the_global_default(self):
        defaults = {"server_ready_string": "Server is ready and listening"}
        cfg = {"port": 5555}  # a gr00t/starvla/rldx-shaped config: no override key at all
        self.assertEqual(
            run_eval.resolve_ready_string(cfg, defaults), "Server is ready and listening"
        )


class FluxVLAWiringTest(unittest.TestCase):
    CFG = {"port": 3333, "host": "127.0.0.1",
           "fluxvla_config": "engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py"}

    def test_server_cmd_uses_fluxvla_serve_in_bf16(self):
        cmd = run_eval.server_cmd("fluxvla", self.CFG, Path("/ckpt/run/checkpoints/latest.safetensors"))
        self.assertEqual(cmd[:4], ["python3", "-u", "-m", "fluxvla.engines.runners.serving.serve"])
        self.assertEqual(cmd[cmd.index("--dtype") + 1], "bf16")
        self.assertEqual(cmd[cmd.index("--port") + 1], "3333")
        self.assertTrue(Path(cmd[cmd.index("--config") + 1]).is_absolute())
        self.assertEqual(cmd[cmd.index("--ckpt-path") + 1], "/ckpt/run/checkpoints/latest.safetensors")

    def test_server_runs_from_the_fluxvla_gitlink_in_its_conda_env(self):
        workdir, activate = run_eval.server_workdir_activate("fluxvla", {"server_conda_env": "fluxvla"},
                                                             {"conda_sh": "/c/conda.sh"})
        self.assertEqual(workdir, run_eval.resolve_path("engines/vla/FluxVLA"))
        self.assertIn("conda activate fluxvla", activate)

    def test_fluxvla_checkpoint_layout_is_validated(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d) / "checkpoints" / "step-1.safetensors"
            ck.parent.mkdir()
            ck.write_bytes(b"x")
            with self.assertRaises(FileNotFoundError):
                run_eval.check_fluxvla_checkpoint(ck)            # no dataset_statistics.json
            (Path(d) / "dataset_statistics.json").write_text("{}")
            run_eval.check_fluxvla_checkpoint(ck)                # ok now
            with self.assertRaises(FileNotFoundError):
                run_eval.check_fluxvla_checkpoint(Path(d))       # a directory, not a file

    def test_gr00t_default_still_unchanged(self):
        cmd = run_eval.server_cmd("gr00t", {"port": 5555, "embodiment_tag": "new_embodiment"}, Path("/ckpt"))
        self.assertIn("gr00t.eval.run_gr00t_server", cmd)

    def test_try_load_run_skips_invalid_fluxvla_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            cfg_path = cfg_dir / "fluxvla_backend.json"
            cfg_path.write_text(json.dumps({
                "port": 3333,
                "model_path": str(cfg_dir / "missing" / "checkpoints" / "x.safetensors"),
                "fluxvla_config": "engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py",
            }))
            run = {"tag": "t", "policy": "fluxvla", "config": "fluxvla_backend.json", "save_id": "t"}
            self.assertIsNone(run_eval.try_load_run(run, cfg_dir))

    def test_try_load_run_passes_through_valid_run(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            cfg_path = cfg_dir / "gr00t_backend.json"
            cfg_path.write_text(json.dumps({
                "port": 5555,
                "embodiment_tag": "new_embodiment",
                "model_path": str(cfg_dir),
            }))
            run = {"tag": "t", "policy": "gr00t", "config": "gr00t_backend.json", "save_id": "t"}
            r = run_eval.try_load_run(run, cfg_dir)
            self.assertIsNotNone(r)
            self.assertEqual(r["tag"], "t")

    def test_try_load_run_reraises_for_non_fluxvla_missing_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            run = {"tag": "t", "policy": "gr00t", "config": "does_not_exist.json", "save_id": "t"}
            with self.assertRaises(FileNotFoundError):
                run_eval.try_load_run(run, cfg_dir)


class FluxVLADit4DitConfigTest(unittest.TestCase):
    """The DiT4DiT backend JSON must point serve.py at the DiT4DiT overlay config
    (dit4dit_openarm_o6_pourwater.py), not the N1.7 overlay it was copied from -- that miss
    would serve N1.7's architecture against a DiT4DiT checkpoint until the first inference."""

    DIT4DIT_JSON = (Path(__file__).resolve().parent.parent / "harness" / "configs"
                     / "fluxvla_dit4dit_openarm_o6_pourwater_clean.json")

    def test_server_cmd_points_config_at_the_dit4dit_overlay(self):
        cfg = json.loads(self.DIT4DIT_JSON.read_text())
        cmd = run_eval.server_cmd("fluxvla", cfg, Path("/ckpt/run/checkpoints/slim-latest.safetensors"))
        expected = run_eval.resolve_path("engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py")
        self.assertEqual(Path(cmd[cmd.index("--config") + 1]), expected)

    def test_model_path_keeps_the_run_id_placeholder_under_the_dit4dit_tree(self):
        cfg = json.loads(self.DIT4DIT_JSON.read_text())
        self.assertEqual(
            cfg["model_path"],
            "artifacts/checkpoints/fluxvla/dit4dit/RUN_ID/checkpoints/slim-latest.safetensors",
        )

    def test_task_description_matches_the_n17_clean_config_byte_for_byte(self):
        """Same dataset (OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21) backs both the N1.7
        and DiT4DiT configs -- the prompt cache baked into the DiT4DiT checkpoint was built from
        that dataset's tasks.jsonl string, so the served prompt must match it exactly (a mismatch
        raises "prompt cache miss" server-side, not a silent wrong answer)."""
        n17_json = (Path(__file__).resolve().parent.parent / "harness" / "configs"
                    / "fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json")
        dit4dit_cfg = json.loads(self.DIT4DIT_JSON.read_text())
        n17_cfg = json.loads(n17_json.read_text())
        self.assertEqual(dit4dit_cfg["task_description"], n17_cfg["task_description"])



class FluxVLADit4DitV2ConfigTest(unittest.TestCase):
    """DiT4DiT v2 recipe (aug + state dropout + 20K): its backend JSON is v1's with only the
    overlay config swapped to the v2 config, and its one-run eval YAML is v1's windowed/clean
    template with the v2 tag."""

    CONFIGS = Path(__file__).resolve().parent.parent / "harness" / "configs"
    V1_JSON = CONFIGS / "fluxvla_dit4dit_openarm_o6_pourwater_clean.json"
    V2_JSON = CONFIGS / "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json"
    V1_YAML = CONFIGS / "fluxvla_dit4dit_pourwater_eval_config.yaml"
    V2_YAML = CONFIGS / "fluxvla_dit4dit_v2_pourwater_eval_config.yaml"

    def test_server_cmd_points_config_at_the_v2_overlay(self):
        cfg = json.loads(self.V2_JSON.read_text())
        cmd = run_eval.server_cmd("fluxvla", cfg, Path("/ckpt/run/checkpoints/slim-latest.safetensors"))
        expected = run_eval.resolve_path(
            "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater_v2.py")
        self.assertEqual(Path(cmd[cmd.index("--config") + 1]), expected)
        self.assertTrue(expected.is_file())

    def test_json_differs_from_v1_only_in_fluxvla_config(self):
        v1, v2 = json.loads(self.V1_JSON.read_text()), json.loads(self.V2_JSON.read_text())
        self.assertEqual(v2["model_path"],
                         "artifacts/checkpoints/fluxvla/dit4dit/RUN_ID/checkpoints/slim-latest.safetensors")
        v1.pop("fluxvla_config")
        v2.pop("fluxvla_config")
        self.assertEqual(v1, v2)

    def test_eval_yaml_is_windowed_clean_target_100_with_one_v2_run(self):
        import yaml
        v1, v2 = yaml.safe_load(self.V1_YAML.read_text()), yaml.safe_load(self.V2_YAML.read_text())
        self.assertEqual(v2["defaults"], v1["defaults"])
        self.assertEqual(v2["env"], v1["env"])
        self.assertIs(v2["defaults"]["headless"], False)
        self.assertEqual(v2["defaults"]["target"], 100)
        self.assertEqual(v2["runs"], [{
            "tag": "fluxvla_dit4dit_v2_pourwater_clean",
            "config": "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json",
            "policy": "fluxvla",
            "save_id": "fluxvla_dit4dit_v2_pourwater_clean",
        }])

    def test_v2_run_resolves_through_load_run(self):
        import yaml
        with tempfile.TemporaryDirectory() as d:
            ckpt = Path(d) / "run" / "checkpoints" / "slim-latest.safetensors"
            ckpt.parent.mkdir(parents=True)
            ckpt.write_bytes(b"x")
            (ckpt.parent.parent / "dataset_statistics.json").write_text("{}")
            run = dict(yaml.safe_load(self.V2_YAML.read_text())["runs"][0], checkpoint=str(ckpt))
            loaded = run_eval.load_run(run, self.CONFIGS)
            self.assertEqual(Path(loaded["ckpt"]), ckpt)


if __name__ == "__main__":
    unittest.main()
