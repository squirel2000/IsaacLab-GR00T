#!/usr/bin/env python3
"""End-to-end automation orchestrator for IsaacLab-GR00T fine-tuning.

Walks a persistent state machine
    IDLE -> GPU_WAIT -> TRAINING -> EVAL -> DOWNLOADING -> LOCAL_EVAL -> REPORTING -> DONE
calling one module per stage and persisting progress after each, so a restart resumes
from where it left off (training keeps running on Pegasus regardless of local drops).
LOCAL_EVAL runs right after DOWNLOADING lands the checkpoint locally: a full-episode-count
closed-loop IsaacSim eval directly on this machine, no Pegasus hop needed.

Pegasus stages require network reachability. DOWNLOADING lands checkpoints at their final
local path, with no separate deploy step.

Usage (PowerShell):
    python pipeline_runner.py --reset            # start fresh from IDLE
    python pipeline_runner.py --resume           # continue after a disconnect (default)
    python pipeline_runner.py --status           # show current state, do nothing
    python pipeline_runner.py --model gr00t_n17  # pick the training model
"""
from __future__ import annotations

import argparse
import atexit
import os
import shlex
import subprocess
import sys

import pegasus as pg
import pipeline_config as pc
import pipeline_progress as pp
import net_util
import pegasus_preflight as pf
import gpu_monitor
import training_monitor
import eval_runner
import downloader
import local_eval
import report_generator
import training_plugin as tplug
from pipeline_state import PipelineState, Stage
from pipeline_paths import LOGS_DIR
from pipeline_logging import get_logger

log = get_logger("pipeline")

# Stages that need the external network (to reach Pegasus). EVAL also runs on the H100.
_PEGASUS_STAGES = {Stage.GPU_WAIT, Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING}

HANDLERS = {
    Stage.GPU_WAIT: gpu_monitor.run,
    Stage.TRAINING: training_monitor.run,
    Stage.EVAL: eval_runner.run,
    Stage.DOWNLOADING: downloader.run,
    Stage.LOCAL_EVAL: local_eval.run,
    Stage.REPORTING: report_generator.generate,
}


def run_pipeline(config: dict, state: PipelineState, model_name: str) -> None:
    """Drive the state machine to DONE, resuming from state.current."""
    state.set_model(model_name)
    plugin = tplug.load_plugin(model_name)
    log.info("Pipeline start: model=%s, resuming at %s", model_name, state.current.value)

    while state.current is not Stage.DONE:
        stage = state.current
        if stage is Stage.IDLE:                      # no work; just advance
            state.complete(stage)
            continue

        if stage in _PEGASUS_STAGES:
            pf.ensure_pegasus_tunnel(config)     # fail fast with a clear message if oa-proxy is down

        log.info("=== Stage %s (attempt %d) ===", stage.value, state.attempts(stage) + 1)
        state.begin(stage)
        try:
            handler = HANDLERS[stage]
            if stage in (Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING, Stage.LOCAL_EVAL):
                handler(config, state, plugin)
            else:
                handler(config, state)
        except SystemExit:
            raise
        except BaseException as e:                   # noqa: BLE001 - record any failure
            state.fail(stage, f"{type(e).__name__}: {e}")
            log.error("Stage %s failed: %s", stage.value, e)
            raise SystemExit(f"pipeline halted at {stage.value}: {e}\n"
                             f"  fix the cause, then re-run with --resume.")
        state.complete(stage)
        log.info("Stage %s done -> next: %s", stage.value, state.current.value)

    _print_summary(state)


def _print_summary(state: PipelineState) -> None:
    d = state.data
    print("\n" + "=" * 60)
    print("  PIPELINE COMPLETE")
    print("=" * 60)
    print(f"  model       : {state.model}")
    print(f"  GPU used    : index {d.get('gpu_id')}")
    if d.get("eval_success_rate") is not None:
        print(f"  eval        : {d['eval_success_rate']*100:.1f}% over {d.get('eval_episodes')} eps")
    elif d.get("eval_skipped"):
        print("  eval        : skipped (eval.enabled=false)")
    print(f"  checkpoint  : {d.get('zip_local')}")
    print(f"  deployed to : {d.get('deploy_host')}:{d.get('deploy_remote')}")
    print(f"  report      : {d.get('report_path')}")
    print("=" * 60)


def show_status(state: PipelineState) -> None:
    """Print the current stage + per-stage record + key outputs (no side effects)."""
    print(f"current stage : {state.current.value}")
    print(f"model         : {state.model}")
    for name, rec in state.stages.items():
        line = f"  {name:<12} {rec.get('status','pending'):<12} attempts={rec.get('attempts',0)}"
        if rec.get("error"):
            line += f"  error={rec['error']}"
        print(line)
    d = state.data
    if d:
        print("outputs:")
        for k in ("gpu_id", "runid", "zip_local", "zip_size", "deploy_remote", "report_path"):
            if k in d:
                print(f"  {k} = {d[k]}")


# --------------------------------------------------------------------------- #
#  Reusable commands (shared by this module's main() and trainbot.py)
# --------------------------------------------------------------------------- #
def resolve_run_model(config: dict, state: PipelineState, cli_model: str | None = None,
                      reset: bool = False) -> str:
    """Pick the model for a run, never silently switching an in-flight run's model.

    A run is in flight when the saved state is past IDLE and not DONE and records a model.
    Then a resume without ``--model`` keeps ``state.model``, and a different ``--model`` is
    refused unless ``--reset``. Fresh (IDLE/DONE) runs and ``--reset`` keep the usual
    CLI > active_model order.
    """
    in_flight = state.current not in (Stage.IDLE, Stage.DONE) and bool(state.model)
    if reset or not in_flight:
        return pc.resolve_model(config, cli_model)[0]
    if cli_model is None:
        log.info("Resuming in-flight run at %s with its saved model %s",
                 state.current.value, state.model)
        return pc.resolve_model(config, state.model)[0]
    if cli_model != state.model:
        raise SystemExit(
            f"the saved run is in flight at {state.current.value} with model "
            f"'{state.model}', but --model '{cli_model}' was given. Resume it without "
            f"--model (or with --model {state.model}), or pass --reset to start a new "
            f"'{cli_model}' run from IDLE.")
    return pc.resolve_model(config, cli_model)[0]


def bootstrap(config_path=None, model=None, reset=False, check_model=True):
    """Load config (+ make the Pegasus password authoritative) and the saved state.

    ``check_model`` applies the in-flight guard of :func:`resolve_run_model`; the
    status/stop commands pass False because they don't drive the pipeline.
    """
    config = pc.load_config(config_path)
    pw = (config.get("pegasus") or {}).get("password")
    if pw:
        os.environ["PEGASUS_PASSWORD"] = pw
        pg.PEGASUS_PASSWORD = pw
    state = PipelineState.load()
    if check_model:
        model_name = resolve_run_model(config, state, model, reset=reset)
    else:
        model_name, _ = pc.resolve_model(config, model)
    return config, state, model_name


def cmd_stop(config, state) -> None:
    """Stop the detached run and mark the state (so --status is honest)."""
    print(training_monitor.stop_run(config, state))
    state.stop(state.current)
    print(f"  state: {state.current.value} marked 'stopped'. --resume to continue from the "
          f"last checkpoint, or --reset to start over.")


def _pid_alive(pid: int) -> bool:
    """Cross-platform: is process ``pid`` currently running?"""
    if sys.platform.startswith("win"):
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                 capture_output=True, text=True)
            return str(pid) in out.stdout
        except Exception:                            # noqa: BLE001 - can't tell -> assume alive
            return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _acquire_single_instance_lock() -> None:
    """Refuse to start a second concurrent orchestrator.

    Two runners can append to the same download file. A PID lockfile enforces exactly one;
    a stale lock from a dead or killed process is reclaimed automatically.
    """
    lock = LOGS_DIR / "pipeline.lock"
    if lock.exists():
        try:
            old = int(lock.read_text(encoding="utf-8").split()[0])
        except Exception:                            # noqa: BLE001
            old = None
        if old and old != os.getpid() and _pid_alive(old):
            raise SystemExit(
                f"another pipeline run is already active (PID {old}). Only one orchestrator may run "
                f"at a time — stop it (python agents/vla-trainbot/trainbot.py stop, or kill PID {old}) or "
                f"wait for it to finish. Lock: {lock}")
        lock.unlink()                                # stale lock -> reclaim
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding="utf-8")
    atexit.register(lambda: lock.exists() and lock.unlink())


def cmd_run(config, state, model_name, reset=False) -> None:
    """Reset (optional) then drive the pipeline; recheck connectivity on failure."""
    _acquire_single_instance_lock()                  # one orchestrator only (no download races)
    if reset:
        state.reset()
        pp.clear()
        log.info("State reset to IDLE.")
    try:
        run_pipeline(config, state, model_name)
    except SystemExit as e:
        log.error(str(e))
        try:
            net_util.ensure_reachable(config)
        except Exception:                        # noqa: BLE001
            pass
        raise


def add_run_args(ap: argparse.ArgumentParser) -> None:
    """Attach the run/resume/reset/status/stop + model/config args (shared with the CLI)."""
    from training_plugin import MODELS_DIR
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true", help="continue from saved state (default)")
    mode.add_argument("--reset", action="store_true", help="reset to IDLE and run from the start")
    mode.add_argument("--status", action="store_true", help="print current state and exit")
    mode.add_argument("--stop", action="store_true", help="terminate the detached run and exit")
    available = sorted(p.name for p in MODELS_DIR.iterdir() if (p / "plugin.py").is_file())
    ap.add_argument("--model", choices=available,
                    help="training model (default: config active_model)")
    ap.add_argument("--config", help="path to config.yaml (default: ./config.yaml)")


def run_cli(args) -> None:
    """Dispatch a parsed run-args namespace (used by main() and trainbot.py 'run')."""
    driving = not (getattr(args, "status", False) or getattr(args, "stop", False))
    config, state, model_name = bootstrap(getattr(args, "config", None),
                                          getattr(args, "model", None),
                                          reset=getattr(args, "reset", False),
                                          check_model=driving)
    if getattr(args, "status", False):
        return show_status(state)
    if getattr(args, "stop", False):
        return cmd_stop(config, state)
    cmd_run(config, state, model_name, reset=getattr(args, "reset", False))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_run_args(ap)
    try:
        run_cli(ap.parse_args())
    except SystemExit as e:
        if e.code not in (0, None):
            sys.exit(e.code if isinstance(e.code, int) else 1)


if __name__ == "__main__":
    main()
