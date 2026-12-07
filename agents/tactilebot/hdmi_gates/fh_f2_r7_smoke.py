"""Detached F2 r7 smoke queue (r7 skill defaults) using the formal batch's simulator runner."""

import json
import subprocess
import time

import numpy as np

from fh_f1_run import EXTRA, vision_result
from fh_motion_replay import check_clearance
from skill_s1b_run import ROOT, conditions, run_condition

OUT = ROOT / "fh_f2_r7_smoke"
EXTRA_ARGS = [*EXTRA, "--fh-program", "vision_entry", "--wrist-cam-pitch-deg", "9",
              "--fh-slide-approach-sign", "-1", "--fh-slide-record-motion", "--fh-diag-log"]


def wait_for_gpu():
    while True:
        free = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.free",
                                        "--format=csv,noheader,nounits"], text=True)
        if int(free.splitlines()[0]) >= 12000:
            return
        print("Waiting for at least 12000 MiB free on GPU 0", flush=True)
        time.sleep(10)


def collect(directory, condition, motion=None):
    wait_for_gpu()
    replay_flags = [] if motion is None else ["--fh-vision-replay-motion", str(motion)]
    attempt = run_condition(directory, "none", condition, extra_args=[*EXTRA_ARGS, *replay_flags],
                            progress_every=60)
    program = "vision_entry" if motion is None else "vision_entry_replay"
    row = vision_result(attempt, program)
    artifact = attempt / "vision_entry_s1"
    if motion is None:
        motion = artifact / "motion.json"
    else:
        if row["outcome"] != "clear":
            raise ValueError(row.get("reason", row["outcome"]))
        check_clearance(row["min_clearance_mm"], row["peak_external_contact_n"])
    commands = json.loads(motion.read_text())["commands"]
    expected_ticks = sum(command["steps"] for command in commands)
    with np.load(artifact / "diagnostic.npz", allow_pickle=False) as trace:
        ticks = trace["tick"]
        start = int(trace["motion_start_tick"])
        if (not len(ticks) or not np.all(np.diff(ticks) == 1)
                or start not in ticks or ticks[-1] - start != expected_ticks):
            raise ValueError("diagnostic ticks do not cover the recorded motion")
    print(json.dumps(dict(checked=str(directory), outcome=row["outcome"], ticks=expected_ticks)), flush=True)
    return motion


def main():
    table = {cond[0]: cond for cond in conditions()}
    baseline = "o0.5_d0_t0"
    motion = None
    failures = []
    # Baseline pair first, then the two formal early-cap conditions (single runs).
    for name, suffix in ((baseline, ""), (baseline, "control"), ("o1.5_d180_t0", ""), ("o0_t1_d0", "")):
        directory = OUT / name / suffix
        label = str(directory.relative_to(OUT))
        if suffix and motion is None:
            failures.append(f"{label}: source motion unavailable")
            continue
        try:
            recorded = collect(directory, table[name], motion if suffix else None)
            if name == baseline and not suffix:
                motion = recorded
        except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            failures.append(f"{label}: {error}")
    if failures:
        raise SystemExit("; ".join(failures))


if __name__ == "__main__":
    main()
