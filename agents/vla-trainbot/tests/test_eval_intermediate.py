"""Unit tests for eval_intermediate.py -- pure helpers, argument parsing, and the GPU-guard
CSV parser (no network, no Pegasus, no real nvidia-smi/subprocess calls: everything that
touches a process or the network is stubbed).

Never runs the tool end to end and never touches Pegasus (its disk/RAM are shared with the
live training run).
"""
from __future__ import annotations

import fnmatch
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent / "harness" / "tools"
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(HERE.parent / "harness" / "core"))
sys.path.insert(0, str(HERE.parent.parent / "shared" / "tools" / "common"))

import eval_intermediate as ei  # noqa: E402

WS = "/data/VLA/tingying/IsaacLab-GR00T"
RUN_DIR = f"{WS}/artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_warm_150ksched_0927"
TEMPLATE_PATH = (HERE.parent.parent / "evalbot" / "harness" / "configs" /
                 "fluxvla_dit4dit_pourwater_eval_config.yaml")


class StepCkptGlobTests(unittest.TestCase):
    def test_six_digit_zero_padded(self):
        self.assertEqual(ei.step_ckpt_glob(70000), "step-070000-*.safetensors")
        self.assertEqual(ei.step_ckpt_glob(20), "step-000020-*.safetensors")
        self.assertEqual(ei.step_ckpt_glob(100000), "step-100000-*.safetensors")

    def test_matches_the_real_checkpoint_name_shape(self):
        glob = ei.step_ckpt_glob(20)
        self.assertTrue(fnmatch.fnmatch("step-000020-epoch-00-loss=1.6392.safetensors", glob))

    def test_never_matches_the_sibling_pt_optimizer_file(self):
        glob = ei.step_ckpt_glob(20)
        self.assertFalse(fnmatch.fnmatch("step-000020-epoch-00-loss=1.6392.pt", glob))
        self.assertFalse(glob.endswith(".pt"))

    def test_does_not_match_a_different_step(self):
        glob = ei.step_ckpt_glob(70000)
        self.assertFalse(fnmatch.fnmatch("step-080000-epoch-05-loss=0.9.safetensors", glob))


class BuildRemoteSlimCmdTests(unittest.TestCase):
    """Structural checks only (not one locked-in exact string): fix-round-1 item 1 changed
    the shape of this command (mkdir/rm now run in the OUTER shell, before the detached job
    is launched), and RemoteSlimCmdExecutionTests below actually executes it end to end with
    bash, which is a stronger guarantee than matching a hand-maintained string."""

    def test_stage_dir_and_log_are_prepared_before_the_detached_launch(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        stage = f"{RUN_DIR}/eval_step70000"
        mkdir_idx = cmd.index(f"mkdir -p {stage}/checkpoints")
        rm_idx = cmd.index(f"rm -f {stage}/slim.log")
        setsid_idx = cmd.index("setsid nohup bash -c ")
        # Both must run in the OUTER command, strictly before the detached job launches --
        # this is the exact ordering fix-round-1 item 1 requires (the redirect that opens
        # slim.log is otherwise attempted before the directory exists).
        self.assertLess(mkdir_idx, setsid_idx)
        self.assertLess(rm_idx, setsid_idx)
        self.assertTrue(cmd.startswith(
            f"cd {RUN_DIR} && mkdir -p {stage}/checkpoints && rm -f {stage}/slim.log && "
            f"{{ setsid nohup bash -c "))

    def test_only_the_launch_is_backgrounded_not_the_whole_and_list(self):
        # Fix-round-2 item N1: a bare trailing `&` on the WHOLE `cd && mkdir && rm && setsid
        # ...` chain backgrounds that entire list as one job, and the launcher (pg.sh's
        # Popen, reading the command's stdout to EOF) then blocks for the full slim instead
        # of returning once the slim is merely launched. Only `{ setsid ... & }` -- the
        # final piece alone -- may be backgrounded; cd/mkdir/rm run synchronously in the
        # (single, un-forked) launch itself.
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn("&& { setsid nohup bash -c ", cmd)
        self.assertTrue(cmd.rstrip().endswith("& }"))
        # No bare trailing `&` outside the group (that would background the whole list again).
        self.assertFalse(cmd.rstrip().endswith("&"))

    def test_rc_marker_always_wraps_the_chain(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn("EVAL_INTERMEDIATE_RC=$?", cmd)

    def test_no_prompt_flag(self):
        # Training already fills the prompt cache -- must never pass --prompt (see
        # fluxvla_dit4dit/plugin.py's pre_package_cmd, the reused pattern).
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertNotIn("--prompt", cmd)

    def test_cpu_only(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn("CUDA_VISIBLE_DEVICES=", cmd)
        # Must not accidentally leave a stray device index right after the assignment.
        self.assertIn("CUDA_VISIBLE_DEVICES= " + WS, cmd)

    def test_no_op_pt_filter_is_gone(self):
        # The glob already matches only *.safetensors -- filtering with grep -v '\.pt$' was
        # a no-op that fix-round-1 asked to drop.
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertNotIn("grep -v", cmd)

    def test_available_steps_message_lists_step_numbers_not_filenames(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn("available steps:", cmd)
        # Quoted twice over (shlex.quote wraps the whole body, then bash -c re-quotes) --
        # check the sed program's substance rather than its exact quoting.
        self.assertIn("step-0*([0-9]+)-.*", cmd)
        self.assertIn("sed -E", cmd)
        self.assertIn("sort -un", cmd)

    def test_refuses_multiple_matches(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn(ei.MULTI_MATCH_PREFIX, cmd)

    def test_detached_with_setsid_nohup_and_redirected_stdin(self):
        cmd = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        self.assertIn("setsid nohup bash -c ", cmd)
        self.assertTrue(cmd.rstrip().endswith("}"))
        self.assertIn("< /dev/null", cmd)

    def test_trailing_run_dir_slash_is_normalised(self):
        cmd_a = ei.build_remote_slim_cmd(RUN_DIR, 70000, WS)
        cmd_b = ei.build_remote_slim_cmd(RUN_DIR + "/", 70000, WS)
        self.assertEqual(cmd_a, cmd_b)


@unittest.skipUnless(shutil.which("bash") and shutil.which("setsid"),
                     "needs bash + setsid")
class RemoteSlimCmdExecutionTests(unittest.TestCase):
    """Actually runs the generated command with bash in a temp dir standing in for the
    Pegasus run dir -- this is what caught fix-round-1 item 1 live (the redirect for
    slim.log failing because the staging dir didn't exist yet, before the mkdir/rm-f
    ordering fix)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ws = self.tmp / "ws"
        self.run_dir = self.tmp / "run"
        (self.run_dir / "checkpoints").mkdir(parents=True)
        (self.run_dir / "dataset_statistics.json").write_text('{"stats": true}')

        fake_python = self.ws / "engines/vla/FluxVLA/.venv/bin/python"
        fake_python.parent.mkdir(parents=True)
        # Stands in for the FluxVLA venv python: argv is [tool, src, dst] -- just copy
        # src -> dst, proving the right file was found and passed through.
        fake_python.write_text("#!/bin/bash\ncp \"$2\" \"$3\"\n")
        fake_python.chmod(0o755)
        tool = self.ws / ei.SLIM_TOOL_REL
        tool.parent.mkdir(parents=True, exist_ok=True)
        tool.write_text("# unused by the fake python above\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_ckpt(self, step: int, content: bytes = b"WEIGHTS"):
        name = f"step-{step:06d}-epoch-00-loss=1.0000.safetensors"
        p = self.run_dir / "checkpoints" / name
        p.write_bytes(content)
        # Sibling .pt (optimizer state) -- must never be picked.
        (p.with_suffix(".pt")).write_bytes(b"OPTIM")
        return p

    def _run_and_wait(self, cmd: str, stage: Path, timeout: float = 10.0) -> str:
        log = stage / "slim.log"
        proc = subprocess.run(["bash", "-c", cmd], cwd=str(self.tmp),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, f"launcher itself failed: {proc.stderr}")
        deadline = time.time() + timeout
        while time.time() < deadline:
            if log.is_file() and ei.RC_MARKER_RE.search(log.read_text()):
                return log.read_text()
            time.sleep(0.1)
        self.fail(f"{log} never got an EVAL_INTERMEDIATE_RC marker within {timeout}s "
                 f"(exists={log.is_file()})")

    def test_success_writes_done_marker_and_slim_file(self):
        self._write_ckpt(20)
        cmd = ei.build_remote_slim_cmd(str(self.run_dir), 20, str(self.ws))
        stage = self.run_dir / "eval_step20"
        out = self._run_and_wait(cmd, stage)
        self.assertIn(ei.DONE_MARKER, out)
        self.assertIn("EVAL_INTERMEDIATE_RC=0", out)
        slim = stage / "checkpoints" / "slim-latest.safetensors"
        self.assertTrue(slim.is_file())
        self.assertEqual(slim.read_bytes(), b"WEIGHTS")
        self.assertEqual((stage / "dataset_statistics.json").read_text(), '{"stats": true}')

    def test_the_redirect_bug_is_fixed_even_though_stage_dir_did_not_exist_yet(self):
        # This is exactly fix-round-1 item 1's repro: the staging dir must not need to
        # exist beforehand -- build_remote_slim_cmd's own outer mkdir creates it.
        self._write_ckpt(20)
        stage = self.run_dir / "eval_step20"
        self.assertFalse(stage.exists())
        cmd = ei.build_remote_slim_cmd(str(self.run_dir), 20, str(self.ws))
        self._run_and_wait(cmd, stage)
        self.assertTrue((stage / "slim.log").is_file())

    def test_missing_step_reports_error_and_available_steps(self):
        self._write_ckpt(20)
        cmd = ei.build_remote_slim_cmd(str(self.run_dir), 999, str(self.ws))
        stage = self.run_dir / "eval_step999"
        out = self._run_and_wait(cmd, stage)
        self.assertIn(f"{ei.ERROR_PREFIX} 999; available steps:", out)
        self.assertIn("20", out)
        self.assertNotIn(ei.DONE_MARKER, out)
        self.assertNotIn("EVAL_INTERMEDIATE_RC=0", out)
        self.assertFalse((stage / "checkpoints" / "slim-latest.safetensors").exists())

    def test_multiple_matches_refuses_instead_of_picking_one(self):
        self._write_ckpt(20, content=b"FIRST")
        # A second file matching the same step glob (different loss suffix).
        (self.run_dir / "checkpoints" /
         "step-000020-epoch-01-loss=0.5000.safetensors").write_bytes(b"SECOND")
        cmd = ei.build_remote_slim_cmd(str(self.run_dir), 20, str(self.ws))
        stage = self.run_dir / "eval_step20"
        out = self._run_and_wait(cmd, stage)
        self.assertIn(ei.MULTI_MATCH_PREFIX, out)
        self.assertNotIn(ei.DONE_MARKER, out)
        self.assertFalse((stage / "checkpoints" / "slim-latest.safetensors").exists())

    def test_slim_tool_crash_still_produces_a_non_zero_rc_marker(self):
        # Simulates an OOM/crash in the real slim tool: the fake python exits non-zero and
        # prints nothing else -- the RC marker must still show up (fix-round-1 item 2).
        self._write_ckpt(20)
        fake_python = self.ws / "engines/vla/FluxVLA/.venv/bin/python"
        fake_python.write_text("#!/bin/bash\nexit 137\n")   # OOM-kill-shaped exit code
        fake_python.chmod(0o755)
        cmd = ei.build_remote_slim_cmd(str(self.run_dir), 20, str(self.ws))
        stage = self.run_dir / "eval_step20"
        out = self._run_and_wait(cmd, stage)
        self.assertNotIn(ei.DONE_MARKER, out)
        m = ei.RC_MARKER_RE.search(out)
        self.assertIsNotNone(m)
        self.assertNotEqual(int(m.group(1)), 0)
        self.assertFalse((stage / "checkpoints" / "slim-latest.safetensors").exists())


def _run_like_pegasus_run(command: str, timeout: float = 30.0):
    """Mirrors pegasus.py's own run() (pegasus.py:568-586): Popen(['bash', '-lc', command],
    stdout=PIPE, stderr=STDOUT, text=True, bufsize=1), then read stdout to EOF. This is a
    LOCAL Popen (not through a Jupyter kernel), because what's under test is bash's own
    `&`-list backgrounding behaviour -- the same behaviour that made pg.run's real Popen+pipe
    read loop block for the whole slim instead of just the launch (fix-round-2 item N1).
    subprocess.run(capture_output=True) waits for the child outright and would not exercise
    this at all -- it must be a manual Popen + incremental read, exactly like pegasus.py's."""
    p = subprocess.Popen(["bash", "-lc", command], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines = []
    for line in p.stdout:
        lines.append(line)
    p.stdout.close()
    rc = p.wait(timeout=timeout)
    return "".join(lines), rc


@unittest.skipUnless(shutil.which("bash") and shutil.which("setsid"),
                     "needs bash + setsid")
class LaunchDoesNotBlockOnTheDetachedSlimTests(unittest.TestCase):
    """Fix-round-2 item N1's own repro, reproduced and then proven fixed: a fake slim that
    sleeps 5s before copying must not make the LAUNCH command itself take anywhere near 5s to
    return -- only launching it should be synchronous, not waiting for it to finish."""

    def test_launch_returns_quickly_even_though_the_slim_sleeps(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            ws = tmp / "ws"
            run_dir = tmp / "run"
            (run_dir / "checkpoints").mkdir(parents=True)
            (run_dir / "dataset_statistics.json").write_text('{"stats": true}')
            fake_python = ws / "engines/vla/FluxVLA/.venv/bin/python"
            fake_python.parent.mkdir(parents=True)
            # Stands in for the real 1-2 minute slim run.
            fake_python.write_text("#!/bin/bash\nsleep 5\ncp \"$2\" \"$3\"\n")
            fake_python.chmod(0o755)
            tool = ws / ei.SLIM_TOOL_REL
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_text("# unused by the fake python above\n")
            (run_dir / "checkpoints" /
             "step-000020-epoch-00-loss=1.0000.safetensors").write_bytes(b"WEIGHTS")

            cmd = ei.build_remote_slim_cmd(str(run_dir), 20, str(ws))
            t0 = time.monotonic()
            out, rc = _run_like_pegasus_run(cmd, timeout=30)
            elapsed = time.monotonic() - t0

            self.assertEqual(rc, 0, out)
            self.assertLess(
                elapsed, 1.0,
                f"launch took {elapsed:.2f}s -- the whole AND-list is still being "
                f"backgrounded together instead of just the final launch piece")

            stage = run_dir / "eval_step20"
            deadline = time.time() + 10
            while time.time() < deadline:
                log = stage / "slim.log"
                if log.is_file() and ei.RC_MARKER_RE.search(log.read_text()):
                    break
                time.sleep(0.1)
            else:
                self.fail("slim never completed within 10s after the fast launch returned")
            self.assertIn("EVAL_INTERMEDIATE_RC=0", log.read_text())
            self.assertEqual((stage / "checkpoints" / "slim-latest.safetensors").read_bytes(),
                             b"WEIGHTS")


class BuildRemoteCleanupCmdTests(unittest.TestCase):
    def test_removes_exactly_the_stage_dir(self):
        cmd = ei.build_remote_cleanup_cmd(RUN_DIR, 70000)
        self.assertEqual(cmd, f"rm -rf {RUN_DIR}/eval_step70000")

    def test_trailing_slash_is_normalised(self):
        self.assertEqual(ei.build_remote_cleanup_cmd(RUN_DIR, 70000),
                         ei.build_remote_cleanup_cmd(RUN_DIR + "/", 70000))


class BuildEvalYamlTests(unittest.TestCase):
    def setUp(self):
        self.template_text = TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_sets_tag_save_id_and_checkpoint(self):
        import yaml
        out = ei.build_eval_yaml(self.template_text, "fluxvla_dit4dit_step70000_clean",
                                 "/local/slim-latest.safetensors")
        spec = yaml.safe_load(out)
        self.assertEqual(len(spec["runs"]), 1)
        run = spec["runs"][0]
        self.assertEqual(run["tag"], "fluxvla_dit4dit_step70000_clean")
        self.assertEqual(run["save_id"], "fluxvla_dit4dit_step70000_clean")
        self.assertEqual(run["checkpoint"], "/local/slim-latest.safetensors")
        self.assertEqual(run["policy"], "fluxvla")
        self.assertEqual(run["config"], "fluxvla_dit4dit_openarm_o6_pourwater_clean.json")

    def test_backend_config_is_made_absolute_against_the_template_dir(self):
        # run_eval.load_run resolves a relative `config:` against the *generated* YAML's dir
        # (agents/evalbot/var/eval/intermediate/), where the backend JSON does not live --
        # the live step-10000 run hit "CHECKPOINT INVALID ... No such file" exactly so.
        import yaml
        out = ei.build_eval_yaml(self.template_text, "tag", "/x.safetensors",
                                 config_dir=TEMPLATE_PATH.parent)
        cfg = Path(yaml.safe_load(out)["runs"][0]["config"])
        self.assertTrue(cfg.is_absolute())
        self.assertEqual(cfg, TEMPLATE_PATH.parent / "fluxvla_dit4dit_openarm_o6_pourwater_clean.json")
        self.assertTrue(cfg.is_file())

    def test_write_eval_yaml_output_resolves_through_run_eval_load_run(self):
        # End-to-end against run_eval's own resolver: the written YAML's run must load from
        # the directory it is written to (the bug above), with the checkpoint override intact.
        import tempfile, yaml
        sys.path.insert(0, str(HERE.parent.parent / "evalbot" / "harness"))
        import run_eval
        with tempfile.TemporaryDirectory() as d:
            ckpt = Path(d) / "run_step1" / "checkpoints" / "slim-latest.safetensors"
            ckpt.parent.mkdir(parents=True)
            ckpt.write_bytes(b"x")
            (ckpt.parent.parent / "dataset_statistics.json").write_text("{}")
            out = ei.build_eval_yaml(self.template_text, "tag", str(ckpt),
                                     config_dir=TEMPLATE_PATH.parent)
            run = run_eval.load_run(yaml.safe_load(out)["runs"][0], Path(d))
            self.assertEqual(Path(run["ckpt"]), ckpt)

    def test_preserves_defaults_and_env_blocks_verbatim(self):
        import yaml
        template_spec = yaml.safe_load(self.template_text)
        out = ei.build_eval_yaml(self.template_text, "tag", "/x.safetensors")
        spec = yaml.safe_load(out)
        self.assertEqual(spec["defaults"], template_spec["defaults"])
        self.assertEqual(spec["env"], template_spec["env"])

    def test_windowed_and_clean_tier_settings_survive(self):
        import yaml
        out = ei.build_eval_yaml(self.template_text, "tag", "/x.safetensors")
        spec = yaml.safe_load(out)
        self.assertEqual(spec["defaults"]["headless"], False)
        self.assertIn("display", spec["env"])


class ParseComputeAppsCsvTests(unittest.TestCase):
    def test_empty_output_means_no_processes(self):
        self.assertEqual(ei.parse_compute_apps_csv(""), [])
        self.assertEqual(ei.parse_compute_apps_csv("\n\n"), [])

    def test_parses_pid_and_memory(self):
        rows = ei.parse_compute_apps_csv("1234, 5678 MiB\n")
        self.assertEqual(rows, [{"pid": 1234, "used_memory": "5678 MiB"}])

    def test_parses_multiple_rows(self):
        rows = ei.parse_compute_apps_csv("111, 222 MiB\n333, 444 MiB\n")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["pid"], 111)
        self.assertEqual(rows[1]["pid"], 333)

    def test_tolerates_unresolvable_na_pid(self):
        # nvidia-smi prints the literal "[N/A]" when it can't resolve a pid (permissions,
        # MIG, ...) -- that row is still a real GPU process and must be counted, not dropped
        # or raised on.
        rows = ei.parse_compute_apps_csv("[N/A], 12345 MiB\n")
        self.assertEqual(rows, [{"pid": "[N/A]", "used_memory": "12345 MiB"}])


class PollRemoteSlimDoneTests(unittest.TestCase):
    def _stub_pg_sh(self, *responses):
        it = iter(responses)
        return mock.patch.object(ei.pg, "sh", side_effect=lambda *a, **k: next(it))

    def test_done_rc_zero_returns_the_log(self):
        log = f"{ei.DONE_MARKER}\nEVAL_INTERMEDIATE_RC=0\n"
        with self._stub_pg_sh((log, 0)):
            out = ei.poll_remote_slim_done(mock.Mock(), "stage", timeout_s=5, poll_interval_s=0)
        self.assertEqual(out, log)

    def test_error_rc_nonzero_raises_with_log_tail(self):
        log = f"{ei.ERROR_PREFIX} 70000; available steps:\n20\nEVAL_INTERMEDIATE_RC=1\n"
        with self._stub_pg_sh((log, 0)):
            with self.assertRaises(SystemExit) as ctx:
                ei.poll_remote_slim_done(mock.Mock(), "stage", timeout_s=5, poll_interval_s=0)
        self.assertIn(ei.ERROR_PREFIX, str(ctx.exception))

    def test_crash_rc_nonzero_without_error_text_still_raises(self):
        # A slim crash (OOM etc.) with no explicit ERROR_PREFIX line -- rc alone must be
        # enough to fail loudly instead of waiting out the timeout.
        log = "some torch traceback\nEVAL_INTERMEDIATE_RC=137\n"
        with self._stub_pg_sh((log, 0)):
            with self.assertRaises(SystemExit) as ctx:
                ei.poll_remote_slim_done(mock.Mock(), "stage", timeout_s=5, poll_interval_s=0)
        self.assertIn("137", str(ctx.exception))

    def test_no_marker_yet_then_done_on_a_later_poll(self):
        with self._stub_pg_sh(("", 0), (f"{ei.DONE_MARKER}\nEVAL_INTERMEDIATE_RC=0\n", 0)):
            out = ei.poll_remote_slim_done(mock.Mock(), "stage", timeout_s=5, poll_interval_s=0)
        self.assertIn(ei.DONE_MARKER, out)

    def test_timeout_without_any_marker_raises(self):
        with mock.patch.object(ei.pg, "sh", return_value=("", 0)):
            with self.assertRaises(SystemExit) as ctx:
                ei.poll_remote_slim_done(mock.Mock(), "stage", timeout_s=0, poll_interval_s=0)
        self.assertIn("timed out", str(ctx.exception))


class RefuseIfGpuBusyTests(unittest.TestCase):
    def _fake_run(self, stdout, returncode=0):
        return mock.Mock(stdout=stdout, stderr="", returncode=returncode)

    def test_passes_when_gpu_is_idle(self):
        with mock.patch.object(ei.subprocess, "run", return_value=self._fake_run("")):
            ei.refuse_if_gpu_busy()   # must not raise

    def test_raises_when_a_process_is_using_the_gpu(self):
        with mock.patch.object(ei.subprocess, "run",
                               return_value=self._fake_run("1234, 20000 MiB\n")):
            with self.assertRaises(SystemExit):
                ei.refuse_if_gpu_busy()

    def test_ignores_small_desktop_processes(self):
        # A connected NX remote-desktop session (nxnode.bin, ~423 MiB) sits on the GPU for
        # days; it must not block evals. Isaac Sim / policy servers use several GiB.
        with mock.patch.object(ei.subprocess, "run",
                               return_value=self._fake_run("10588, 423 MiB\n")):
            ei.refuse_if_gpu_busy()   # must not raise

    def test_small_process_plus_a_real_one_still_raises(self):
        with mock.patch.object(ei.subprocess, "run",
                               return_value=self._fake_run("10588, 423 MiB\n1234, 5402 MiB\n")):
            with self.assertRaises(SystemExit) as ctx:
                ei.refuse_if_gpu_busy()
        self.assertIn("1234", str(ctx.exception))
        self.assertNotIn("10588", str(ctx.exception))

    def test_unparseable_memory_counts_as_busy(self):
        with mock.patch.object(ei.subprocess, "run",
                               return_value=self._fake_run("1234, [N/A]\n")):
            with self.assertRaises(SystemExit):
                ei.refuse_if_gpu_busy()

    def test_raises_when_nvidia_smi_itself_fails(self):
        with mock.patch.object(ei.subprocess, "run",
                               return_value=self._fake_run("", returncode=1)):
            with self.assertRaises(SystemExit):
                ei.refuse_if_gpu_busy()

    def test_raises_when_nvidia_smi_is_missing(self):
        with mock.patch.object(ei.subprocess, "run", side_effect=FileNotFoundError()):
            with self.assertRaises(SystemExit):
                ei.refuse_if_gpu_busy()


class NoProxyEnvTests(unittest.TestCase):
    def test_strips_all_known_proxy_keys(self):
        fake_env = {"ALL_PROXY": "socks5h://127.0.0.1:1080", "HTTP_PROXY": "x",
                   "https_proxy": "y", "PATH": "/usr/bin", "HOME": "/home/asus"}
        with mock.patch.object(ei.os, "environ", fake_env):
            out = ei._no_proxy_env()
        for key in ei._PROXY_ENV_KEYS:
            self.assertNotIn(key, out)
        self.assertEqual(out["PATH"], "/usr/bin")
        self.assertEqual(out["HOME"], "/home/asus")

    def test_run_eval_passes_a_proxy_free_env(self):
        with mock.patch.object(ei.subprocess, "run") as run_mock:
            run_mock.return_value = mock.Mock(returncode=0)
            with mock.patch.object(ei, "_no_proxy_env", return_value={"CLEAN": "1"}) as npe:
                ei.run_eval(Path("/tmp/x.yaml"), 100)
            npe.assert_called_once()
            self.assertEqual(run_mock.call_args.kwargs.get("env"), {"CLEAN": "1"})

    def test_print_wilson_line_passes_a_proxy_free_env(self):
        with mock.patch.object(ei.subprocess, "run") as run_mock:
            run_mock.return_value = mock.Mock(returncode=0)
            with mock.patch.object(ei, "_no_proxy_env", return_value={"CLEAN": "1"}) as npe:
                ei.print_wilson_line("tag", 100, "agents/evalbot/var/eval/logs")
            npe.assert_called_once()
            self.assertEqual(run_mock.call_args.kwargs.get("env"), {"CLEAN": "1"})


class CheckEvalProducedEpisodesTests(unittest.TestCase):
    def test_raises_when_the_combined_log_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ei, "REPO_ROOT", Path(d)):
                with self.assertRaises(SystemExit):
                    ei.check_eval_produced_episodes("tag", ".")

    def test_raises_when_zero_episodes_were_parsed(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "tag_combined_episodes.log").write_text("nothing episode-shaped here\n")
            with mock.patch.object(ei, "REPO_ROOT", Path(d)):
                with self.assertRaises(SystemExit):
                    ei.check_eval_produced_episodes("tag", ".")

    def test_passes_when_episodes_were_parsed(self):
        with tempfile.TemporaryDirectory() as d:
            log_line = ("Episode 0 finished after 10 steps (Success: True, "
                       "Terminated: tensor([False]), Truncated: tensor([False]))\n")
            (Path(d) / "tag_combined_episodes.log").write_text(log_line)
            with mock.patch.object(ei, "REPO_ROOT", Path(d)):
                agg = ei.check_eval_produced_episodes("tag", ".")
            self.assertEqual(agg["n"], 1)
            self.assertEqual(agg["success"], 1)


class ReadLogdirTests(unittest.TestCase):
    def test_reads_defaults_logdir_from_the_written_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            yaml_path = Path(d) / "x.yaml"
            yaml_path.write_text("defaults:\n  logdir: some/custom/logdir\n")
            self.assertEqual(ei.read_logdir(yaml_path), "some/custom/logdir")

    def test_falls_back_when_missing(self):
        with tempfile.TemporaryDirectory() as d:
            yaml_path = Path(d) / "x.yaml"
            yaml_path.write_text("defaults: {}\n")
            self.assertEqual(ei.read_logdir(yaml_path), ei.DEFAULT_LOGDIR_REL)

    def test_matches_the_real_template_generated_yaml(self):
        template = TEMPLATE_PATH.read_text(encoding="utf-8")
        out = ei.build_eval_yaml(template, "tag", "/x.safetensors")
        with tempfile.TemporaryDirectory() as d:
            yaml_path = Path(d) / "x.yaml"
            yaml_path.write_text(out)
            self.assertEqual(ei.read_logdir(yaml_path), "agents/evalbot/var/eval/logs")


class MainGpuGuardOrchestrationTests(unittest.TestCase):
    """main() end to end, but with every Pegasus/GPU/subprocess touch point mocked out --
    this only exercises the CONTROL FLOW (guard timing, call ORDER, and failure
    propagation), never a real GPU, network, or subprocess call.

    Every mock is attached to a single parent Mock (fix-round-2 item N3) so the full
    interleaved call order across all of them can be asserted from one place, instead of
    just call counts on each mock individually."""

    NAMES_OF_INTEREST = ("refuse_if_gpu_busy", "pg_sh", "poll_remote_slim_done",
                        "download_slim_checkpoint", "cleanup_remote_stage", "run_eval",
                        "check_eval_produced_episodes", "print_wilson_line")

    def _install(self, eval_rc: int = 0, episodes_ok: bool = True, wilson_rc: int = 0,
                launch_rc: int = 0, launch_out: str = "launch ok"):
        parent = mock.Mock()

        def attach(name, mock_obj):
            parent.attach_mock(mock_obj, name)
            return mock_obj

        refuse = attach("refuse_if_gpu_busy", mock.Mock())
        load_config = attach("load_config", mock.Mock(return_value={}))
        resolve_model = attach("resolve_model", mock.Mock(return_value=("fluxvla_dit4dit", {
            "output_dir": RUN_DIR, "train_cwd": f"{WS}/engines/vla/FluxVLA"})))
        connect = attach("connect", mock.Mock(return_value=mock.Mock()))
        pg_sh = attach("pg_sh", mock.Mock(return_value=(launch_out, launch_rc)))
        poll = attach("poll_remote_slim_done", mock.Mock(return_value="ok"))
        download = attach("download_slim_checkpoint", mock.Mock(return_value=Path("/x/ckpt")))
        cleanup = attach("cleanup_remote_stage", mock.Mock())
        write_yaml = attach("write_eval_yaml", mock.Mock(return_value=Path("/x/eval.yaml")))
        read_logdir = attach("read_logdir",
                            mock.Mock(return_value="agents/evalbot/var/eval/logs"))
        run_eval = attach("run_eval", mock.Mock(return_value=eval_rc))
        check_eps = attach("check_eval_produced_episodes", mock.Mock(
            side_effect=(None if episodes_ok else SystemExit("0 episodes"))))
        wilson = attach("print_wilson_line", mock.Mock(return_value=wilson_rc))

        patches = [
            mock.patch.object(ei, "refuse_if_gpu_busy", refuse),
            mock.patch.object(ei.pc, "load_config", load_config),
            mock.patch.object(ei.pc, "resolve_model", resolve_model),
            mock.patch.object(ei.pg, "connect", connect),
            mock.patch.object(ei.pg, "sh", pg_sh),
            mock.patch.object(ei, "poll_remote_slim_done", poll),
            mock.patch.object(ei, "download_slim_checkpoint", download),
            mock.patch.object(ei, "cleanup_remote_stage", cleanup),
            mock.patch.object(ei, "write_eval_yaml", write_yaml),
            mock.patch.object(ei, "read_logdir", read_logdir),
            mock.patch.object(ei, "run_eval", run_eval),
            mock.patch.object(ei, "check_eval_produced_episodes", check_eps),
            mock.patch.object(ei, "print_wilson_line", wilson),
        ]
        return parent, patches

    def _order(self, parent) -> list[str]:
        return [c[0] for c in parent.mock_calls if c[0] in self.NAMES_OF_INTEREST]

    def test_no_eval_skips_the_gpu_guard_entirely(self):
        parent, patches = self._install()
        with _apply_all(patches):
            ei.main(["--step", "70000", "--no-eval"])
        parent.refuse_if_gpu_busy.assert_not_called()

    def test_normal_run_checks_the_gpu_guard_twice(self):
        parent, patches = self._install()
        with _apply_all(patches):
            ei.main(["--step", "70000"])
        self.assertEqual(parent.refuse_if_gpu_busy.call_count, 2)

    def test_run_eval_failure_is_fatal(self):
        parent, patches = self._install(eval_rc=3)
        with _apply_all(patches):
            with self.assertRaises(SystemExit):
                ei.main(["--step", "70000"])

    def test_wilson_failure_is_fatal(self):
        parent, patches = self._install(wilson_rc=2)
        with _apply_all(patches):
            with self.assertRaises(SystemExit):
                ei.main(["--step", "70000"])

    def test_cleanup_runs_after_download(self):
        parent, patches = self._install()
        with _apply_all(patches):
            ei.main(["--step", "70000", "--no-eval"])
        parent.download_slim_checkpoint.assert_called_once()
        parent.cleanup_remote_stage.assert_called_once()

    # ---- fix-round-2 N2: a failed launch prelude must be fatal, with the remote output ----
    def test_failed_launch_prelude_is_fatal_with_remote_output(self):
        parent, patches = self._install(launch_rc=1, launch_out="mkdir: permission denied")
        with _apply_all(patches):
            with self.assertRaises(SystemExit) as ctx:
                ei.main(["--step", "70000"])
        self.assertIn("mkdir: permission denied", str(ctx.exception))
        parent.poll_remote_slim_done.assert_not_called()
        parent.download_slim_checkpoint.assert_not_called()

    # ---- fix-round-2 N3: call ORDER, and the two extra failure-path cases -----------------
    def test_call_order_full_run(self):
        parent, patches = self._install()
        with _apply_all(patches):
            ei.main(["--step", "70000"])
        self.assertEqual(self._order(parent), [
            "refuse_if_gpu_busy",           # initial guard (slim runs remotely, but this
                                             # invocation isn't --no-eval)
            "pg_sh",                        # slim launch
            "poll_remote_slim_done",        # poll
            "download_slim_checkpoint",     # download(s)
            "cleanup_remote_stage",         # cleanup
            "refuse_if_gpu_busy",           # guard, re-checked right before run_eval
            "run_eval",
            "check_eval_produced_episodes", # episode check
            "print_wilson_line",            # wilson
        ])

    def test_call_order_no_eval_has_no_guard_or_eval_steps(self):
        parent, patches = self._install()
        with _apply_all(patches):
            ei.main(["--step", "70000", "--no-eval"])
        self.assertEqual(self._order(parent), [
            "pg_sh", "poll_remote_slim_done", "download_slim_checkpoint",
            "cleanup_remote_stage",
        ])

    def test_zero_episodes_stops_before_wilson(self):
        parent, patches = self._install(episodes_ok=False)
        with _apply_all(patches):
            with self.assertRaises(SystemExit):
                ei.main(["--step", "70000"])
        parent.print_wilson_line.assert_not_called()

    def test_run_eval_failure_skips_episode_check_and_wilson(self):
        parent, patches = self._install(eval_rc=3)
        with _apply_all(patches):
            with self.assertRaises(SystemExit):
                ei.main(["--step", "70000"])
        parent.check_eval_produced_episodes.assert_not_called()
        parent.print_wilson_line.assert_not_called()


class _ApplyAll:
    """Enter every mock.patch in `patches`."""

    def __init__(self, patches):
        self._patches = patches

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()
        return False


def _apply_all(patches):
    return _ApplyAll(patches)


class ArgumentParsingTests(unittest.TestCase):
    def test_defaults(self):
        args = ei.build_arg_parser().parse_args(["--step", "70000"])
        self.assertEqual(args.model, "fluxvla_dit4dit")
        self.assertEqual(args.step, 70000)
        self.assertEqual(args.episodes, 100)
        self.assertFalse(args.no_eval)

    def test_step_is_required(self):
        with self.assertRaises(SystemExit):
            ei.build_arg_parser().parse_args([])

    def test_step_is_int(self):
        args = ei.build_arg_parser().parse_args(["--step", "80000"])
        self.assertIsInstance(args.step, int)
        self.assertEqual(args.step, 80000)

    def test_episodes_and_no_eval_overrides(self):
        args = ei.build_arg_parser().parse_args(
            ["--step", "90000", "--episodes", "50", "--no-eval"])
        self.assertEqual(args.episodes, 50)
        self.assertTrue(args.no_eval)

    def test_model_override(self):
        args = ei.build_arg_parser().parse_args(["--model", "fluxvla_gr00t_n17", "--step", "1"])
        self.assertEqual(args.model, "fluxvla_gr00t_n17")



V2_TEMPLATE_PATH = (HERE.parent.parent / "evalbot" / "harness" / "configs" /
                    "fluxvla_dit4dit_v2_pourwater_eval_config.yaml")


def _load_plugin_module(model: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        f"{model}_plugin_for_eval_intermediate", HERE.parent / "models" / model / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ModelEvalProfileTests(unittest.TestCase):
    """v2: the eval template (hence the backend JSON) and the tag follow --model."""

    def test_v1_template_and_tag_unchanged(self):
        self.assertEqual(ei.eval_template_rel("fluxvla_dit4dit"), ei.EVAL_TEMPLATE_REL)
        self.assertEqual(ei.EVAL_TEMPLATE_REL,
                         "agents/evalbot/harness/configs/fluxvla_dit4dit_pourwater_eval_config.yaml")
        self.assertEqual(ei.eval_tag("fluxvla_dit4dit", 70000), "fluxvla_dit4dit_step70000_clean")

    def test_v2_template_and_tag(self):
        self.assertEqual(ei.eval_template_rel("fluxvla_dit4dit_v2"),
                         "agents/evalbot/harness/configs/fluxvla_dit4dit_v2_pourwater_eval_config.yaml")
        self.assertEqual(ei.eval_tag("fluxvla_dit4dit_v2", 8000), "fluxvla_dit4dit_v2_step8000_clean")

    def test_unknown_model_fails_loudly(self):
        with self.assertRaises(SystemExit) as ctx:
            ei.eval_template_rel("fluxvla_gr00t_n17")
        self.assertIn("fluxvla_dit4dit_v2", str(ctx.exception))
        with self.assertRaises(SystemExit):
            ei.eval_tag("gr00t_n17", 1)

    def test_each_template_uses_its_plugins_backend_json(self):
        import yaml
        for model in ("fluxvla_dit4dit", "fluxvla_dit4dit_v2"):
            template = ei.REPO_ROOT / ei.eval_template_rel(model)
            self.assertTrue(template.is_file(), template)
            run = yaml.safe_load(template.read_text(encoding="utf-8"))["runs"][0]
            backend = _load_plugin_module(model).Plugin().eval_client_config()
            self.assertEqual(run["config"], backend.name, model)
            self.assertTrue((ei.REPO_ROOT / backend).is_file(), backend)

    def test_v2_generated_yaml_points_at_the_v2_backend(self):
        import yaml
        text = V2_TEMPLATE_PATH.read_text(encoding="utf-8")
        out = yaml.safe_load(ei.build_eval_yaml(text, "fluxvla_dit4dit_v2_step8000_clean",
                                                "/x.safetensors",
                                                config_dir=V2_TEMPLATE_PATH.parent))
        run = out["runs"][0]
        self.assertEqual(Path(run["config"]),
                         V2_TEMPLATE_PATH.parent / "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json")
        self.assertEqual((run["tag"], run["save_id"]), ("fluxvla_dit4dit_v2_step8000_clean",) * 2)
        self.assertEqual(out["defaults"]["headless"], False)

    def test_write_eval_yaml_uses_the_given_template(self):
        import yaml
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(ei, "EVAL_YAML_DIR_REL", d):
            path = ei.write_eval_yaml("fluxvla_dit4dit_v2_step8000_clean", Path("/x.safetensors"),
                                      template_rel=ei.eval_template_rel("fluxvla_dit4dit_v2"))
            run = yaml.safe_load(path.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(Path(run["config"]).name, "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json")
        # default template is still v1's
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(ei, "EVAL_YAML_DIR_REL", d):
            path = ei.write_eval_yaml("t", Path("/x.safetensors"))
            run = yaml.safe_load(path.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(Path(run["config"]).name, "fluxvla_dit4dit_openarm_o6_pourwater_clean.json")

    def test_local_download_dir_pattern_unchanged(self):
        self.assertEqual(ei.local_run_dir("dit4dit_pourwater_v2_aug_sd_20k_0928", 8000),
                         ei.REPO_ROOT / "artifacts/checkpoints/fluxvla/dit4dit/"
                                        "dit4dit_pourwater_v2_aug_sd_20k_0928_step8000")


class MainModelSelectionTests(unittest.TestCase):
    V2_RUN = f"{WS}/artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_v2_aug_sd_20k_0928"

    def _run_main(self, model: str, argv: list[str]):
        write_yaml = mock.Mock(return_value=Path("/x/eval.yaml"))
        download = mock.Mock(return_value=Path("/x/ckpt"))
        resolve = mock.Mock(return_value=(model, {
            "output_dir": self.V2_RUN, "train_cwd": f"{WS}/engines/vla/FluxVLA"}))
        patches = [
            mock.patch.object(ei, "refuse_if_gpu_busy", mock.Mock()),
            mock.patch.object(ei.pc, "load_config", mock.Mock(return_value={})),
            mock.patch.object(ei.pc, "resolve_model", resolve),
            mock.patch.object(ei.pg, "connect", mock.Mock()),
            mock.patch.object(ei.pg, "sh", mock.Mock(return_value=("ok", 0))),
            mock.patch.object(ei, "poll_remote_slim_done", mock.Mock()),
            mock.patch.object(ei, "download_slim_checkpoint", download),
            mock.patch.object(ei, "cleanup_remote_stage", mock.Mock()),
            mock.patch.object(ei, "write_eval_yaml", write_yaml),
        ]
        with _apply_all(patches):
            ei.main(argv)
        return resolve, write_yaml, download

    def test_v2_model_selects_v2_template_and_tag(self):
        resolve, write_yaml, download = self._run_main(
            "fluxvla_dit4dit_v2", ["--model", "fluxvla_dit4dit_v2", "--step", "8000", "--no-eval"])
        self.assertEqual(resolve.call_args[0][1], "fluxvla_dit4dit_v2")
        args, kwargs = write_yaml.call_args
        self.assertEqual(args[0], "fluxvla_dit4dit_v2_step8000_clean")
        self.assertEqual(kwargs["template_rel"], ei.eval_template_rel("fluxvla_dit4dit_v2"))
        self.assertEqual(download.call_args[0][1:],
                         (self.V2_RUN, 8000, "dit4dit_pourwater_v2_aug_sd_20k_0928"))

    def test_default_model_keeps_the_v1_template_and_tag(self):
        _, write_yaml, _ = self._run_main("fluxvla_dit4dit", ["--step", "70000", "--no-eval"])
        args, kwargs = write_yaml.call_args
        self.assertEqual(args[0], "fluxvla_dit4dit_step70000_clean")
        self.assertEqual(kwargs["template_rel"], ei.EVAL_TEMPLATE_REL)

    def test_unknown_model_fails_before_touching_pegasus(self):
        connect = mock.Mock()
        with mock.patch.object(ei.pc, "load_config", mock.Mock(return_value={})), \
                mock.patch.object(ei.pc, "resolve_model", mock.Mock(return_value=(
                    "fluxvla_gr00t_n17", {"output_dir": "/r", "train_cwd": "/a/b/c/d"}))), \
                mock.patch.object(ei.pg, "connect", connect):
            with self.assertRaises(SystemExit):
                ei.main(["--model", "fluxvla_gr00t_n17", "--step", "1", "--no-eval"])
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
