"""Paired offline r7/r8 grid on archived RGB-D and calibrated extraction profiles."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import importlib.util
import json
from multiprocessing import get_context
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np

from hdmi_gates import vision_entry_skill as r7
from hdmi_slide_plant_v2 import CalibratedEntryPlant
from hdmi_withdraw_plant import DT, LABELS, ROOT, Extraction, load_trace, profile_from
import offline_vision_entry_check as grid

OUT = ROOT / "fh_f2_r8_offline"
R7_SETTINGS = dict(COMPLIANT_WITHDRAW=False, FAST_IN_HOLE_SPEED_MM_S=0.,
                   LOW_LOAD_ENTRY_SPEED_MM_S=.25, UNLOAD_RELIEF_SPEED_MM_S=.25,
                   UNLOAD_RELIEF_GAIN=2.)


def patched_skill():
    """Apply only to a temporary copy, then import it with package semantics."""
    if hasattr(r7, "COMPLIANT_WITHDRAW"):
        # r8 is applied to the live tree (2026-11-25); R7_SETTINGS restores the r7 behaviour.
        return r7
    with TemporaryDirectory(prefix="r8-skill-") as tmp:
        target = Path(tmp) / "hdmi_gates/vision_entry_skill.py"
        target.parent.mkdir()
        target.write_bytes(Path(r7.__file__).read_bytes())
        command = ["patch", "--batch", "--forward", "-p1", "-i", str(OUT / "r8.patch")]
        for extra in (["--dry-run"], []):
            subprocess.run(command + extra, cwd=tmp, check=True, capture_output=True, text=True)
        spec = importlib.util.spec_from_file_location("hdmi_gates._offline_r8", target)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


class R8EntryPlant(CalibratedEntryPlant):
    profile = None
    parameters = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.first_contact_tick = None
        self.first_phase = None
        self.extraction = None
        self.extraction_peaks = np.zeros(2)
        self.pull_final_force_n = None

    def _contact(self, points, axis, shoulder=None):
        force, moment, gap, rim = super()._contact(points, axis, shoulder)
        if self._phase in ("withdraw", "withdraw_hold") and self.extraction is not None:
            move = self.cmd - self.extraction_start
            turn = (self.rotation * self.extraction_rotation.inv()).as_rotvec(degrees=True)
            force, moment = self.extraction.step(move[2], move[:2], turn[:2])
            self.physical_min_gap_mm = self.extraction.plug + self.extraction_start[2] + points[:, 2].min()
            self.contact_wrench = force, moment
            rim = False
        if self.first_contact_tick is None and np.linalg.norm(force) > 0.:
            self.first_contact_tick = self.steps
            self.first_phase = self._phase
        return force, moment, gap, rim

    def step(self, delta, turn):
        if self._phase == "withdraw" and self.extraction is None and self.profile is not None:
            # Entry and unload ran on the existing plant before engaging the
            # trace-conditioned extraction law at the first pull command.
            self.extraction_start = self.cmd.copy()
            self.extraction_rotation = self.rotation
            self.extraction = Extraction(replace(self.profile, depth_mm=-self.extraction_start[2]),
                                         self.parameters)
        samples, flag = super().step(delta, turn)
        if self._phase in ("withdraw", "withdraw_hold"):
            for force, _ in samples:
                self.pull_final_force_n = float(np.linalg.norm(force))
                self.extraction_peaks = np.maximum(self.extraction_peaks, [-force[2], self.pull_final_force_n])
        return samples, flag


def init_worker(context):
    global _context, _r8
    _context = context
    _r8 = patched_skill()


def run_seed(seed):
    frames, geometry, mount, clean, parameters, profiles, coefficients = _context
    frame = int(np.random.default_rng([1891, seed]).integers(len(frames)))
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

    class Plant(R8EntryPlant):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            state["plant"] = self

    # Exercise both modes in both cohorts. This assignment is coverage, not a
    # prevalence estimate. Keep the same profile within each paired seed.
    profile_index = (seed // 2) % len(profiles)
    Plant.profile = profiles[profile_index]
    Plant.parameters = parameters
    Plant.coefficients = coefficients
    for version, module in (("r7", r7), ("r8", _r8)):
        state = {}

        class Skill(module.VisionEntrySkill):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                state["skill"] = self
                self.rim_tared_n = 0.
                self.in_hole_tared_n = 0.
                self.first_tick_by_phase = {}
                self.unload_end_tick = None

            def step(self, phase, delta=module.ZERO, turn=module.ZERO):
                self.first_tick_by_phase.setdefault(phase, self.b.steps + 1)
                capped = super().step(phase, delta, turn)
                if phase in ("vertical_entry", "insert", "unload"):
                    load = float(np.linalg.norm(self.raw_force))
                    if self.contact_cap_n == module.CAP_N:
                        self.rim_tared_n = max(self.rim_tared_n, load)
                    else:
                        self.in_hole_tared_n = max(self.in_hole_tared_n, load)
                return capped

            def report(self, name, outcome, start, **params):
                if name == "unload" and outcome == "unloaded":
                    self.unload_end_tick = self.b.steps
                    state["unload_axial_n"] = float(self.raw_force[2])
                return super().report(name, outcome, start, **params)

        def residuals(plant, control, mask):
            skill = state["skill"]
            if skill.unload_end_tick is not None:
                stop = skill.unload_end_tick + 1
                state["unload_residual_deg"] = grid_residuals(plant[:stop], control[:stop], mask[:stop])[0]
            return grid_residuals(plant, control, mask)

        with patch.multiple(grid, EntryPlant=Plant, VisionEntrySkill=Skill,
                            rotation_residuals=residuals):
            row = grid.case(seed, group, observation, random_inhand=bool((seed // 8) % 2))
        plant, skill = state["plant"], state["skill"]
        contact_s = None if skill.unload_end_tick is None else (skill.unload_end_tick - plant.first_contact_tick) * DT
        pull_call = next((call for call in skill.calls if call.name == "withdraw"), None)
        yield dict(version=version, seed=seed, group=group, extraction_profile=LABELS[profile_index],
                   seated=row["seated"], seat_depth_mm=row["min_tip_depth_mm"], contact_s=contact_s,
                   first_contact_phase=plant.first_phase, outcome=row["outcome"],
                   unload_end_axial_n=state.get("unload_axial_n"),
                   unload_residual_deg=state.get("unload_residual_deg"),
                   withdraw_residual_deg=row["final_net_deg"], peak_rotation_deg=row["peak_net_deg"],
                   withdraw=pull_call.termination if pull_call else None,
                   withdraw_s=pull_call.duration_s if pull_call else None,
                   r7_or_r8_total_s=row["time_s"], rim_tared_n=skill.rim_tared_n,
                   in_hole_tared_n=skill.in_hole_tared_n, rim_truth_n=row["peak_rim_n"],
                   withdraw_peak_tension_n=plant.extraction_peaks[0],
                   withdraw_peak_n=plant.extraction_peaks[1], final_force_n=plant.pull_final_force_n,
                   air_clearance_mm=row["air_clearance_mm"], air_contact_n=row["air_contact_n"],
                   episodes=row["branches"], unload_s=next((call.duration_s for call in skill.calls
                                                           if call.name == "unload"), None),
                   first_to_insert_s=((skill.first_tick_by_phase["insert"] - plant.first_contact_tick) * DT
                                      if "insert" in skill.first_tick_by_phase and plant.first_contact_tick else None))


grid_residuals = grid.rotation_residuals


def summarize(rows):
    summaries = {}
    for version in ("r7", "r8"):
        summaries[version] = {}
        for group in ("all", "clean", "stress"):
            subset = [row for row in rows if row["version"] == version and (group == "all" or row["group"] == group)]
            times = [r["contact_s"] for r in subset if r["contact_s"] is not None]
            unload_r = [r["unload_residual_deg"] for r in subset if r["unload_residual_deg"] is not None]
            withdraw_r = [r["withdraw_residual_deg"] for r in subset if r["withdraw_residual_deg"] is not None]
            summaries[version][group] = dict(
                n=len(subset), seated=sum(r["seated"] for r in subset),
                unloaded=len(times), contact_s=dict(zip(("min", "p10", "p50", "p90", "max"),
                                                        np.percentile(times, [0, 10, 50, 90, 100]).tolist())) if times else None,
                contact_within_11s=sum(t <= 11. for t in times),
                unload_r13_below_point2=sum(r < .2 for r in unload_r),
                after_clear_r13_below_point2=sum(r < .2 for r in withdraw_r),
                withdraw=Counter(r["withdraw"] or "not reached" for r in subset),
                outcome=Counter(r["outcome"] for r in subset),
                max_rim_tared_n=max(r["rim_tared_n"] for r in subset),
                max_in_hole_tared_n=max(r["in_hole_tared_n"] for r in subset),
                max_rim_truth_n=max(r["rim_truth_n"] for r in subset),
                max_withdraw_n=max(r["withdraw_peak_n"] for r in subset),
                max_peak_rotation_deg=max(r["peak_rotation_deg"] for r in subset),
                min_air_clearance_mm=min(r["air_clearance_mm"] for r in subset),
                max_air_contact_n=max(r["air_contact_n"] for r in subset))
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    data = json.loads((OUT / "results.json").read_text())
    if not data["passed"]:
        raise SystemExit("r7 reproduction gate failed")
    cv2.setNumThreads(1)
    frames, geometry, mount = grid.captured_frames()
    clean = grid.fit_frames(frames, geometry, mount, grid.source.SCENARIOS[0], 0)
    profiles = [profile_from(load_trace(label)) for label in LABELS]
    calibration = json.loads((ROOT / "fh_f2_calib/calibration.json").read_text())
    assert calibration["gate_pass"]
    context = frames, geometry, mount, clean, data["parameters"], profiles, np.array(calibration["coefficients"])
    seeds = [i for i in range(240) if i % 8 < 4]
    if args.pilot:
        seeds = [0, 1, 2, 8, 9, 10, 120, 121, 122, 128, 129, 130]
    with ProcessPoolExecutor(args.workers, mp_context=get_context("fork"),
                             initializer=init_worker, initargs=(context,)) as pool:
        rows = []
        for index, pair in enumerate(pool.map(worker, seeds), 1):
            rows.extend(pair)
            if index % 10 == 0:
                print(f"{index}/{len(seeds)} paired seeds", flush=True)
    summary = summarize(rows)
    if args.pilot:
        print(json.dumps(dict(summary=summary, rows=rows), indent=2, allow_nan=False))
    else:
        data.update(grid_summary=summary, grid_rows=rows, grid_seeds=seeds)
        temporary = (OUT / "results.json").with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        temporary.replace(OUT / "results.json")


def worker(seed):
    return list(run_seed(seed))


if __name__ == "__main__":
    main()
