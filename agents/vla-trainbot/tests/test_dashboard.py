"""Unit tests for dashboard.build_status + pipeline_progress merge."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "web"))

import dashboard as dash
import pipeline_progress as pp
from pipeline_state import ORDER


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self._orig = pp.PROGRESS_PATH
        pp.PROGRESS_PATH = Path(tempfile.mkdtemp()) / "progress.json"
        self.addCleanup(lambda: setattr(pp, "PROGRESS_PATH", self._orig))

    def test_update_and_read_merge(self):
        pp.update("download", done=5, total=10, pct=50.0)
        d = pp.read()
        self.assertEqual(d["phase"], "download")
        self.assertEqual(d["download"]["pct"], 50.0)
        pp.update("download", rate_mbps=88)            # merge into same phase
        d = pp.read()
        self.assertEqual(d["download"]["done"], 5)      # preserved
        self.assertEqual(d["download"]["rate_mbps"], 88)

    def test_phase_switch_keeps_prior(self):
        pp.update("download", done=10)
        pp.update("deploy", done=1)
        d = pp.read()
        self.assertEqual(d["phase"], "deploy")
        self.assertIn("download", d)                    # prior phase retained

    def test_read_missing_is_empty(self):
        pp.PROGRESS_PATH = Path(tempfile.mkdtemp()) / "nope.json"
        self.assertEqual(pp.read(), {})


class BuildStatusTests(unittest.TestCase):
    STATE = {"current": "DOWNLOADING", "profile": "n1d7",
             "data": {"gpu_id": 1, "zip_name": "x.zip", "runid": "r", "zip_size": 26_000_000_000},
             "stages": {"TRAINING": {"status": "done", "attempts": 1}}}
    PROGRESS = {"phase": "download", "updated_at": "2026-06-09T09:30:00",
                "download": {"done": 5, "total": 10, "pct": 50.0, "rate_mbps": 88}}
    METRICS = [{"step": 10, "loss": 0.5}, {"step": 20, "loss": 0.3}]

    def test_shape(self):
        out = dash.build_status(self.STATE, self.PROGRESS, self.METRICS, partial_bytes=5)
        self.assertEqual(out["current"], "DOWNLOADING")
        self.assertEqual([s["name"] for s in out["stages"]], [s.value for s in ORDER])
        tr = next(s for s in out["stages"] if s["name"] == "TRAINING")
        self.assertEqual(tr["status"], "done")
        pend = next(s for s in out["stages"] if s["name"] == "REPORTING")
        self.assertEqual(pend["status"], "pending")     # default for unstarted stages
        self.assertEqual(out["loss"]["steps"], [10, 20])
        self.assertEqual(out["partial_download_bytes"], 5)
        self.assertNotIn("wifi", out)                    # Wi-Fi-switching is gone (Task 2)
        self.assertEqual(out["progress"]["download"]["pct"], 50.0)

    def test_series_split_by_metric(self):
        metrics = [
            {"step": 10, "loss": 0.5, "lr": 1e-4, "grad_norm": 2.0},
            {"step": 20, "loss": 0.3, "lr": 9e-5, "grad_norm": 1.5},
            {"step": 20, "eval_loss": 0.4},
        ]
        out = dash.build_status({"current": "TRAINING"}, {}, metrics)
        s = out["series"]
        self.assertEqual(s["train_loss"]["vals"], [0.5, 0.3])
        self.assertEqual(s["eval_loss"]["vals"], [0.4])
        self.assertEqual(s["eval_loss"]["steps"], [20])
        self.assertEqual(s["grad_norm"]["steps"], [10, 20])
        self.assertEqual(s["lr"]["vals"], [1e-4, 9e-5])

    def test_done_marks_terminal_stage(self):
        out = dash.build_status({"current": "DONE", "stages": {}}, {}, [])
        done = next(s for s in out["stages"] if s["name"] == "DONE")
        self.assertEqual(done["status"], "done")     # terminal chip shows green

    def test_downsample_caps_points(self):
        big = list(range(5000))
        out = dash.build_status({"current": "TRAINING"}, {},
                                [{"step": i, "loss": 1.0} for i in big])
        self.assertLessEqual(len(out["loss"]["steps"]), dash._MAX_POINTS + 1)
        self.assertEqual(out["loss"]["steps"][-1], 4999)   # last point kept


class ParsePegasusHwTests(unittest.TestCase):
    SAMPLE = (
        "===GPU===\n"
        "0, GPU-aaaa, NVIDIA H100 80GB HBM3, 25, 8739, 81559, 42\n"
        "1, GPU-bbbb, NVIDIA H100 80GB HBM3, 0, 6, 81559, 35\n"
        "===APPS===\n"
        "GPU-aaaa, 12345, python3, 8000\n"
        "===CPU===\n"
        "32\n"
        "1.20 1.05 0.98 3/512 98765\n"
        "128000 45000\n"
    )

    def test_parses_gpus(self):
        out = dash.parse_pegasus_hw(self.SAMPLE)
        self.assertEqual(len(out["gpus"]), 2)
        g0 = out["gpus"][0]
        self.assertEqual(g0["index"], 0)
        self.assertEqual(g0["name"], "NVIDIA H100 80GB HBM3")
        self.assertEqual(g0["util"], 25)
        self.assertEqual(g0["mem_used_mb"], 8739)
        self.assertEqual(g0["mem_total_mb"], 81559)
        self.assertEqual(g0["temp_c"], 42)

    def test_joins_apps_to_gpu_index_via_uuid(self):
        out = dash.parse_pegasus_hw(self.SAMPLE)
        self.assertEqual(len(out["apps"]), 1)
        app = out["apps"][0]
        self.assertEqual(app["gpu_index"], 0)          # resolved from GPU-aaaa's uuid
        self.assertEqual(app["pid"], 12345)
        self.assertEqual(app["name"], "python3")
        self.assertEqual(app["mem_mb"], 8000)

    def test_parses_cpu_summary(self):
        out = dash.parse_pegasus_hw(self.SAMPLE)
        self.assertEqual(out["cpu"], {"cores": 32, "load1": 1.20, "load5": 1.05,
                                      "load15": 0.98, "mem_total_mb": 128000,
                                      "mem_used_mb": 45000})

    def test_no_apps_running_is_empty_not_error(self):
        text = "===GPU===\n0, GPU-aaaa, H100, 0, 6, 81559, 30\n===APPS===\n===CPU===\n32\n0.1 0.1 0.1 1/1 1\n1000 100\n"
        out = dash.parse_pegasus_hw(text)
        self.assertEqual(out["apps"], [])
        self.assertEqual(len(out["gpus"]), 1)

    def test_malformed_cpu_section_yields_none_not_crash(self):
        text = "===GPU===\n0, GPU-aaaa, H100, 0, 6, 81559, 30\n===APPS===\n===CPU===\ngarbage\n"
        out = dash.parse_pegasus_hw(text)
        self.assertIsNone(out["cpu"])
        self.assertEqual(len(out["gpus"]), 1)          # GPU section still parses independently


class PegasusHwCacheTimeoutTests(unittest.TestCase):
    # Real bug found live (2026-09-20/21): a wedged `pg.connect`/`pg.sh` call (no timeout
    # of its own) blocked this cache's background thread for 8+ hours -- `updated_at` froze
    # while `error` stayed `null`, because the loop never made it back to its own except
    # block to record anything. `_tick()` must always return within `_ITER_TIMEOUT_S`
    # regardless of how long the underlying fetch actually takes.
    def test_tick_does_not_block_past_iter_timeout_when_fetch_hangs(self):
        cache = dash._PegasusHwCache({}, start=False)
        cache._ITER_TIMEOUT_S = 0.2
        release = threading.Event()

        def hung_fetch():
            release.wait(5)  # simulates a wedged network call; test releases it at the end
            return {"gpus": [], "apps": [], "cpu": None, "error": None, "updated_at": "later"}

        cache._fetch_once = hung_fetch
        t0 = time.monotonic()
        cache._tick()
        elapsed = time.monotonic() - t0

        self.assertLess(elapsed, 2.0)                  # returned promptly, not after 5s
        self.assertIn("timed out", cache.value["error"])
        self.assertIsNone(cache._session)               # forced reconnect next tick
        release.set()                                   # let the leaked worker thread exit

    def test_tick_records_successful_fetch(self):
        cache = dash._PegasusHwCache({}, start=False)
        cache._fetch_once = lambda: {"gpus": [{"index": 0}], "apps": [], "cpu": None,
                                     "error": None, "updated_at": "now"}
        cache._tick()
        self.assertIsNone(cache.value["error"])
        self.assertEqual(cache.value["updated_at"], "now")


if __name__ == "__main__":
    unittest.main()
