"""Detached F2 r8 smoke queue: r8b (unload relief back to r7) on five conditions using the formal batch's simulator runner."""

import json
import subprocess
import time

import numpy as np

from fh_f1_run import EXTRA, vision_result
from fh_motion_replay import check_clearance
from skill_s1b_run import ROOT, conditions, run_condition

OUT = ROOT / "fh_f2_r8b_smoke"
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


def collect(directory, condition, extra=()):
    wait_for_gpu()
    attempt = run_condition(directory, "none", condition, extra_args=[*EXTRA_ARGS, *extra],
                            progress_every=60)
    row = vision_result(attempt, "vision_entry")
    print(json.dumps(dict(checked=str(directory), outcome=row["outcome"])), flush=True)
    return attempt


def main():
    table = {cond[0]: cond for cond in conditions()}
    failures = []
    for name in ("o0.5_d0_t0", "o1.5_d180_t0", "o0_t1_d0", "o1_d135_t1_d315", "o0.5_d270_t0"):
        try:
            collect(OUT / name, table[name])
        except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            failures.append(f"{name}: {error}")
    if failures:
        raise SystemExit("; ".join(failures))


if __name__ == "__main__":
    main()
