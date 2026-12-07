"""F2e offline evaluation with matched-air controls for both tilt cohorts."""
import argparse
from collections import Counter
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from multiprocessing import get_context
from runpy import run_path
from unittest.mock import patch

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_gates import eval_vision_rel_pose as source
from hdmi_gates import vision_entry_skill as controller
from hdmi_gates.fh_motion_replay import LIFT_MM, check_clearance, rotation_residuals
from hdmi_gates.slide_skill import BODY_TIP_MM
from hdmi_gates.vision_entry_skill import FIT_LIMITS, Observation, OBSERVATION_MM, VisionEntrySkill
from hdmi_slide_plant import GEOMETRY, SlidePlant
from hdmi_withdraw_plant import f2_evidence
from offline_slide_check import smoke_closed_loop, smoke_replay


def replay_tilt_binds():
    # Start at capture height with the recorded physical-entry tilt, after V2.
    # Growth is the in-hand SO(3) increment projected onto the opening plane.
    profiles = {
        "o0.5_d180_t0": ((2.294, -.099), (-.009, .837)),
        "o0_t1_d0": ((1.200, -.121), (-.015, .561)),
        "o1_d90_t0": ((1.203, -.114), (-.037, -.715)),
        "nominal_1.3": ((1.30, -.10), (0., .837)),
    }
    archives = sorted((GEOMETRY / "fh_f2e_smoke_prev7").glob("*/source_extra_*/vision_entry_skill.py"))
    if not archives:
        archives = sorted((GEOMETRY / "fh_f2e_smoke").glob("*/source_extra_*/vision_entry_skill.py"))
    assert archives, "archived F2e controller source is required for baseline replay"
    original = run_path(str(archives[0]), run_name="hdmi_gates._archived_vision_entry")["VisionEntrySkill"]
    for label, (tilt, growth) in profiles.items():
        for version, skill_type in (("archived", original), ("pivot", VisionEntrySkill)):
            plant = SlidePlant(slide_contact=True, mouth_entry=True, housing_contact=True,
                               inhand_tilt_deg=tilt, insertion_growth_deg=growth)
            plant.cmd[:] = [.09, .4, .8]
            skill = skill_type(plant, None)
            advance = plant.step
            turns = []

            def step(delta, turn):
                if skill.in_hole:
                    assert delta[2] <= 0.
                turns.append(np.linalg.norm(turn))
                return advance(delta, turn)

            plant.step = step
            outcome = skill.descend(0.)
            depth = plant.min_tip_depth_mm()
            print(f"{label:15s} {version:8s} {outcome:7s} {depth:.3f} mm "
                  f"{plant.peak_contact_n:.3f} N {max(turns):.5f}°/tick "
                  f"{sum(turns):.3f}° total", flush=True)
            if version == "archived":
                assert outcome != "seated"
                if label == "o0.5_d180_t0":
                    assert 8.8 <= depth <= 9.1
            else:
                assert outcome == "seated" and plant.seated()
                assert plant.peak_rim_force <= 3. and plant.peak_contact_n <= 5.
                assert max(turns) <= .3 and sum(turns) <= 3.


def captured_frames():
    capture = f2_evidence("fh_f2b")
    geometry = source.Geometry.load(GEOMETRY)
    mount = source.from_wxyz(json.loads((capture / "pitch_check.json").read_text())["camera_in_hand_wxyz"])
    frames = [source.Frame(p.parent, source.Camera.load(p), source.Camera.load(p.parent / "head_rgbd.npz"))
              for p in sorted((capture / "capture").glob("*/*/wrist_rgbd.npz"))]
    assert len(frames) == 18
    return frames, geometry, mount


def fit_frames(frames, geometry, mount, scenario, repeat):
    original = source.estimate
    diagnostics = []

    def fit(*args):
        params = {}
        diagnostics.append(params)
        return original(*args, diagnostics=params)

    with patch.object(source, "estimate", fit):
        scores = source.run_repeat(frames, geometry, mount, scenario, repeat)
    return list(zip(scores, diagnostics, strict=True))


class EntryPlant(SlidePlant):
    def rezero_bias(self, steps, *, settle_steps):
        # SlidePlant generates contact forces directly, with no held-grasp bias.
        substeps = self.substeps
        self.substeps = settle_steps + steps
        self.set_phase("approach_settle")
        try:
            self.step(np.zeros(3), np.zeros(3))
        finally:
            self.substeps = substeps

    def camera_pose(self):
        rotation = self.rotation * Rotation.from_rotvec(self.inhand_deg, degrees=True)
        # The r5 pivot sits above the plane used by the RGB-D tip centroid.
        offset = rotation.apply([0., 0., -BODY_TIP_MM[2]])
        return self.cmd + self.drift - np.r_[self.hole, 0.] + offset, rotation

    def return_to_observation(self, skill):
        target = np.asarray(OBSERVATION_MM) + np.r_[self.hole, BODY_TIP_MM[2]]
        current = self.cmd.copy()
        return (skill.move("observation_return", np.r_[target[:2] - current[:2], 0.])
                and skill.move("observation_height", np.array([0., 0., target[2] - current[2]])))


def case(seed, group, frames, *, random_inhand=False):
    rng = np.random.default_rng([2972, seed])
    tilt = float(seed % 2)
    direction = (90, 180)[(seed // 2) % 2]
    horizon = np.deg2rad(rng.uniform(0., 360.))
    displacement = rng.uniform(0., .25) * np.array([np.cos(horizon), np.sin(horizon)])
    slip_yaw = rng.uniform(0., 1.) * rng.choice([-1., 1.])
    inhand = np.zeros(2)
    if random_inhand:
        tilt_rng = np.random.default_rng([3581, seed])
        angle = tilt_rng.uniform(0., 2. * np.pi)
        inhand = tilt_rng.uniform(0., 1.5) * np.array([np.cos(angle), np.sin(angle)])
    plant = EntryPlant(OBSERVATION_MM[:2], tilt_deg=tilt, rotation_direction=direction,
                       slide_contact=True, mouth_entry=True, disturbances=True, seed=seed,
                       housing_contact=True, inhand_tilt_deg=inhand)
    plant.cmd[2] = plant.start_z = OBSERVATION_MM[2] + BODY_TIP_MM[2]
    plant.set_phase("observe")
    moves = []
    advance = plant.step
    slip_applied = False
    crossed_mouth = False
    measurements = []
    peak_entry_n = peak_in_hole_n = 0.
    peak_pivot_deg = pivot_travel_deg = 0.
    contact_offsets = []
    seat = None

    def capture(attempt, index):
        for _ in range(3):
            if skill.step("observe_hold"):
                return None
        score, diag = frames(attempt, index)
        if score.fitted is None:
            return None
        error = score.errors()
        xyz, model_rotation = plant.camera_pose()
        yaw = np.rad2deg(np.arctan2(model_rotation.as_matrix()[1, 0], model_rotation.as_matrix()[0, 0]))
        fit = Observation.from_estimate(score.fitted, diag)
        rel = np.r_[xyz[:2], yaw, xyz[2]] + error[:4]
        opening, tip = score.truth
        true_r = opening[:3, :3].T @ tip[:3, :3]
        fit_r = score.fitted.opening[:3, :3].T @ score.fitted.plug_tip[:3, :3]
        estimated = Rotation.from_matrix(fit_r @ true_r.T) * model_rotation
        estimated_matrix = estimated.as_matrix()
        estimated_yaw = np.rad2deg(np.arctan2(estimated_matrix[1, 0], estimated_matrix[0, 0]))
        turn = (Rotation.from_euler("z", rel[2] - estimated_yaw, degrees=True) * estimated).inv()
        measurements.append((attempt, *error[:4]))
        return Observation(rel, fit.opening_delta_mm, diag, turn.as_rotvec(degrees=True))

    def step(dp, dr):
        nonlocal slip_applied, crossed_mouth, peak_entry_n, peak_in_hole_n, peak_pivot_deg, pivot_travel_deg
        # The same exogenous free-air grasp shift is injected during the final
        # lateral transfer in the contact trial and its matched-air control.
        slip = not slip_applied and plant._phase == "align_above" and np.linalg.norm(dp[:2]) > .4
        if slip:
            plant.drift[:2] += displacement
            plant.rotation = Rotation.from_euler("z", slip_yaw, degrees=True) * plant.rotation
            slip_applied = True
        start_offset = len(plant.inhand_trace)
        result = advance(dp, dr)
        count = len(result[0])
        fraction = count / plant.substeps
        moves.append((dp * fraction, dr * fraction, plant._phase, slip, count))
        if plant._phase in ("vertical_entry", "insert", "unload", "withdraw"):
            contact_offsets.extend(start_offset + i for i, (force, _) in enumerate(result[0])
                                   if np.linalg.norm(force) >= .15)
        if plant._phase == "unload":
            peak_in_hole_n = max(peak_in_hole_n, *(float(np.linalg.norm(force)) for force, _ in result[0]))
        if plant._phase in ("vertical_entry", "insert"):
            crossed_mouth |= plant._inside and plant.physical_min_gap_mm <= -.15
            peak = max(float(np.linalg.norm(force)) for force, _ in result[0])
            if skill.in_hole:
                assert dp[2] <= 0.
                peak_in_hole_n = max(peak_in_hole_n, peak)
                turn = np.linalg.norm(dr)
                peak_pivot_deg = max(peak_pivot_deg, turn)
                pivot_travel_deg += turn
            else:
                peak_entry_n = max(peak_entry_n, peak)
        return result

    def on_seat():
        nonlocal seat
        seat = (plant.seated(), plant.min_tip_depth_mm())

    initial_inhand = plant.inhand_deg.copy()
    plant.step = step
    skill = VisionEntrySkill(plant, capture, on_seat=on_seat)
    outcome = skill.run()
    seated, depth = seat if seat is not None else (plant.seated(), plant.min_tip_depth_mm())
    seconds = plant.sim_time()
    terminal_axial = next((r.params["axial_n"] for r in reversed(skill.calls)
                           if "axial_n" in r.params), "")
    if outcome == "cap" and not skill.in_hole and np.linalg.norm(skill.force) >= .15:
        skill.retreat("release_for_measurement", .35)

    def air_replay(lift):
        control = SlidePlant(tilt_deg=tilt, rotation_direction=direction, slide_contact=True,
                             inhand_tilt_deg=inhand)
        control.cmd[2] = control.start_z = plant.start_z + lift
        control.rotation = plant.start_rotation
        for dp, dr, phase, slip, count in moves:
            control.set_phase(phase)
            if slip:
                control.drift[:2] += displacement
                control.rotation = Rotation.from_euler("z", slip_yaw, degrees=True) * control.rotation
            control.substeps = count
            control.step(dp, dr)
        return control

    control = air_replay(LIFT_MM)
    check_clearance(control.lowest_gap_mm, control.peak_contact_n)
    assert len(control.inhand_trace) == len(plant.inhand_trace)
    contact_mask = np.zeros(len(plant.inhand_trace) + 1, dtype=bool)
    contact_mask[np.asarray(contact_offsets, dtype=int) + 1] = True
    final, peak = rotation_residuals(np.vstack([initial_inhand, plant.inhand_trace]),
                                     np.vstack([initial_inhand, control.inhand_trace]), contact_mask)
    peak = peak if peak is not None else 0.
    final = final if outcome == "seated" else None
    return dict(seed=seed, group=group, cohort="random_inhand" if random_inhand else "original",
                frame=frames(0, 0)[0].frame.name, tilt_deg=tilt,
                inhand_short_deg=inhand[0], inhand_long_deg=inhand[1],
                rotation_direction=direction, slip_x_mm=displacement[0], slip_y_mm=displacement[1],
                slip_yaw_deg=slip_yaw, slip_applied=int(slip_applied), outcome=outcome,
                seated=int(seated), min_tip_depth_mm=depth,
                crossed_mouth=int(crossed_mouth), time_s=seconds,
                target_n=controller.FORCE_N, peak_rim_n=plant.peak_rim_force,
                peak_insert_n=plant.peak_contact_by_phase.get("insert", 0.),
                peak_entry_n=plant.peak_contact_by_phase.get("vertical_entry", 0.),
                peak_entry_sensed_n=peak_entry_n, peak_in_hole_sensed_n=peak_in_hole_n,
                max_sensed_n=skill.peak_sensed_n, peak_pivot_deg=peak_pivot_deg,
                pivot_travel_deg=pivot_travel_deg,
                peak_net_deg=peak, final_net_deg=final, withdrawn=int(outcome == "seated"),
                final_unloaded=int(abs(skill.force[2]) < .15
                     and np.linalg.norm(skill.force[:2]) < .15), terminal_axial_n=terminal_axial,
                lowest_command_gap_mm=plant.lowest_gap_mm, air_clearance_mm=control.lowest_gap_mm,
                air_contact_n=control.peak_contact_n,
                branches="|".join(f"{r.name}:{r.termination}" for r in skill.calls),
                stop_height_mm=next((r.params["height_mm"] for r in reversed(skill.calls)
                                     if r.name == "descent" and "height_mm" in r.params), ""),
                v1_decisions="|".join(r.params["rejected"] for r in skill.calls if r.name == "observe"),
                vision_errors=json.dumps(np.round(measurements, 5).tolist(), separators=(",", ":")))


def run_case(frames, geometry, mount, clean, index):
    seed = index % 240
    random_inhand = index >= 240
    group = "clean" if seed < 120 else "stress"
    frame = np.random.default_rng([1891, seed]).integers(len(frames))
    if group == "clean":
        return case(seed, group, lambda *_: clean[frame], random_inhand=random_inhand)
    # run_repeat fixes calibration for all inputs in a repeat and gives
    # each input its own depth and RGB draws. Replay the same archived
    # view within an episode so scene changes cannot become camera noise.
    rows = fit_frames([frames[frame]] * 3, geometry, mount, source.SCENARIOS[-2], 1000 + seed)

    def observation(attempt, index):
        if attempt and len(rows) == 3:
            rows.extend(fit_frames([frames[frame]] * 6, geometry, mount, source.SCENARIOS[-2],
                                   1000 + seed)[3:])
        return rows[3 * attempt + index]

    return case(seed, group, observation, random_inhand=random_inhand)


def init_worker(run):
    global _worker
    _worker = run


def run_worker(seed):
    return _worker(seed)


def write_grid(stream, results):
    for seed, result in enumerate(results):
        if seed == 0:
            writer = csv.DictWriter(stream, fieldnames=result)
            writer.writeheader()
        writer.writerow(result)
        if seed % 60 == 59:
            print(seed + 1, "cases", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screen", action="store_true", help="compare R3 targets on a fixed subset")
    parser.add_argument("--reproduce-tilt", action="store_true", help="replay the archived tilt binds")
    parser.add_argument("--workers", type=int, default=1, help="CPU workers for independent episodes")
    args = parser.parse_args()
    if args.reproduce_tilt:
        replay_tilt_binds()
        return
    for label in ("A", "C"):
        replay = smoke_replay(label, slide_contact=True)
        loop = smoke_closed_loop(label)
        assert not loop["seated"] and "loaded_travel_budget" in loop["closed_loop"]
        print(label, replay["slide_peaks_deg"], loop["closed_loop"], flush=True)
    plant = EntryPlant(OBSERVATION_MM[:2], rotation_direction=90, slide_contact=True, mouth_entry=True)
    plant.cmd[2] = plant.start_z = OBSERVATION_MM[2] + BODY_TIP_MM[2]

    def exact(attempt, index):
        xyz, attitude = plant.camera_pose()
        return Observation(np.r_[xyz[:2], 0., xyz[2]], 0.,
                           dict.fromkeys(FIT_LIMITS, 0.), attitude.inv().as_rotvec(degrees=True))

    skill = VisionEntrySkill(plant, exact)
    exact_outcome = skill.run()
    print("exact pose", exact_outcome, [r.params for r in skill.calls if r.name == "descent"],
          "lowest vertex command gap", plant.lowest_gap_mm, flush=True)
    cv2.setNumThreads(1)
    frames, geometry, mount = captured_frames()
    clean = fit_frames(frames, geometry, mount, source.SCENARIOS[0], 0)

    run = partial(run_case, frames, geometry, mount, clean)

    if args.screen:
        with (GEOMETRY / "fh_f2d/mc.csv").open(newline="") as stream:
            accepted_stress = [int(row["seed"]) for row in csv.DictReader(stream)
                               if row["group"] == "stress" and row["branches"].startswith("observe:accepted")]
        seeds = [*range(0, 120, 11), *accepted_stress[::2]]
        for target in (.5, .6, .7, .85, 1., 1.25, 1.5):
            with patch.object(controller, "FORCE_N", target):
                rows = [run(seed) for seed in seeds]
            for group in ("clean", "stress"):
                selected = [r for r in rows if r["group"] == group]
                print(group, target, sum(r["crossed_mouth"] for r in selected),
                      sum(r["seated"] for r in selected), max(r["peak_net_deg"] for r in selected),
                      Counter(r["outcome"] for r in selected), flush=True)
        return

    out = GEOMETRY / "fh_f2d_r6/mc.csv"
    out.parent.mkdir(exist_ok=True)
    temp = out.with_suffix(".tmp")
    with temp.open("w", newline="") as stream:
        if args.workers == 1:
            write_grid(stream, map(run, range(480)))
        else:
            # Fork shares read-only archived arrays; only seeds cross the queue.
            with ProcessPoolExecutor(args.workers, mp_context=get_context("fork"),
                                     initializer=init_worker, initargs=(run,)) as pool:
                write_grid(stream, pool.map(run_worker, range(480)))
    temp.replace(out)


if __name__ == "__main__":
    main()
