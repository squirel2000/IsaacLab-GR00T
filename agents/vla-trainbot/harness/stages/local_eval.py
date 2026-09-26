# agents/vla-trainbot/harness/stages/local_eval.py
"""LOCAL_EVAL stage — full-episode-count closed-loop IsaacSim eval, run directly on
asus-4090 (no pegasus.py hop needed: the checkpoint is already local after DOWNLOADING,
and this machine already has the IsaacSim + policy-server conda envs evalbot needs).

Runs agents/evalbot/harness/run_eval.py as a local subprocess (not detached over Pegasus
— it runs in the foreground of this already-local machine, same as any other local
evalbot invocation), using the SAME per-model evalbot config the remote EVAL smoke-check
used, but with the full episode count needed for a statistically meaningful comparison
(agents/dm05-trainbot's own measurement rules: >=200 episodes per arm).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pipeline_logging import get_logger
from pipeline_paths import REPO_ROOT
from eval_log import build_eval_config as _build_eval_config, parse_eval_log

log = get_logger("local_eval")

# The orchestrator process is launched with ALL_PROXY/HTTP(S)_PROXY set so pegasus.py can
# reach the H100 over its SOCKS5 tunnel -- but LOCAL_EVAL runs entirely on asus-4090 against
# an already-downloaded, fully-cached checkpoint and needs no proxy at all. That env var
# leaks into this subprocess (and its child, the policy server running inside
# engines/vla/Isaac-GR00T/.venv, which has no `pysocks`) and crashes model loading with
# `InvalidSchema: Missing dependencies for SOCKS support`; local eval must not inherit proxies.
_PROXY_ENV_KEYS = (
    "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
)


def _no_proxy_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _PROXY_ENV_KEYS}

def build_local_eval_config(config: dict, checkpoint_local: str, run_name: str, plugin) -> str:
    """Render a one-run eval_config.yaml for the FULL local comparison run."""
    ev = config.get("eval", {}) or {}
    headless = bool(ev.get("local_headless", True))
    # A visible local eval may be launched without a controlling terminal, so its display
    # environment must be explicit rather than inherited from the orchestrator.
    display = {} if headless else {
        "DISPLAY": ev.get("local_display", ":0"),
        "XAUTHORITY": ev.get("local_xauthority", "/home/asus/.Xauthority"),
    }
    return _build_eval_config(
        config, checkpoint_local, run_name, plugin,
        episodes=int(ev.get("local_episodes", 200)), headless=headless,
        client_config=str(REPO_ROOT / plugin.eval_client_config()), display=display)


def run(config: dict, state, plugin) -> None:
    """LOCAL_EVAL stage entry point: run evalbot's run_eval.py locally, foreground."""
    checkpoint_local = state.get("checkpoint_local")
    if not checkpoint_local:
        raise SystemExit("no checkpoint_local in state; DOWNLOADING must run first")
    run_name = Path(checkpoint_local).name
    # Plugin hook (TrainingPlugin.local_eval_checkpoint); duck-typed plugins without it get
    # checkpoint_local unchanged, exactly as before the hook existed.
    to_eval = getattr(plugin, "local_eval_checkpoint", None)
    eval_checkpoint = str(to_eval(Path(checkpoint_local))) if to_eval else checkpoint_local

    cfg_text = build_local_eval_config(config, eval_checkpoint, run_name, plugin)
    cfg_path = Path(tempfile.mkstemp(suffix=".yaml", prefix="local_eval_")[1])
    cfg_path.write_text(cfg_text, encoding="utf-8")
    log.info("Running local eval for %s (config: %s)", run_name, cfg_path)

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "agents/evalbot/harness/run_eval.py"),
         "--config", str(cfg_path)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, env=_no_proxy_env())
    if proc.returncode != 0:
        raise RuntimeError(f"local eval failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

    combined_log = REPO_ROOT / "agents/evalbot/var/eval/logs" / f"{run_name}_combined_episodes.log"
    agg = parse_eval_log(combined_log.read_text(encoding="utf-8") if combined_log.exists() else "")
    # run_eval.py's own crash-resilience swallows a policy-server startup crash (retries the
    # client until max_attempts, then moves on) rather than raising -- so rc==0 with 0
    # episodes parsed is itself a failure signal, not a legitimate "no successes" result.
    if agg["n"] == 0:
        raise RuntimeError(
            f"local eval produced 0 episodes -- the policy server likely crashed on startup; "
            f"check agents/evalbot/var/eval/logs/{run_name}_server.log\n"
            f"run_eval.py stdout:\n{proc.stdout[-4000:]}"
        )
    state.record_outputs(local_eval_episodes=agg["n"], local_eval_success=agg["success"],
                         local_eval_success_rate=round(agg["rate"], 4))
    log.info("LOCAL_EVAL done: %d episodes, success_rate=%.1f%%", agg["n"], 100 * agg["rate"])
