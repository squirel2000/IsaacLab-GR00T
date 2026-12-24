"""Unit tests for gpu_monitor pure parsing/selection logic."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "shared" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "web"))

import gpu_monitor as gm


class ParseTests(unittest.TestCase):
    def test_parses_standard_csv(self):
        text = "0, 5, 1024\n1, 97, 71000\n"
        gpus = gm.parse_nvidia_smi(text)
        self.assertEqual(len(gpus), 2)
        self.assertEqual(gpus[0]["index"], 0)
        self.assertEqual(gpus[0]["util"], 5)
        self.assertAlmostEqual(gpus[0]["mem_gb"], 1024 / 1024)
        self.assertEqual(gpus[1]["index"], 1)
        self.assertAlmostEqual(gpus[1]["mem_gb"], 71000 / 1024)

    def test_reports_free_memory_when_total_is_given(self):
        # memory.total is the 4th column; free = total - used drives the "can this run fit?" test
        gpus = gm.parse_nvidia_smi("0, 0, 1024, 81559\n")
        self.assertAlmostEqual(gpus[0]["total_gb"], 81559 / 1024)
        self.assertAlmostEqual(gpus[0]["free_gb"], (81559 - 1024) / 1024)

    def test_ignores_blank_and_garbage_lines(self):
        text = "\nindex, utilization.gpu, memory.used\n0, 0, 12\n"  # header-ish line skipped
        gpus = gm.parse_nvidia_smi(text)
        self.assertEqual([g["index"] for g in gpus], [0])

    def test_na_fields_treated_as_busy(self):
        gpus = gm.parse_nvidia_smi("0, [N/A], [N/A]\n")
        self.assertEqual(gpus[0]["util"], 100)
        self.assertGreater(gpus[0]["mem_gb"], 1000)


class PickTests(unittest.TestCase):
    def test_picks_lowest_idle_index(self):
        gpus = [{"index": 0, "util": 3, "mem_gb": 0.5},
                {"index": 1, "util": 1, "mem_gb": 0.2}]
        self.assertEqual(gm.pick_idle_gpu(gpus, 10, 5.0), 0)

    def test_skips_busy_util(self):
        gpus = [{"index": 0, "util": 80, "mem_gb": 0.5},
                {"index": 1, "util": 2, "mem_gb": 0.2}]
        self.assertEqual(gm.pick_idle_gpu(gpus, 10, 5.0), 1)

    def test_skips_busy_memory(self):
        gpus = [{"index": 0, "util": 2, "mem_gb": 60.0},   # idle util but loaded memory
                {"index": 1, "util": 2, "mem_gb": 0.2}]
        self.assertEqual(gm.pick_idle_gpu(gpus, 10, 5.0), 1)

    def test_all_busy_returns_none(self):
        gpus = [{"index": 0, "util": 90, "mem_gb": 70},
                {"index": 1, "util": 95, "mem_gb": 70}]
        self.assertIsNone(gm.pick_idle_gpu(gpus, 10, 5.0))

    def test_priority_prefers_gpu1_when_both_idle(self):
        gpus = [{"index": 0, "util": 2, "mem_gb": 0.2},
                {"index": 1, "util": 2, "mem_gb": 0.2}]
        self.assertEqual(gm.pick_idle_gpu(gpus, 10, 5.0, priority=[1, 0]), 1)

    def test_priority_falls_back_when_preferred_busy(self):
        gpus = [{"index": 0, "util": 2, "mem_gb": 0.2},
                {"index": 1, "util": 90, "mem_gb": 70}]   # GPU1 busy -> fall back to GPU0
        self.assertEqual(gm.pick_idle_gpu(gpus, 10, 5.0, priority=[1, 0]), 0)


class ForcedGpuTests(unittest.TestCase):
    """models.<name>.force_gpu overrides training.force_gpu for that model only; absent
    (or null) falls back to the global value -- today's behavior for gr00t_n17/dm05."""

    class _State:
        def __init__(self, model):
            self.model = model

    def _cfg(self, global_force, model_block):
        return {"training": {"force_gpu": global_force},
                "active_model": "gr00t_n17",
                "models": {"gr00t_n17": {}, "fluxvla_gr00t_n17": model_block}}

    def test_model_level_value_wins(self):
        self.assertEqual(gm.forced_gpu(self._cfg(1, {"force_gpu": 0}),
                                       self._State("fluxvla_gr00t_n17")), 0)

    def test_model_without_key_uses_global(self):
        self.assertEqual(gm.forced_gpu(self._cfg(1, {}), self._State("gr00t_n17")), 1)
        self.assertIsNone(gm.forced_gpu(self._cfg(None, {}), self._State("gr00t_n17")))

    def test_model_level_null_uses_global(self):
        self.assertEqual(gm.forced_gpu(self._cfg(1, {"force_gpu": None}),
                                       self._State("fluxvla_gr00t_n17")), 1)

    def test_state_without_model_or_models_block_uses_global(self):
        self.assertEqual(gm.forced_gpu({"training": {"force_gpu": 0}}, object()), 0)

    def test_run_uses_the_model_level_pin(self):
        rec = {}

        class State(self._State):
            def record_output(self, k, v):
                rec[k] = v

        cfg = self._cfg(1, {"force_gpu": 0})
        cfg["training"].update(gpu_idle_threshold_util=10, gpu_idle_threshold_mem_gb=5.0)
        from unittest import mock
        with mock.patch.object(gm, "connect_with_retry", return_value=object()), \
             mock.patch.object(gm, "query_gpus", return_value=[{"index": 0, "util": 0, "mem_gb": 0.0}]), \
             mock.patch.object(gm, "wait_for_idle_gpu", side_effect=AssertionError("must not wait")):
            self.assertEqual(gm.run(cfg, State("fluxvla_gr00t_n17")), 0)
        self.assertEqual(rec["gpu_id"], 0)


if __name__ == "__main__":
    unittest.main()
