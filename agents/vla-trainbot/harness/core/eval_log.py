"""Shared parsing and config rendering for closed-loop evaluation stages."""
from __future__ import annotations

import re

import yaml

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


def build_eval_config(config: dict, checkpoint: str, tag: str, plugin, *, episodes: int,
                      headless: bool, client_config: str | None = None,
                      display: dict | None = None) -> str:
    """Render a one-run eval_config.yaml with stage-specific runtime settings."""
    ev = config.get("eval", {}) or {}
    spec = {
        "defaults": {
            "task": ev.get("task", "Isaac-Pour-Water-OpenArm-DexHand-v0"),
            "target": episodes,
            "max_attempts": int(ev.get("max_attempts", 12)),
            "jobs": 1,
            "headless": headless,
            "save_video": bool(ev.get("save_video", False)),
            "filter": True,
            # Single-task scenes do not provide evalbot's can-sorting-specific
            # target_object_color observation, so they must set eval.multitask: false.
            "multitask": bool(ev.get("multitask", True)),
            # A one-camera "head" list uses evalbot's legacy video.camera wire key;
            # multi-camera checkpoints must set eval.pov_list to their camera names.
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
        },
        "runs": [{
            "tag": tag, "policy": plugin.name,
            "config": client_config or str(plugin.eval_client_config()),
            "save_id": tag, "checkpoint": str(checkpoint),
        }],
    }
    if display is not None:
        spec["env"]["display"] = display
    return yaml.safe_dump(spec, sort_keys=False)
