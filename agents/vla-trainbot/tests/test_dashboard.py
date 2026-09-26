"""Unit tests for dashboard.build_status + pipeline_progress merge."""
import subprocess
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
    STATE = {"current": "DOWNLOADING", "model": "n1d7",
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


class ParsePegasusProcsTests(unittest.TestCase):
    # Real examples verified live on Pegasus (2026-09-25, see task-13 brief).
    OPENWAM = ("47300\t47299\tgallop\t1-19:29:11\t1\t/data/VLA/OpenWAM\t"
               "/data/VLA/OpenWAM/.venv/bin/python3 -u scripts/train.py dataloader=openarm_o6")
    FLUXVLA = ("51200\t51199\tgallop\t2:14:03\t0\t/data/VLA/tingying/engines/vla/FluxVLA\t"
               "/data/VLA/tingying/engines/vla/FluxVLA/.venv/bin/python -u scripts/train.py "
               "--config /data/VLA/tingying/engines/vla/FluxVLA/configs/gr00tn17_openarm_o6_pourwater.py "
               "--work-dir /data/VLA/tingying/runs/x")

    def _text(self, *proc_lines: str) -> str:
        return "===GPU===\n===APPS===\n===CPU===\n===PROCS===\n" + "\n".join(proc_lines) + "\n"

    def test_parses_realistic_fixture(self):
        out = dash.parse_pegasus_procs(self._text(self.OPENWAM, self.FLUXVLA))
        self.assertEqual(len(out), 2)
        p0 = out[0]
        self.assertEqual(p0["pid"], 47300)
        self.assertEqual(p0["ppid"], 47299)
        self.assertEqual(p0["user"], "gallop")
        self.assertEqual(p0["etime"], "1-19:29:11")
        self.assertEqual(p0["cvd"], "1")
        self.assertEqual(p0["cwd"], "/data/VLA/OpenWAM")
        self.assertIn("scripts/train.py", p0["args"])
        self.assertFalse(p0["mine"])
        p1 = out[1]
        self.assertTrue(p1["mine"])                 # cwd under /data/VLA/tingying/

    def test_unset_cvd_parses_as_empty_string(self):
        line = "100\t1\tgallop\t0:05\t\t/home/gallop\t/usr/bin/python3 foo.py"
        out = dash.parse_pegasus_procs(self._text(line))
        self.assertEqual(out[0]["cvd"], "")

    def test_parse_pegasus_procs_keeps_parent_and_child_as_separate_raw_rows(self):
        # Round-3 user-feedback fix (2026-09-26): parse_pegasus_procs no longer collapses a
        # torchrun parent into its child itself -- it stays the raw, uncollapsed tree (both
        # rows present, `ppid` intact) so group_pegasus_jobs can build a job's whole launch
        # chain from it, not just its immediate parent. See ParsePegasusJobsTests below for
        # the actual one-row-per-job behavior users see now.
        parent = "9000\t1\tgallop\t0:10\t0,1\t/data/VLA/x\t.venv/bin/python -m torch.distributed.run --nproc_per_node=2 scripts/train.py"
        child = "9001\t9000\tgallop\t0:09\t0,1\t/data/VLA/x\t.venv/bin/python scripts/train.py dataloader=openarm_o6"
        out = dash.parse_pegasus_procs(self._text(parent, child))
        self.assertEqual({p["pid"] for p in out}, {9000, 9001})
        child_row = next(p for p in out if p["pid"] == 9001)
        self.assertEqual(child_row["ppid"], 9000)

    def test_cvd_to_gpus_index_form(self):
        self.assertEqual(dash._cvd_to_gpus("0,1", {}), [0, 1])

    def test_cvd_to_gpus_unset_is_all(self):
        self.assertEqual(dash._cvd_to_gpus("", {}), "all")

    def test_cvd_to_gpus_uuid_form(self):
        uuid_to_index = {"GPU-aaaa": 0, "GPU-bbbb": 1}
        self.assertEqual(dash._cvd_to_gpus("GPU-bbbb", uuid_to_index), [1])

    def test_pegasus_hw_payload_gains_procs(self):
        text = ("===GPU===\n"
                "0, GPU-aaaa, NVIDIA H100 80GB HBM3, 25, 8739, 81559, 42\n"
                "1, GPU-bbbb, NVIDIA H100 80GB HBM3, 0, 6, 81559, 35\n"
                "===APPS===\n"
                "===CPU===\n"
                "32\n1.20 1.05 0.98 3/512 98765\n128000 45000\n"
                "===PROCS===\n"
                + self.OPENWAM + "\n" +
                "51000\t1\tgallop\t0:30\tGPU-bbbb\t/data/VLA/x\t.venv/bin/python scripts/train.py\n")
        out = dash.parse_pegasus_hw(text)
        self.assertEqual(len(out["procs"]), 2)
        by_pid = {p["pid"]: p for p in out["procs"]}
        self.assertEqual(by_pid[47300]["gpus"], [1])            # CVD=1 -> index 1
        self.assertEqual(by_pid[51000]["gpus"], [1])            # CVD=GPU-bbbb -> index 1
        gpu1 = next(g for g in out["gpus"] if g["index"] == 1)
        gpu0 = next(g for g in out["gpus"] if g["index"] == 0)
        self.assertEqual({p["pid"] for p in gpu1["procs"]}, {47300, 51000})
        self.assertEqual(gpu0["procs"], [])

    def test_cvd_to_gpus_unresolved_tokens_return_empty_list_not_all(self):
        # A uuid that isn't in this snapshot's GPU list must not silently resolve to "all".
        self.assertEqual(dash._cvd_to_gpus("GPU-unknown", {"GPU-aaaa": 0}), [])

    def test_unresolved_cvd_process_stays_in_top_level_procs_not_any_gpu(self):
        # Review finding (round 1): a process whose CVD doesn't resolve to any known GPU used
        # to vanish from the UI entirely (not "all", not in any gpu's own list, and the old
        # "other" panel filter only looked for gpus=="all"). The fix is in the HTML/JS layer
        # (routes gpus==[] to the "other" panel too) -- this test locks down the payload
        # contract that fix depends on: the process must still be present in the top-level
        # `procs` list (nothing is dropped server-side), just absent from every gpu's list.
        text = ("===GPU===\n"
                "0, GPU-aaaa, H100, 10, 100, 81559, 40\n"
                "===APPS===\n===CPU===\n32\n0.1 0.1 0.1 1/1 1\n1000 100\n"
                "===PROCS===\n"
                "70000\t1\tgallop\t0:05\tGPU-unknown\t/data/x\t.venv/bin/python scripts/train.py\n")
        out = dash.parse_pegasus_hw(text)
        pids = {p["pid"] for p in out["procs"]}
        self.assertIn(70000, pids)                              # not silently dropped
        proc = next(p for p in out["procs"] if p["pid"] == 70000)
        self.assertEqual(proc["gpus"], [])                       # unresolved, not "all"
        self.assertEqual(proc["cvd"], "GPU-unknown")             # raw value preserved for the UI
        gpu0 = out["gpus"][0]
        self.assertEqual(gpu0["procs"], [])                      # not attributed to any GPU

    def test_procs_truncated_parses_from_marker_section(self):
        text = ("===GPU===\n===APPS===\n===CPU===\n"
                "===PROCS===\n" + self.OPENWAM + "\n"
                "===PROCS_TRUNCATED===\n7\n")
        out = dash.parse_pegasus_hw(text)
        self.assertEqual(out["procs_truncated"], 7)

    def test_procs_truncated_defaults_to_zero_when_marker_missing(self):
        text = "===GPU===\n===APPS===\n===CPU===\n===PROCS===\n"
        out = dash.parse_pegasus_hw(text)
        self.assertEqual(out["procs_truncated"], 0)


def _proc(pid, ppid, args, gpus, cwd="/data/VLA/tingying/run", user="gallop", etime="1:00",
         mine=None):
    """Build one already-gpu-resolved proc dict, as `parse_pegasus_hw` hands
    `group_pegasus_jobs` (i.e. post `_cvd_to_gpus`) -- used directly since job grouping is a
    pure function over this shape, independent of the remote text format."""
    if mine is None:
        mine = dash._OWN_RUN_PREFIX in cwd or dash._OWN_RUN_PREFIX in args
    return {"pid": pid, "ppid": ppid, "user": user, "etime": etime, "cvd": "", "cwd": cwd,
           "args": args, "gpus": gpus, "mine": mine}


class ParsePegasusJobsTests(unittest.TestCase):
    """Round-3 user-feedback fix (2026-09-26): the Pegasus tab used to list every process in a
    job as its own row (children inherit CUDA_VISIBLE_DEVICES, so one job could fan out into a
    dozen rows -- dataloader workers, torchrun's own launcher process, compile workers, ...).
    ``group_pegasus_jobs`` collapses a connected process tree into one job entry; this fixture
    mirrors the real shape reported live: a bash wrapper script that starts a `sleep` watchdog
    and a torchrun launcher, whose rank process forks 4 dataloader workers and a torch compile
    `__main__.py` worker -- 8 processes, meant to render as exactly 1 job."""

    RUN_SH = "/bin/bash /data/VLA/tingying/run/run_openarm_o6_from20k_remaining90k.sh"
    TORCHRUN = ("/data/VLA/tingying/run/.venv/bin/python "
               "/data/VLA/tingying/run/.venv/bin/torchrun --standalone --nproc-per-node 1 "
               "scripts/train.py --config gr00tn17_openarm_o6_pourwater.py")
    RANK = ("/data/VLA/tingying/run/.venv/bin/python -u scripts/train.py "
           "--config gr00tn17_openarm_o6_pourwater.py --work-dir /data/VLA/tingying/ckpt")
    COMPILE_WORKER = ("/data/VLA/tingying/run/.venv/bin/python "
                      "/data/VLA/tingying/run/.venv/lib/python3.10/site-packages/torch/"
                      "_inductor/compile_worker/__main__.py --workers=32")

    def _job_a_tree(self):
        # root(sh) -> sleep (trivial helper, folds into n_children)
        #          -> torchrun -> rank(train.py) -> 4x dataloader-worker forks (same argv)
        #                                        -> compile worker (__main__.py, deeper -> not main)
        return [
            _proc(1000, 1, self.RUN_SH, gpus=[0]),
            _proc(1001, 1000, "sleep 30", gpus=[0]),
            _proc(1002, 1000, self.TORCHRUN, gpus=[0]),
            _proc(1003, 1002, self.RANK, gpus=[0]),
            _proc(1004, 1003, self.RANK, gpus=[0]),
            _proc(1005, 1003, self.RANK, gpus=[0]),
            _proc(1006, 1003, self.RANK, gpus=[0]),
            _proc(1007, 1003, self.RANK, gpus=[0]),
            _proc(1008, 1003, self.COMPILE_WORKER, gpus=[0]),
        ]

    def _job_b_tree(self):
        # A second, independent, non-"mine" job on a different GPU: root IS torchrun directly
        # (no wrapper script), one rank child -- the minimal "torchrun -> train.py" shape.
        return [
            _proc(2000, 1,
                 "/data/VLA/OpenWAM/.venv/bin/python3 /data/VLA/OpenWAM/.venv/bin/torchrun "
                 "--nnodes 1 --nproc_per_node 1 scripts/train.py dataloader=openarm_o6",
                 gpus=[1], cwd="/data/VLA/OpenWAM", user="gallop", etime="6-09:00:00"),
            _proc(2001, 2000,
                 "/data/VLA/OpenWAM/.venv/bin/python3 -u scripts/train.py dataloader=openarm_o6",
                 gpus=[1], cwd="/data/VLA/OpenWAM"),
        ]

    def test_one_job_per_gpu_with_right_chain_main_script_and_count(self):
        procs = self._job_a_tree() + self._job_b_tree()
        jobs = dash.group_pegasus_jobs(procs)
        self.assertEqual(len(jobs), 2)                             # not 9+2 rows -- 2 jobs

        by_gpu = {j["gpus"][0]: j for j in jobs}                   # each job is on exactly 1 gpu
        self.assertEqual(set(by_gpu), {0, 1})

        job_a = by_gpu[0]
        self.assertEqual(job_a["root_pid"], 1000)
        self.assertEqual(job_a["chain"],
                         ["run_openarm_o6_from20k_remaining90k.sh", "torchrun", "train.py"])
        self.assertEqual(job_a["main_script"]["base"], "train.py")
        self.assertIn("scripts/train.py", job_a["main_script"]["full"])
        self.assertEqual(job_a["cwd"], "/data/VLA/tingying/run")
        self.assertEqual(job_a["user"], "gallop")
        self.assertEqual(job_a["etime"], "1:00")
        self.assertEqual(job_a["gpus"], [0])
        self.assertEqual(job_a["n_children"], 8)                   # 9-process tree minus the root
        self.assertTrue(job_a["mine"])                              # root cwd under .../tingying/
        self.assertEqual(set(job_a["pids"]), {1000, 1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008})

        job_b = by_gpu[1]
        self.assertEqual(job_b["root_pid"], 2000)
        self.assertEqual(job_b["chain"], ["torchrun", "train.py"])
        self.assertEqual(job_b["main_script"]["base"], "train.py")
        self.assertEqual(job_b["n_children"], 1)
        self.assertFalse(job_b["mine"])
        self.assertEqual(job_b["etime"], "6-09:00:00")              # root's own etime, not a child's

    def test_trivial_helper_never_becomes_its_own_job(self):
        # A lone `sleep`/`tail`/bare-`bash` with no candidate parent must not appear as a job
        # at all -- it's pure noise, not "a job with n_children=0".
        procs = [_proc(500, 1, "sleep 30", gpus="all"),
                _proc(501, 1, "tail -f /var/log/x.log", gpus="all"),
                _proc(502, 1, "/bin/bash", gpus="all")]             # bare bash, no script arg
        jobs = dash.group_pegasus_jobs(procs)
        self.assertEqual(jobs, [])

    def test_trivial_helper_counts_toward_parent_jobs_n_children_not_shown_separately(self):
        procs = [_proc(600, 1, self.TORCHRUN, gpus=[0]),
                _proc(601, 600, self.RANK, gpus=[0]),
                _proc(602, 600, "sleep 30", gpus=[0])]               # sibling helper under root
        jobs = dash.group_pegasus_jobs(procs)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["n_children"], 2)                   # rank + sleep, one job
        self.assertNotIn(602, [j["root_pid"] for j in jobs])

    def test_broken_ppid_chain_starts_a_new_job_not_a_crash(self):
        # ppid points at a pid that isn't itself a candidate (e.g. narrowed out upstream) --
        # per spec this is a *known* new-job boundary, not a bug; must not raise or hang.
        procs = [_proc(700, 999999, self.RANK, gpus=[0])]            # 999999 not in the set
        jobs = dash.group_pegasus_jobs(procs)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["root_pid"], 700)

    def test_jobs_attached_to_gpu_cards_and_top_level_payload(self):
        text = "".join([
            "===GPU===\n",
            "0, GPU-aaaa, H100, 10, 100, 81559, 40\n",
            "1, GPU-bbbb, H100, 5, 50, 81559, 38\n",
            "===APPS===\n===CPU===\n===PROCS===\n",
            "1000\t1\tgallop\t1:00\t0\t/data/VLA/tingying/run\t" + self.RUN_SH + "\n",
            "1002\t1000\tgallop\t1:00\t0\t/data/VLA/tingying/run\t" + self.TORCHRUN + "\n",
            "1003\t1002\tgallop\t1:00\t0\t/data/VLA/tingying/run\t" + self.RANK + "\n",
        ])
        out = dash.parse_pegasus_hw(text)
        self.assertEqual(len(out["jobs"]), 1)
        gpu0 = next(g for g in out["gpus"] if g["index"] == 0)
        gpu1 = next(g for g in out["gpus"] if g["index"] == 1)
        self.assertEqual(len(gpu0["jobs"]), 1)
        self.assertEqual(gpu0["jobs"][0]["root_pid"], 1000)
        self.assertEqual(gpu1["jobs"], [])


class ProcsCapSnippetTests(unittest.TestCase):
    """Review finding (round 2): the truncated-count snippet used `grep -c '^[0-9]+$'` without
    `-E`, so in POSIX basic regex `+` is a literal and the pattern never matched a bare digit
    string -- `total`/`kept` (and therefore `trunc`) were silently always 0, even when
    `head -n 80` really did drop candidates. A hand-written Python-side marker test wouldn't
    have caught a bug that's purely in the shell arithmetic, so this runs the real
    `dash._PROCS_CAP_SNIPPET` string with `bash -c` against synthetic input -- no Pegasus
    connection needed, just local bash."""

    def _run(self, allpids_cmd: str) -> tuple[str, str]:
        # `grep -c` exits 1 when it counts zero matches (even though it still prints "0"),
        # which would otherwise make the whole script "fail" for the empty-candidate-set case
        # -- append `|| true` so the script's own exit code reflects a shell/syntax error,
        # not grep's "no matches" convention.
        script = (f"allpids=$({allpids_cmd}); " + dash._PROCS_CAP_SNIPPET +
                  "echo \"trunc=$trunc\"; printf '%s\\n' \"$pids\" | grep -cE '^[0-9]+$' || true")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().splitlines()
        return lines[0], lines[1]                   # "trunc=N", "<kept count>"

    def test_over_cap_reports_correct_truncated_count(self):
        trunc_line, kept = self._run("seq 1 100")    # 100 candidates, cap is 80
        self.assertEqual(trunc_line, "trunc=20")
        self.assertEqual(kept, "80")

    def test_under_cap_reports_zero_truncated(self):
        trunc_line, kept = self._run("seq 1 50")     # under the 80 cap
        self.assertEqual(trunc_line, "trunc=0")
        self.assertEqual(kept, "50")

    def test_exactly_at_cap_reports_zero_truncated(self):
        trunc_line, kept = self._run("seq 1 80")
        self.assertEqual(trunc_line, "trunc=0")
        self.assertEqual(kept, "80")

    def test_empty_candidate_set_reports_zero_not_negative(self):
        trunc_line, kept = self._run("true")          # produces no output at all
        self.assertEqual(trunc_line, "trunc=0")
        self.assertEqual(kept, "0")


class PegasusHwProcsThrottleTests(unittest.TestCase):
    """Review finding (round 1): the process probe forks ~5 processes per candidate and used
    to run on every 5s tick. It must now only run every ``_PROCS_EVERY_N_TICKS`` ticks, with
    `procs`/`procs_truncated` carried over (reused) on the ticks in between -- verified here
    with an injected tick counter and a fake `pg.sh` standing in for the network, not a real
    clock or a live Pegasus connection."""

    FULL_OUTPUT = ("===GPU===\n0, GPU-aaaa, H100, 10, 100, 81559, 40\n"
                   "===APPS===\n===CPU===\n32\n0.1 0.1 0.1 1/1 1\n1000 100\n"
                   "===PROCS===\n"
                   "80000\t1\tgallop\t0:05\t0\t/data/x\t.venv/bin/python scripts/train.py\n"
                   "===PROCS_TRUNCATED===\n3\n")
    LIGHT_OUTPUT = ("===GPU===\n0, GPU-aaaa, H100, 55, 200, 81559, 45\n"  # util/mem changed
                    "===APPS===\n===CPU===\n32\n0.2 0.2 0.2 1/1 1\n1000 100\n"
                    "===PROCS===\n===PROCS_TRUNCATED===\n0\n")

    def setUp(self):
        self.calls: list[str] = []
        self._orig_sh = dash.pg.sh
        dash.pg.sh = self._fake_sh
        self.addCleanup(setattr, dash.pg, "sh", self._orig_sh)

    def _fake_sh(self, session, cmd, timeout=20):
        self.calls.append(cmd)
        out = self.FULL_OUTPUT if cmd == dash._HW_QUERY_CMD else self.LIGHT_OUTPUT
        return out, 0

    def _cache(self, every_n=3):
        cache = dash._PegasusHwCache({}, start=False)
        cache._PROCS_EVERY_N_TICKS = every_n
        cache._session = object()                  # skip gpu_monitor.connect_with_retry
        return cache

    def test_probe_runs_on_tick_zero_then_every_nth_tick(self):
        cache = self._cache(every_n=3)
        for _ in range(6):
            cache._tick()
        full_calls = [c for c in self.calls if c == dash._HW_QUERY_CMD]
        light_calls = [c for c in self.calls if c == dash._HW_QUERY_CMD_LIGHT]
        self.assertEqual(len(full_calls), 2)        # ticks 0 and 3 of 0..5
        self.assertEqual(len(light_calls), 4)        # ticks 1,2,4,5

    def test_procs_carried_over_between_probes(self):
        cache = self._cache(every_n=3)
        cache._tick()                               # tick 0: full probe -> procs populated
        self.assertEqual([p["pid"] for p in cache.value["procs"]], [80000])
        self.assertEqual(cache.value["procs_truncated"], 3)
        cache._tick()                               # tick 1: light probe -> reused, not lost
        self.assertEqual([p["pid"] for p in cache.value["procs"]], [80000])
        self.assertEqual(cache.value["procs_truncated"], 3)
        self.assertEqual(cache.value["gpus"][0]["util"], 55)   # GPU stats still refreshed
        self.assertEqual(cache.value["gpus"][0]["procs"][0]["pid"], 80000)  # reattached

    def test_jobs_also_carried_over_between_probes(self):
        cache = self._cache(every_n=3)
        cache._tick()                               # tick 0: full probe -> jobs populated
        self.assertEqual([j["root_pid"] for j in cache.value["jobs"]], [80000])
        cache._tick()                               # tick 1: light probe -> jobs reused
        self.assertEqual([j["root_pid"] for j in cache.value["jobs"]], [80000])
        self.assertEqual(cache.value["gpus"][0]["jobs"][0]["root_pid"], 80000)  # reattached

    def test_default_cadence_is_60s_at_default_5s_interval(self):
        # Round-3 user-feedback fix (2026-09-26): slowed from ~30s (every 6th tick) to ~60s.
        self.assertEqual(dash._PegasusHwCache._PROCS_EVERY_N_TICKS, 12)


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
