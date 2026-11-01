"""Collect scripted-expert demos for an OpenViTac property task with UniVTAC's collect_data.py.

Resumable: UniVTAC records finished seeds in data/<task>/<config>/suc_map.txt, so re-running continues.
Usage: python collect_ovt.py ovt_weight_classify --episodes 100 --max-seed 400
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import ovt
import paths
import sweep
import validate_h5

DISPLAY = {"DISPLAY": ":0", "XAUTHORITY": "/run/user/1000/gdm/Xauthority",
           "XDG_RUNTIME_DIR": "/run/user/1000", "XDG_SESSION_TYPE": "x11"}
GPU_MIN_FREE_MB = 11500
EXPECTED_CLASSES = {"weight_label": ("heavy", "light"), "hardness_label": ("soft", "hard"),
                    "roughness_label": ("smooth", "rough")}


def build_collect_cmd(conda_env: str, task: str, task_config: str, episodes: int, max_seed: int) -> list[str]:
    return ["conda", "run", "-n", conda_env, "--no-capture-output", "python", "scripts/collect_data.py",
            task, task_config, "--episode_num", str(episodes), "--max_seed", str(max_seed)]


def label_counts(obj, field: str) -> dict[str, int]:
    found: Counter = Counter()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == field and isinstance(v, str):
                    found[v] += 1
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(obj)
    return dict(found)


def demo_label_counts(data_dir: Path, field: str) -> dict[str, int]:
    """Count labels only for seeds whose hdf5 was actually kept (metadata also lists failed/errored seeds)."""
    meta = Path(data_dir) / "metadata.json"
    if not meta.is_file():
        return {}
    obj = json.loads(meta.read_text())
    if not isinstance(obj, dict):
        return {}
    kept = {k: v for k, v in obj.items() if (Path(data_dir) / "hdf5" / f"{k}.hdf5").is_file()}
    return label_counts(kept, field)


def minority_warning(counts: dict[str, int], floor: float = 0.35, expected=None) -> str | None:
    if expected:
        counts = {**{c: 0 for c in expected}, **counts}
    total = sum(counts.values())
    if not total:
        return "no class labels found in metadata; cannot check class balance"
    name, n = min(counts.items(), key=lambda kv: kv[1])
    if n / total < floor:
        return f"class '{name}' is only {n}/{total} of the demos (< {floor:.0%}); the policy can lean on the majority"
    return None


def require_ovt_task(task: str) -> str:
    """Return the base name; the unprefixed UniVTAC task would silently collect with its default label."""
    base = task.removeprefix("ovt_")
    if not task.startswith("ovt_") or base not in ovt.OVT_TASKS:
        raise SystemExit(f"unknown task {task}: expected one of "
                         f"{', '.join('ovt_' + b for b in ovt.OVT_TASKS)}")
    return base


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", help="wrapper task name, e.g. ovt_weight_classify")
    ap.add_argument("--episodes", type=int, default=100)
    ap.add_argument("--max-seed", type=int, default=400)
    ap.add_argument("--task-config", default="demo")
    ap.add_argument("--conda-env", default="UniVTAC-isaac45")
    args = ap.parse_args()
    base = require_ovt_task(args.task)
    uroot = paths.resolve("univtac45")
    sweep.wait_for_gpu(GPU_MIN_FREE_MB)
    env = dict(os.environ, **DISPLAY, OMNI_KIT_ACCEPT_EULA="YES", PYTHONUNBUFFERED="1")
    log = paths.resolve("tactilebot") / "var/results/ovt_collect" / f"{args.task}.log"
    rc = sweep.subprocess_runner(build_collect_cmd(args.conda_env, args.task, args.task_config,
                                                   args.episodes, args.max_seed),
                                 uroot, env, log, lambda _l: False)
    data = uroot / "data" / args.task / args.task_config
    h5 = data / "hdf5"
    n = len(list(h5.glob("*.hdf5"))) if h5.is_dir() else 0
    if n == 0:
        print(f"collect rc={rc}; 0 episodes; see {log}")
        raise SystemExit(1)
    bad = validate_h5.find_bad(h5)
    print(f"collect rc={rc}; {n} episodes; bad files: {bad}")
    field = ovt.OVT_TASKS[base]
    counts = demo_label_counts(data, field)
    print("label counts:", counts)
    warn = minority_warning(counts, expected=EXPECTED_CLASSES.get(field))
    if warn:
        print("WARNING:", warn)
    if rc != 0 or bad or n < args.episodes:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
