"""Run paired CPU-only F2 controller arms after the saved-pair gate passes."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from multiprocessing import get_context
from unittest.mock import patch

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_gates.fh_motion_replay import rotation_residuals
from hdmi_rot_calib import ROOT, write_csv
from hdmi_slide_plant_v2 import CalibratedEntryPlant
from hdmi_f2_trial_skill import TrialSkill
import offline_vision_entry_check as grid

ARMS = ("baseline", "pivot_off", "pivot_stall", "low_floor", "faster_in_hole")
OUT = ROOT / "fh_f2_calib"


def run_case(context, seed):
    frames, geometry, mount, clean, air, coefficients = context
    # Fit RGB-D once per seed, then make the same fitted frames available to
    # every controller arm. Only contact execution varies within that seed.
    frame = np.random.default_rng([1891, seed]).integers(len(frames))
    group = "clean" if seed < 120 else "stress"
    if group == "clean":
        def observation(*_):
            return clean[frame]
    else:
        observed = grid.fit_frames([frames[frame]] * 3, geometry, mount,
                                   grid.source.SCENARIOS[-2], 1000 + seed)

        def observation(attempt, index):
            if attempt and len(observed) == 3:
                observed.extend(grid.fit_frames([frames[frame]] * 6, geometry, mount,
                                                grid.source.SCENARIOS[-2], 1000 + seed)[3:])
            return observed[3 * attempt + index]

    class Plant(CalibratedEntryPlant):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            state["plant"] = self

    class Skill(TrialSkill):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            state["skill"] = self

    def with_air_mismatch(run, control, loaded):
        plant, skill = state["plant"], state["skill"]
        run_r = Rotation.from_rotvec(run, degrees=True)
        mismatch = plant.start_rotation.inv().apply(air)
        # The archived experiment includes its 30 s opening acquisition. The
        # CPU grid starts at observation, so apply the estimated offset by
        # first contact. It is a paired measurement term, outside the plant
        # mechanics, because its physical share is unidentified.
        ramp_ticks = np.argmax(loaded) if loaded.any() else len(loaded) - 1
        fraction = np.minimum(1., np.arange(len(loaded)) / max(1, ramp_ticks))
        shifted = run_r * Rotation.from_rotvec(fraction[:, None] * mismatch, degrees=True)
        shifted = shifted.as_rotvec(degrees=True)
        if skill.unload_end_tick is not None:
            tick = skill.unload_end_tick
            assert 0 < tick < len(loaded)
            state["unload_deg"] = rotation_residuals(shifted[:tick + 1], control[:tick + 1],
                                                     loaded[:tick + 1])[0]
        return rotation_residuals(shifted, control, loaded)

    Plant.coefficients = coefficients
    for arm in ARMS:
        state = {}
        Skill.arm = arm
        with patch.multiple(grid, EntryPlant=Plant, VisionEntrySkill=Skill,
                            rotation_residuals=with_air_mismatch):
            row = grid.case(seed, group, observation, random_inhand=bool((seed // 8) % 2))
        yield dict(arm=arm, unload_net_deg=state.get("unload_deg"), **row)


def worker(seed):
    return list(run_case(_context, seed))


def init_worker(context):
    global _context
    _context = context


def summarize(rows):
    table = {}
    for arm in ARMS:
        cohorts = table[arm] = {}
        for group in ("all", "clean", "stress"):
            selected = [r for r in rows if r["arm"] == arm and (group == "all" or r["group"] == group)]
            outcomes = Counter(r["outcome"] for r in selected)
            finals = [r["final_net_deg"] for r in selected if r["final_net_deg"] is not None]
            unloaded = [r["unload_net_deg"] for r in selected if r["unload_net_deg"] is not None]
            cohorts[group] = dict(
                n=len(selected), seated=sum(r["seated"] for r in selected), outcomes=outcomes,
                rim_peak_n=max(r["peak_rim_n"] for r in selected),
                entry_tared_peak_n=max(r["peak_entry_sensed_n"] for r in selected),
                in_hole_peak_n=max(r["peak_in_hole_sensed_n"] for r in selected),
                r13_valid=len(unloaded), r13_pass=sum(x < .2 for x in unloaded),
                r13_median_deg=float(np.median(unloaded)) if unloaded else None,
                clear_valid=len(finals), clear_pass=sum(x < .2 for x in finals),
                clear_median_deg=float(np.median(finals)) if finals else None,
                loaded_peak_deg=max(r["peak_net_deg"] for r in selected),
                pivot_max_deg=max(r["pivot_travel_deg"] for r in selected),
                median_s=float(np.median([r["time_s"] for r in selected])),
                seated_median_s=float(np.median([r["time_s"] for r in selected if r["seated"]]))
                if any(r["seated"] for r in selected) else None,
                replay_min_clearance_mm=min(r["air_clearance_mm"] for r in selected),
                replay_max_external_n=max(r["air_contact_n"] for r in selected))
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    # Use the frozen saved-pair fit recorded at the start of the grid.
    calibration = json.loads((OUT / "calibration.json").read_text())
    if not calibration["gate_pass"]:
        raise ValueError("saved-pair gate failed")
    air = np.array(calibration["air_deg"])
    coefficients = np.array(calibration["coefficients"])
    cv2.setNumThreads(1)
    frames, geometry, mount = grid.captured_frames()
    clean = grid.fit_frames(frames, geometry, mount, grid.source.SCENARIOS[0], 0)
    context = frames, geometry, mount, clean, air, coefficients
    # Fixed, equally sized subsets of the existing 240-seed clean/stress grid.
    # This modulo pattern retains both original tilt groups and directions.
    seeds = [seed for seed in range(240) if seed % 8 < 4]
    with ProcessPoolExecutor(args.workers, mp_context=get_context("fork"),
                             initializer=init_worker, initargs=(context,)) as pool:
        rows = []
        for index, group in enumerate(pool.map(worker, seeds), 1):
            rows.extend(group)
            if index % 20 == 0:
                print(f"{index}/{len(seeds)} seeds, {len(rows)} episodes", flush=True)
    write_csv(OUT / "grid.csv", rows)
    (OUT / "grid_summary.json").write_text(json.dumps(summarize(rows), indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
