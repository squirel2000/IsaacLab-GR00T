"""Orchestration tests for pipeline_runner: ordering, resume, no-repeat.

Stage handlers and the network are mocked, so this exercises the state-machine driving
logic without any live Pegasus/asus-4090/Wi-Fi access.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "shared" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "web"))

import pegasus_preflight
import pipeline_runner as pr
from pipeline_state import PipelineState, Stage, ORDER

CONFIG = {"wifi": {"external": "cj", "local": "omap",
                   "internet_check_ip": "8.8.8.8", "net_ready_timeout_sec": 60},
          "pegasus": {"socks5_host": "127.0.0.1", "socks5_port": 1080}}


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "pipeline_state.json"
        self.calls = []           # ordered (stage) handler invocations
        # network is a no-op that always "succeeds"
        p = mock.patch.object(pr.net_util, "ensure_reachable", lambda *a, **k: True)
        p.start(); self.addCleanup(p.stop)
        # pegasus preflight check is also mocked
        p = mock.patch.object(pegasus_preflight, "ensure_pegasus_tunnel", lambda *a, **k: None)
        p.start(); self.addCleanup(p.stop)

    def _handlers(self, failing=None):
        """Build a handlers dict recording calls; ``failing`` stage raises once.

        Covers every real (non-IDLE, non-DONE) stage in Stage.ORDER rather than just
        today's ``pr.HANDLERS`` keys, so this orchestration test keeps exercising the
        full state-machine walk even for a stage (e.g. LOCAL_EVAL) whose handler module
        hasn't landed yet.
        """
        self._failed_once = set()

        def make(stage):
            def fn(config, state, *_plugin):
                # TRAINING/EVAL/DOWNLOADING are called with a trailing `plugin` arg
                # (see pipeline_runner.run_pipeline); every other stage is called
                # without one. Accepting *_plugin covers both uniformly.
                self.calls.append(stage)
                if failing == stage and stage not in self._failed_once:
                    self._failed_once.add(stage)
                    raise RuntimeError("boom")
            return fn
        return {s: make(s) for s in ORDER if s not in (Stage.IDLE, Stage.DONE)}

    def test_happy_path_order(self):
        with mock.patch.object(pr, "HANDLERS", self._handlers()):
            state = PipelineState.load(self.tmp)
            pr.run_pipeline(CONFIG, state, "gr00t_n17")
        self.assertEqual(self.calls, [Stage.GPU_WAIT, Stage.TRAINING, Stage.EVAL,
                                      Stage.DOWNLOADING, Stage.LOCAL_EVAL, Stage.REPORTING])
        self.assertIs(state.current, Stage.DONE)

    def test_resume_after_failure_no_repeat(self):
        handlers = self._handlers(failing=Stage.TRAINING)
        # first run: fails at TRAINING
        with mock.patch.object(pr, "HANDLERS", handlers):
            state = PipelineState.load(self.tmp)
            with self.assertRaises(SystemExit):
                pr.run_pipeline(CONFIG, state, "gr00t_n17")
        self.assertIs(state.current, Stage.TRAINING)
        self.assertEqual(state.status(Stage.TRAINING), "failed")
        self.assertEqual(self.calls, [Stage.GPU_WAIT, Stage.TRAINING])

        # resume: reload from disk (simulating a restart), TRAINING now succeeds
        self.calls.clear()
        with mock.patch.object(pr, "HANDLERS", handlers):
            state2 = PipelineState.load(self.tmp)
            pr.run_pipeline(CONFIG, state2, "gr00t_n17")
        # GPU_WAIT is NOT re-run; resumes at TRAINING through to the end
        self.assertEqual(self.calls, [Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING,
                                      Stage.LOCAL_EVAL, Stage.REPORTING])
        self.assertIs(state2.current, Stage.DONE)
        self.assertEqual(state2.attempts(Stage.TRAINING), 2)   # 1 failed + 1 success
        self.assertEqual(state2.attempts(Stage.GPU_WAIT), 1)   # ran exactly once

    def test_idle_auto_advances(self):
        with mock.patch.object(pr, "HANDLERS", self._handlers()):
            state = PipelineState.load(self.tmp)
            self.assertIs(state.current, Stage.IDLE)
            pr.run_pipeline(CONFIG, state, "gr00t_n17")
        # IDLE produced no handler call but the run still completed
        self.assertNotIn(Stage.IDLE, self.calls)
        self.assertIs(state.current, Stage.DONE)


MODELS_CONFIG = {"active_model": "gr00t_n17",
                 "models": {"gr00t_n17": {}, "dm05": {}, "fluxvla_gr00t_n17": {}}}


class ResolveRunModelTests(unittest.TestCase):
    """A resume without --model must keep the in-flight run's model (review I2)."""

    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "pipeline_state.json"

    def _state(self, current, model):
        state = PipelineState(self.path, current=current, model=model)
        state.save()
        return state

    def test_in_flight_resume_without_cli_model_uses_saved_model(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, None), "fluxvla_gr00t_n17")

    def test_in_flight_resume_with_matching_cli_model_is_allowed(self):
        state = self._state(Stage.DOWNLOADING, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, "fluxvla_gr00t_n17"),
                         "fluxvla_gr00t_n17")

    def test_in_flight_resume_with_different_cli_model_refuses(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        with self.assertRaises(SystemExit) as cm:
            pr.resolve_run_model(MODELS_CONFIG, state, "gr00t_n17")
        msg = str(cm.exception)
        self.assertIn("fluxvla_gr00t_n17", msg)
        self.assertIn("--reset", msg)

    def test_reset_lets_a_different_cli_model_through(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, "gr00t_n17", reset=True),
                         "gr00t_n17")

    def test_reset_without_cli_model_uses_active_model(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, None, reset=True), "gr00t_n17")

    def test_fresh_idle_run_keeps_cli_then_active_model(self):
        state = self._state(Stage.IDLE, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, None), "gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, "dm05"), "dm05")

    def test_done_run_is_not_in_flight(self):
        state = self._state(Stage.DONE, "fluxvla_gr00t_n17")
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, "dm05"), "dm05")

    def test_in_flight_state_without_model_falls_back_to_active_model(self):
        state = self._state(Stage.TRAINING, None)
        self.assertEqual(pr.resolve_run_model(MODELS_CONFIG, state, None), "gr00t_n17")

    def test_bootstrap_resumes_saved_model_and_run_pipeline_keeps_it(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        with mock.patch.object(pr.pc, "load_config", lambda *_a, **_k: dict(MODELS_CONFIG)), \
             mock.patch.object(pr.PipelineState, "load", classmethod(lambda cls, *a, **k: state)):
            _, loaded, name = pr.bootstrap(None, None)
        self.assertIs(loaded, state)
        self.assertEqual(name, "fluxvla_gr00t_n17")

    def test_bootstrap_refuses_model_switch_unless_reset(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        with mock.patch.object(pr.pc, "load_config", lambda *_a, **_k: dict(MODELS_CONFIG)), \
             mock.patch.object(pr.PipelineState, "load", classmethod(lambda cls, *a, **k: state)):
            with self.assertRaises(SystemExit):
                pr.bootstrap(None, "gr00t_n17")
            _, _, name = pr.bootstrap(None, "gr00t_n17", reset=True)
        self.assertEqual(name, "gr00t_n17")

    def test_bootstrap_for_status_or_stop_does_not_refuse(self):
        state = self._state(Stage.TRAINING, "fluxvla_gr00t_n17")
        with mock.patch.object(pr.pc, "load_config", lambda *_a, **_k: dict(MODELS_CONFIG)), \
             mock.patch.object(pr.PipelineState, "load", classmethod(lambda cls, *a, **k: state)):
            _, _, name = pr.bootstrap(None, "gr00t_n17", check_model=False)
        self.assertEqual(name, "gr00t_n17")


if __name__ == "__main__":
    unittest.main()
