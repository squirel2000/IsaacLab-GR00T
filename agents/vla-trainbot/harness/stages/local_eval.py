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
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from pipeline_logging import get_logger
from pipeline_paths import REPO_ROOT

log = get_logger("local_eval")

# The orchestrator process is launched with ALL_PROXY/HTTP(S)_PROXY set so pegasus.py can
# reach the H100 over its SOCKS5 tunnel -- but LOCAL_EVAL runs entirely on asus-4090 against
# an already-downloaded, fully-cached checkpoint and needs no proxy at all. That env var
# leaks into this subprocess (and its child, the policy server running inside
# engines/vla/Isaac-GR00T/.venv, which has no `pysocks`) and crashes model loading with
# `InvalidSchema: Missing dependencies for SOCKS support` even though the HF processor repo
# (e.g. nvidia/Cosmos-Reason2-2B) is already in ~/.cache/huggingface — found live 2026-09-20,
# LOCAL_EVAL finished in 10s with 0 episodes because the policy server crashed on startup.
_PROXY_ENV_KEYS = (
    "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
)


def _no_proxy_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _PROXY_ENV_KEYS}

_EP = re.compile(r"Success:\s*(True|False)")


def parse_eval_log(text: str) -> dict:
    """Count episodes + successes in a combined-episodes log -> {n, success, rate}."""
    n = succ = 0
    for line in text.splitlines():
        m = _EP.search(line)
        if m:
            n += 1
            succ += m.group(1) == "True"
    return {"n": n, "success": succ, "rate": (succ / n if n else 0.0)}


def build_local_eval_config(config: dict, checkpoint_local: str, run_name: str, plugin) -> str:
    """Render a one-run eval_config.yaml for the FULL local comparison run."""
    ev = config.get("eval", {}) or {}
    spec = {
        "defaults": {
            "task": ev.get("task", "Isaac-Pour-Water-OpenArm-DexHand-v0"),
            "target": int(ev.get("local_episodes", 200)),
            "max_attempts": int(ev.get("max_attempts", 12)),
            "jobs": 1,
            # A separate key from the remote EVAL stage's own headless setting: the H100
            # has no display, but this stage runs on asus-4090, which does -- so watching
            # the sim live is a real option here. Defaults True (unattended) unless asked.
            "headless": bool(ev.get("local_headless", True)),
            "save_video": bool(ev.get("save_video", False)),
            "filter": True,
            # Default True matches the pre-refactor can-sorting convention this was
            # copied from -- but when True, evalbot's gr00t_infer_agent.py unconditionally
            # reads a can-sorting-specific obs["scene_obs"]["target_object_color"] key that
            # pour-water's scene_obs doesn't have at all (crashes with KeyError, found
            # live 2026-09-19, after the sim was otherwise fully up and running). Set
            # eval.multitask: false for pour-water (and any other single-task scene).
            "multitask": bool(ev.get("multitask", True)),
            # Default matches the single-camera can-sorting convention this was copied
            # from -- but with exactly one camera named "head", evalbot's
            # gr00t_infer_agent.py takes a backward-compat branch and sends the old bare
            # "video.camera" wire key. The pour-water checkpoint is a 3-camera preset
            # (confirmed via its own processor_config.json: registers camera_head/
            # camera_wrist_L/camera_wrist_R, never bare "camera"), so it needs all three
            # cameras listed here or the server rejects the observation. Found live
            # 2026-09-19. Set eval.pov_list: [head, wrist_L, wrist_R] for pour-water.
            "pov_list": ev.get("pov_list", ["head"]),
            "openarm_hand_type": ev.get("openarm_hand_type", "linkerhand_o6"),
            "client_timeout_s": int(ev.get("client_timeout_s", 14400)),
            "server_ready_timeout_s": int(ev.get("server_ready_timeout_s", 900)),
            "server_ready_string": "Server is ready and listening",
            "logdir": "agents/evalbot/var/eval/logs",
        },
        "env": {
            "isaaclab_repo": ev.get("isaaclab_repo", "IsaacLab"),
            "isaaclab_conda_env": ev.get("isaaclab_conda_env", "env_isaaclab"),
            "conda_sh": ev.get("conda_sh", "") or "",
            # run_eval.py's main() only injects env_cfg["display"] into the client's env
            # when not headless -- but this stage's own subprocess.run() (this file's
            # run()) is itself typically launched detached (nohup, no controlling
            # terminal), so os.environ has no DISPLAY/XAUTHORITY to inherit even though
            # local_headless=false correctly omits --headless. Found live 2026-09-21: the
            # orchestrator's LOCAL_EVAL ran with local_headless=false but produced no
            # visible window at all (confirmed via /proc/<pid>/environ: empty DISPLAY).
            # Populated here (not left for the caller's env) so it works regardless of how
            # the orchestrator process itself was launched.
            "display": ({} if bool(ev.get("local_headless", True)) else {
                "DISPLAY": ev.get("local_display", ":0"),
                "XAUTHORITY": ev.get("local_xauthority", "/home/asus/.Xauthority"),
            }),
        },
        "runs": [{
            "tag": run_name, "policy": plugin.name,
            # Absolute: run_eval.py resolves a relative "config" path against the
            # eval_config.yaml's OWN directory (cfg_dir = args.config.resolve().parent),
            # not the repo root -- and this stage writes its yaml to a tempfile, so a
            # relative path here would resolve to a nonexistent /tmp/agents/... location.
            "config": str(REPO_ROOT / plugin.eval_client_config()),
            "save_id": run_name, "checkpoint": checkpoint_local,
        }],
    }
    return yaml.safe_dump(spec, sort_keys=False)


def run(config: dict, state, plugin) -> None:
    """LOCAL_EVAL stage entry point: run evalbot's run_eval.py locally, foreground."""
    checkpoint_local = state.get("checkpoint_local")
    if not checkpoint_local:
        raise SystemExit("no checkpoint_local in state; DOWNLOADING must run first")
    run_name = Path(checkpoint_local).name

    cfg_text = build_local_eval_config(config, checkpoint_local, run_name, plugin)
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
