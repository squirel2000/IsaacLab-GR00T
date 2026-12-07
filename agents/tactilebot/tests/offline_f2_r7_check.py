"""CPU-only A/B of the F2 baseline against the r7 timing/unload changes.

Reuses the calibrated saved-pair plant (fh_f2_calib). Writes to fh_f2_r7_offline,
never to the calibration directory. ``--no-air`` drops the paired pre-contact
offset, which the F2 diagnostic set traced to the control's 16 mm lift baseline
(absolute run/control in-hand attitude differs by 0.02 deg at first contact).
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from unittest.mock import patch

import cv2
import numpy as np

import offline_f2_calibrated_check as base
import offline_vision_entry_check as grid
from hdmi_gates import vision_entry_skill as ve
from hdmi_rot_calib import ROOT, write_csv

R7 = dict(FLOOR_STALL_S=1.5, FLOOR_TARGET_MAX_N=2.5, SHALLOW_FAST_BELOW_N=1.,
          UNLOAD_RELIEF_STOP_N=.06, UNLOAD_RELIEF_START_N=.15)
OUT = ROOT / "fh_f2_r7_offline"
_case = grid.case


def case(*args, **kwargs):
    if base.TrialSkill.arm == "r7" or getattr(case, "arm", None) == "r7":
        with patch.multiple(ve, **R7):
            return _case(*args, **kwargs)
    return _case(*args, **kwargs)


def run_case(context, seed):
    # base.run_case sets Skill.arm on a TrialSkill subclass; mirror it here.
    for arm in ("baseline", "r7"):
        case.arm = arm
        base.ARMS = (arm,)
        for row in base.run_case(context, seed):
            row["arm"] = arm
            yield row


def worker(seed):
    return list(run_case(_context, seed))


def init_worker(context):
    global _context
    _context = context
    grid.case = case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--no-air", action="store_true")
    parser.add_argument("--seeds", type=int, default=120)
    args = parser.parse_args()
    calibration = json.loads((base.OUT / "calibration.json").read_text())
    if not calibration["gate_pass"]:
        raise ValueError("saved-pair gate failed")
    air = np.zeros(3) if args.no_air else np.array(calibration["air_deg"])
    coefficients = np.array(calibration["coefficients"])
    cv2.setNumThreads(1)
    frames, geometry, mount = grid.captured_frames()
    clean = grid.fit_frames(frames, geometry, mount, grid.source.SCENARIOS[0], 0)
    context = frames, geometry, mount, clean, air, coefficients
    seeds = [seed for seed in range(240) if seed % 8 < 4][:args.seeds]
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(args.workers, mp_context=get_context("fork"),
                             initializer=init_worker, initargs=(context,)) as pool:
        rows = []
        for group in pool.map(worker, seeds):
            rows.extend(group)
    tag = "noair" if args.no_air else "air"
    write_csv(OUT / f"grid_{tag}.csv", rows)
    base.ARMS = ("baseline", "r7")
    (OUT / f"summary_{tag}.json").write_text(
        json.dumps(base.summarize(rows), indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
