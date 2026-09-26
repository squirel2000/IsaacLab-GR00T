# agents/vla-trainbot/tests/test_local_eval.py
"""Unit tests for the LOCAL_EVAL stage's pure config-building + log-parsing helpers."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))

import local_eval


class BuildLocalEvalConfigTests(unittest.TestCase):
    def test_uses_local_episode_count_not_smoke_count(self):
        class FakePlugin:
            name = "dm05"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/dm05_openarm_o6.json")

        spec_text = local_eval.build_local_eval_config(
            {"eval": {"local_episodes": 200, "task": "Isaac-Pour-Water-OpenArm-DexHand-v0"}},
            "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/dm05/pourwater_lora_3cam",
            "pourwater_lora_3cam", FakePlugin())
        import yaml
        spec = yaml.safe_load(spec_text)
        self.assertEqual(spec["defaults"]["target"], 200)
        self.assertEqual(spec["runs"][0]["policy"], "dm05")

    def test_multitask_overridable_defaults_true(self):
        # Real bug found live (2026-09-19): "multitask": True was hardcoded, copied
        # verbatim from the can-sorting-only convention. When True, evalbot's
        # gr00t_infer_agent.py unconditionally reads obs["scene_obs"]["target_object_color"]
        # (a can-sorting-specific key) -- pour-water's scene_obs has no such key at all,
        # so a real eval run crashed with KeyError after the sim was fully up and running.
        # Must be overridable so pour-water (and future non-multitask tasks) can disable it.
        class FakePlugin:
            name = "gr00t"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        import yaml
        default_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {}}, "/ckpt", "run1", FakePlugin()))
        self.assertTrue(default_spec["defaults"]["multitask"])

        pourwater_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {"multitask": False}}, "/ckpt", "run1", FakePlugin()))
        self.assertFalse(pourwater_spec["defaults"]["multitask"])

    def test_pov_list_overridable_defaults_head_only(self):
        # Real bug found live (2026-09-19): "pov_list": ["head"] was hardcoded, copied
        # from the single-camera can-sorting convention. With exactly one camera named
        # "head", evalbot's gr00t_infer_agent.py takes a backward-compat branch and sends
        # the old bare "video.camera" wire key -- but the pour-water checkpoint is a
        # 3-camera preset (confirmed via its own processor_config.json: registers
        # camera_head/camera_wrist_L/camera_wrist_R, never bare "camera"), so the server
        # rejects it with "Video key 'camera_head' must be in observation".
        class FakePlugin:
            name = "gr00t"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        import yaml
        default_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {}}, "/ckpt", "run1", FakePlugin()))
        self.assertEqual(default_spec["defaults"]["pov_list"], ["head"])

        pourwater_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {"pov_list": ["head", "wrist_L", "wrist_R"]}}, "/ckpt", "run1", FakePlugin()))
        self.assertEqual(pourwater_spec["defaults"]["pov_list"], ["head", "wrist_L", "wrist_R"])

    def test_config_path_is_absolute(self):
        # run_eval.py resolves a relative "config" path against the eval_config.yaml's own
        # directory (its `cfg_dir = args.config.resolve().parent`), not the repo root. Since
        # this stage writes its yaml to a tempfile (not the repo), a relative config path
        # here resolves to a nonexistent location (e.g. /tmp/agents/evalbot/...). Must be
        # absolute so it resolves correctly regardless of where the yaml itself lives.
        class FakePlugin:
            name = "gr00t_n17"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        import yaml
        spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {}}, "/some/checkpoint", "run1", FakePlugin()))
        self.assertTrue(Path(spec["runs"][0]["config"]).is_absolute())

    def test_local_headless_overridable_defaults_true(self):
        class FakePlugin:
            name = "gr00t_n17"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        import yaml
        default_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {}}, "/ckpt", "run1", FakePlugin()))
        self.assertTrue(default_spec["defaults"]["headless"])

        visible_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {"local_headless": False}}, "/ckpt", "run1", FakePlugin()))
        self.assertFalse(visible_spec["defaults"]["headless"])

    def test_display_env_injected_only_when_not_headless(self):
        # Real bug found live 2026-09-21: local_headless=false correctly omits
        # --headless, but the orchestrator is normally launched detached (nohup, no
        # controlling terminal) so its own os.environ has no DISPLAY for the client
        # subprocess to inherit -- the sim ran with no visible window despite the
        # setting being honored everywhere else. run_eval.py's main() only merges
        # env["display"] into the client's env when not headless, so it must be
        # populated here regardless of the orchestrator's own launch environment.
        class FakePlugin:
            name = "gr00t_n17"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        import yaml
        headless_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {}}, "/ckpt", "run1", FakePlugin()))
        self.assertEqual(headless_spec["env"]["display"], {})

        visible_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {"local_headless": False}}, "/ckpt", "run1", FakePlugin()))
        self.assertEqual(visible_spec["env"]["display"]["DISPLAY"], ":0")
        self.assertEqual(visible_spec["env"]["display"]["XAUTHORITY"], "/home/asus/.Xauthority")

        custom_spec = yaml.safe_load(local_eval.build_local_eval_config(
            {"eval": {"local_headless": False, "local_display": ":1",
                      "local_xauthority": "/tmp/.Xauth"}}, "/ckpt", "run1", FakePlugin()))
        self.assertEqual(custom_spec["env"]["display"]["DISPLAY"], ":1")
        self.assertEqual(custom_spec["env"]["display"]["XAUTHORITY"], "/tmp/.Xauth")


class ParseLocalEvalLogTests(unittest.TestCase):
    def test_reuses_eval_runner_parser_shape(self):
        text = "Episode 0 finished after 120 steps (Success: True, ...)\n" \
               "Episode 1 finished after 140 steps (Success: False, ...)\n"
        agg = local_eval.parse_eval_log(text)
        self.assertEqual(agg, {"n": 2, "success": 1, "rate": 0.5})


class NoProxyEnvTests(unittest.TestCase):
    def test_strips_proxy_vars_but_keeps_everything_else(self):
        # Real bug found live 2026-09-20: the orchestrator is launched with ALL_PROXY set
        # (so pegasus.py can reach the H100 over its SOCKS5 tunnel). subprocess.run()
        # inherits os.environ by default, so that leaked into run_eval.py's policy-server
        # subprocess -- which runs inside engines/vla/Isaac-GR00T/.venv, a venv with no
        # `pysocks` -- and crashed model loading with "Missing dependencies for SOCKS
        # support" even though the HF processor repo was already fully cached locally.
        # LOCAL_EVAL finished in 10s reporting 0 episodes instead of surfacing this.
        with mock.patch.dict(
            "os.environ",
            {"ALL_PROXY": "socks5h://127.0.0.1:1080", "PATH": "/usr/bin", "FOO": "bar"},
            clear=True,
        ):
            env = local_eval._no_proxy_env()
        self.assertNotIn("ALL_PROXY", env)
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["FOO"], "bar")


class RunZeroEpisodesTests(unittest.TestCase):
    def test_zero_episodes_raises_instead_of_silently_recording_zero(self):
        # run_eval.py's own crash-resilience retries the client until max_attempts then
        # returns rc=0 even if the policy server crashed on startup -- so 0 parsed episodes
        # must be treated as a failure here, not recorded as a legitimate 0% success run.
        class FakePlugin:
            name = "gr00t"
            checkpoint_output_dir = "artifacts/checkpoints/gr00t/"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        class FakeState:
            def get(self, key, default=None):
                return "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/gr00t/run1" if key == "checkpoint_local" else default
            def record_outputs(self, **kw):
                raise AssertionError("must not record outputs when 0 episodes were parsed")

        with mock.patch.object(local_eval.subprocess, "run") as mock_run, \
             mock.patch.object(local_eval.Path, "read_text", return_value=""), \
             mock.patch.object(local_eval.Path, "exists", return_value=True):
            mock_run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            with self.assertRaises(RuntimeError):
                local_eval.run({"eval": {}}, FakeState(), FakePlugin())


class LocalEvalCheckpointHookTests(unittest.TestCase):
    """LOCAL_EVAL hands run_eval.py `plugin.local_eval_checkpoint(checkpoint_local)` as the
    run's checkpoint (FluxVLA needs the .safetensors FILE; run_eval.check_fluxvla_checkpoint
    rejects a directory), while the eval tag / log names stay keyed on the run DIR name."""

    def _run(self, plugin):
        seen = {}

        class FakeState:
            def get(self, key, default=None):
                return ("/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/run1"
                        if key == "checkpoint_local" else default)
            def record_outputs(self, **kw):
                seen.update(kw)

        def fake_build(config, ckpt, run_name, plugin_):
            seen["ckpt"], seen["run_name"] = ckpt, run_name
            return "defaults: {}\n"

        with mock.patch.object(local_eval, "build_local_eval_config", side_effect=fake_build), \
             mock.patch.object(local_eval.subprocess, "run") as mock_run, \
             mock.patch.object(local_eval.Path, "read_text",
                               return_value="Episode 0 (Success: True)\n"), \
             mock.patch.object(local_eval.Path, "exists", return_value=True), \
             mock.patch.object(local_eval.Path, "write_text"):
            mock_run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            local_eval.run({"eval": {}}, FakeState(), plugin)
        return seen

    def test_plugin_hook_selects_the_checkpoint_file(self):
        class FluxLikePlugin:
            name = "fluxvla"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json")
            def local_eval_checkpoint(self, checkpoint_local):
                return checkpoint_local / "checkpoints" / "latest-checkpoint.safetensors"

        seen = self._run(FluxLikePlugin())
        self.assertEqual(str(seen["ckpt"]),
                         "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/"
                         "run1/checkpoints/latest-checkpoint.safetensors")
        self.assertEqual(seen["run_name"], "run1")
        self.assertEqual(seen["local_eval_episodes"], 1)

    def test_plugin_without_hook_passes_checkpoint_local_unchanged(self):
        class GrootLikePlugin:
            name = "gr00t"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")

        seen = self._run(GrootLikePlugin())
        self.assertEqual(str(seen["ckpt"]),
                         "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/run1")
        self.assertEqual(seen["run_name"], "run1")
