"""Run F1 peck baselines, then write the CPU-only F2a factorial grid."""

import argparse
from collections import Counter
import csv
import itertools
import json
from pathlib import Path
import runpy
import sys

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

sys.path.insert(0, str(ROOT / "hdmi_gates"))
from ref_fh_prims_v3 import Primitives, f1_fixed
from hdmi_gates.compliant_insert import LowPass
from hdmi_gates.slide_skill import EntryEvidence, STANDOFF_MM, TIME_LIMIT_S, SlideSkill
from hdmi_slide_plant import GEOMETRY, OPENING, PAD_SHEAR_FROM_NORMAL, InHandRotation, SlidePlant
from hdmi_withdraw_plant import f2_evidence

OUTPUT = GEOMETRY / "fh_f2a_r5"
ROTATION_LIMIT_DEG = .2


def peck_baseline(*, contactdiag=False):
    for probe_only, offset in itertools.product((False, True), ((0., 1.), (0., 0.))):
        plant = SlidePlant(offset, tilt_deg=1., disturbances=True, legacy_handover=True,
                           f1_contactdiag=contactdiag)
        prims = Primitives(plant)
        if probe_only:
            # Force the peck entry point using a real reference touch: the
            # full legacy sequence can skip peck when its first pose fits.
            for _ in range(35):
                plant.step([-.1, 0., 0.], [0., 0., 0.])
            reference = prims.move_until_contact(speed_mm_s=.5)
            if reference.flag != "contact":
                raise RuntimeError("peck fixture did not establish a rim reference")
            for _ in range(22):
                plant.step([0., 0., .05], [0., 0., 0.])
            for _ in range(35):
                plant.step([.1, 0., 0.], [0., 0., 0.])
            result = prims.peck_search(center_xy_mm=(0., 0.)).flag
        else:
            result = f1_fixed(prims)["outcome"]

        pecks = [call for call in prims.calls if call.name == "peck_search"]
        yield dict(contactdiag=contactdiag, offset=offset, mode="peck_search" if probe_only else "f1_fixed", outcome=result,
                   seconds=round(plant.sim_time(), 3), raw_false_touch_periods=len(plant.raw_false_touch_times),
                   max_false_touch_gap_mm=max(plant.false_touch_gaps_mm, default=None),
                   pecks=[dict(flag=call.flag, termination=call.termination,
                               seconds=round(call.duration_s, 3), probes=call.q("probes"),
                               climbs=sum(e["event"] == "move_blocked_climb" for e in call.events))
                          for call in pecks],
                   calls=[(call.name, call.termination) for call in prims.calls])


def line_capture():
    """Bracket S3/S4 capture on each side of the asymmetrical opening."""
    for sign in (1., -1.):
        captures = []
        for y in np.linspace(-1.7, 1.7, 69):
            plant = SlidePlant()
            skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING)
            direction = sign * skill.short_axis
            target = skill.stroke_target(np.array([0., y]), skill.short_axis)
            touch = skill.tilt_touch(target, direction, skill.half_width + STANDOFF_MM, 0., np.zeros(2))
            if touch.flag != "contact":
                continue
            report = skill.directed_slide(direction, target)
            while report.flag == "continue_line":
                report = skill.directed_slide(direction, target)
            if report.flag == "entry_candidate" and skill.entry_check().flag == "entry":
                captures.append(round(float(y), 2))
        yield dict(direction_x=sign, capture_mm=captures)


def calibration_replay():
    """Exercise the plant rotation state with saved S2 probe motion and pad wrench."""
    extract = runpy.run_path(str(GEOMETRY / "s2c5/analyze.py"))["extract"]
    sources = {
        "d90": "s2c3/r2/o1.3_d90_t0",
        "d180": "s2c3/r2/o1.3_d180_t0",
        "cross": "s2c2_smokes/cross/smokes/o1.3_d0_t0",
    }
    for name, folder in sources.items():
        episode = np.load(GEOMETRY / folder / "skill_recording_1.npy", allow_pickle=True)[0]
        values, selected, _, extra = extract(episode, name)
        model = SlidePlant(rotation_direction=90 if name == "d90" else 180).inhand
        start = selected[0]
        end = selected[-1] + 1 if name == "cross" else len(values)
        rows = episode["trace"]
        base_z = rows[start]["truth_ee_commanded_pos_m"][2]
        predicted = []
        for i in range(start, end):
            moment, axial, tangent, _ = values[i]
            if i == start:
                moment = axial = tangent = 0.  # probe orientation is the reference
            dz = 1000. * (rows[i]["truth_ee_commanded_pos_m"][2] - base_z)
            predicted.append(np.linalg.norm(model.update(dz, extra["tilt"][i], axial, tangent, moment, SlidePlant.dt)))
        peak = max(predicted)
        observed = float(values[selected, 3].max())
        clearance = [p for p, row in zip(predicted, rows[start:end]) if row["phase"] == "skill_probe_prepare_clearance"]
        end_observed = float(values[end - 1, 3])
        print(json.dumps(dict(
            calibration=name, raw_peak_deg=peak, observed_deg=observed, end_deg=predicted[-1],
            end_observed_deg=end_observed, clearance_peak_deg=max(clearance, default=0.),
        )), flush=True)
        if (abs(peak - observed) > .03
                or (name == "d180" and (max(clearance) <= .1 or abs(predicted[-1] - end_observed) > .03))):
            raise RuntimeError(f"{name} rotation calibration missed its 0.03 degree tolerance")


SMOKE = {"A": "o0.5_d180_t0/attempt1", "C": "o0_t1_d0/attempt1", "B": "o1_d90_t0/attempt2"}


def load_smoke(label):
    folder = f2_evidence(Path("fh_f2c_smoke") / SMOKE[label])
    return np.load(folder / "skill_recording_1.npy", allow_pickle=True)[0]


def smoke_plant(episode, rotation_direction, **kwargs):
    fh = episode["fh"]
    prior = fh["prior"]
    tilt = np.asarray(prior["start_tilt_xy_deg"])
    yaw = prior["yaw_err_deg"] - prior["est_yaw_deg"]
    plant = SlidePlant(
        fh["truth_start_xy_mm_diagnostic"], tilt_deg=np.linalg.norm(tilt),
        tilt_axis=tilt / np.linalg.norm(tilt), yaw_deg=yaw,
        rotation_direction=rotation_direction, **kwargs,
    )
    plant.cmd[2] = plant.start_z = fh["calls"][0]["trace"][0]["tip"][2]
    return plant


def midpoint_wrench(row):
    left, right = np.asarray(row["Fw_left"]), np.asarray(row["Fw_right"])
    lever = np.asarray(row["gel_left"][:3]) - row["gel_right"][:3]
    moments = np.asarray(row["Tw_left"]) + row["Tw_right"] + np.cross(.5 * lever, left - right)
    return np.r_[left + right, 1000. * moments]


def smoke_replay(label, *, fit=False, **plant_options):
    episode = load_smoke(label)
    fh = episode["fh"]
    motion = fh["slide_motion"]
    # Both saved strokes approached from +short axis. Use the same side
    # mapping for fit, holdout and closed-loop evaluation.
    plant = smoke_plant(episode, 90, **plant_options)
    rows = {row["step"]: row for row in episode["trace"]}
    start = motion["start_step"]
    bias = np.mean([midpoint_wrench(r) for r in rows.values() if r["phase"] == "fh_zero"], axis=0)
    reference = Rotation.from_rotvec(rows[start]["truth_inhand_rotvec_deg"], degrees=True)
    model = InHandRotation(90, np.linalg.norm(fh["prior"]["start_tilt_xy_deg"]))
    slide = []
    fit_inputs = []
    accumulated_shear = filtered_shear = 0.
    relief = []
    depth = np.nan
    previous_call = None
    observed_call_depth = None
    plant_r6 = []
    relief_travel_mm = 0.
    command_index = 0
    call_index = 0
    for cmd in motion["commands"]:
        call = fh["calls"][call_index]
        if call_index != previous_call:
            filtered = LowPass(.025, plant.dt)
            previous_call = call_index
        command_index += 1
        if command_index == len(call["trace"]) + 2:
            command_index = 0
            call_index += 1
        phase = cmd["phase"].removeprefix("fh_")
        plant.set_phase(phase)
        plant.substeps = cmd["steps"]
        fraction = cmd["steps"] / motion["substeps"]
        before = plant.cmd.copy()
        dpos = np.asarray(cmd["d_pos_mm"]) * fraction
        rv = np.asarray(cmd["d_rotvec_deg"]) * fraction
        samples, _ = plant.step(dpos, rv)
        if phase == "wall_relief":
            relief_travel_mm += dpos[2]
        for force, moment in samples:
            filtered_wrench = filtered.update(np.r_[force, moment])
        if phase == "directed_slide" and command_index != 0:
            plant_r6.append((filtered_wrench[2], plant.cmd[2]))
            depth = -plant.physical_min_gap_mm
            observed_call_depth = rows[cmd["step"] + cmd["steps"]]["truth_min_tip_depth_mm"]
        sliding = phase == "directed_slide" and np.linalg.norm(dpos[:2]) > 1e-9
        for j, (plant_force, _) in enumerate(samples, 1):
            row = rows[cmd["step"] + j]
            f, m = np.split(midpoint_wrench(row) - bias, 2)
            observed = reference.inv() * Rotation.from_rotvec(row["truth_inhand_rotvec_deg"], degrees=True)
            z = before[2] + dpos[2] * j / cmd["steps"]
            wrench_angle = model.update(
                z - plant.start_z, np.linalg.norm(row["truth_rel_tilt_deg"]),
                f[2], np.linalg.norm(f[:2]), np.linalg.norm(m), plant.dt,
                sliding=sliding, slide_gains=(0., 0., 0.) if fit else None,
            )
            if fit and phase == "directed_slide":
                shear = min(np.linalg.norm(f[:2]), 1.) * np.clip(f[2] / .25, 0., 1.) if sliding else 0.
                accumulated_shear += shear * plant.dt
                filtered_shear += -np.expm1(-plant.dt / .035) * (shear - filtered_shear)
                fit_inputs.append((wrench_angle, filtered_shear, accumulated_shear))
            if phase == "directed_slide":
                slide.append([np.rad2deg(observed.magnitude()), np.linalg.norm(wrench_angle),
                              np.linalg.norm(plant.inhand_trace[-len(samples) + j - 1])])
            if phase == "wall_relief":
                lift = relief_travel_mm - dpos[2] * (1. - j / cmd["steps"])
                relief.append([lift, plant_force[2], np.linalg.norm(plant_force), f[2], np.linalg.norm(f)])
    if fit:
        from scipy.optimize import least_squares

        base, rapid, dose = zip(*fit_inputs)
        observed = np.asarray(slide)[:, 0]

        def residual(gains):
            elastic, saturation, rate = gains
            response = elastic * np.asarray(rapid) - saturation * np.expm1(-rate * np.asarray(dose))
            return np.linalg.norm(base + response[:, None] * model.load_axis, axis=1) - observed

        result = least_squares(residual, [.2, .8, .3], bounds=([0., 0., 0.], [3., 4., 10.]))
        return dict(fit_gains=result.x.tolist(), rms_deg=float(np.sqrt(np.mean(result.fun**2))))
    assert call_index == len(fh["calls"]) and not command_index
    return dict(trace=label, slide_peaks_deg=np.max(slide, axis=0).tolist(),
                last_slide_depth_mm=depth, observed_last_slide_depth_mm=observed_call_depth,
                final_plant_axial_n=plant_r6[-1][0],
                plant_legacy_max_low_drop_mm=legacy_low_drop(plant_r6),
                relief=np.round(np.array(relief)[[5, 11, 17, 20]], 3).tolist() if len(relief) >= 21 else [])


def legacy_low_drop(samples):
    loaded_height = None
    drop = 0.
    for axial, height in samples:
        if axial >= .15:
            loaded_height = height
        elif loaded_height is not None:
            drop = max(drop, loaded_height - height)
    return drop


def saved_entry_evidence():
    fit_trace = load_smoke("A")["fh"]
    elapsed = 0.
    evidence = EntryEvidence()
    old_samples = []
    candidate = None
    accepted = False
    for call in fit_trace["calls"]:
        if call["name"] in ("directed_slide", "entry_check"):
            for row in call["trace"]:
                axial, height = row["f"][2], row["tip"][2]
                if call["name"] == "directed_slide":
                    old_samples.append((axial, height))
                accepted = evidence.update(elapsed + row["t"], axial, height) or accepted
                if evidence.candidate and candidate is None:
                    candidate = evidence.drop_mm
        elapsed += call["duration_s"]
    return dict(trace="A", old_drop_mm=legacy_low_drop(old_samples), revised_drop_mm=candidate,
                confirmed_on_saved_samples=accepted)


def smoke_closed_loop(label, *, contact_force_n=.5):
    episode = load_smoke(label)
    plant = smoke_plant(episode, 90, slide_contact=True)
    moves = []
    advance = plant.step

    def record(dpos, turn):
        moves.append((np.asarray(dpos).copy(), np.asarray(turn).copy()))
        return advance(dpos, turn)

    plant.step = record
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING,
                       contact_force_n=contact_force_n)
    prior = episode["fh"]["prior"]
    tilt = prior["start_tilt_xy_deg"]
    yaw = prior["yaw_err_deg"] - prior["est_yaw_deg"]
    reports = skill.run(prior["est_xy_mm"], prior["est_yaw_deg"], start_tilt_xy=tilt,
                        start_yaw=yaw, approach_sign=1)
    return dict(trace=label, closed_loop=[r.flag for r in reports if r.flag != "continue_rotation"],
                seated=plant.seated(), peak_rim_n=plant.peak_rim_force, time_s=plant.sim_time(),
                slide_mm=skill.loaded_travel_mm,
                **replay_rotation(plant, moves, 90, np.linalg.norm(tilt)))


def smoke_rejection():
    prior = load_smoke("B")["fh"]["prior"]
    plant = SlidePlant(slide_contact=True)
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING)
    try:
        skill.run(prior["est_xy_mm"], prior["est_yaw_deg"], start_tilt_xy=prior["start_tilt_xy_deg"])
    except ValueError as exc:
        if "R1 gate" not in str(exc):
            raise
        return dict(trace="B", prior_mm=float(np.linalg.norm(prior["est_xy_mm"])), rejected=True,
                    steps=plant.steps)
    raise AssertionError("B passed S1")


def replay_rotation(plant, moves, direction, tilt):
    """Translate the whole command trajectory by one constant to keep it 2 mm clear."""
    lift = 2.15 - plant.lowest_gap_mm  # allow for the changed footprint attitude in air
    control = SlidePlant(tilt_deg=tilt, rotation_direction=direction, slide_contact=plant.slide_contact)
    control.cmd[2] = control.start_z = plant.start_z + lift
    control.rotation = plant.start_rotation
    for d_pos, d_rv in moves:
        control.step(d_pos, d_rv)
    if len(control.inhand_trace) != len(plant.inhand_trace):
        raise RuntimeError("matched control has a different sample count")
    if control.lowest_gap_mm < 2. - 1e-8 or control.peak_contact_n:
        raise RuntimeError("matched control did not stay at least 2 mm clear")
    raw_rot = Rotation.from_rotvec(plant.inhand_trace, degrees=True)
    air_rot = Rotation.from_rotvec(control.inhand_trace, degrees=True)
    net = np.rad2deg((air_rot.inv() * raw_rot).magnitude())
    return dict(
        rotation_fit_deg=direction, raw_rotation_deg=np.rad2deg(raw_rot.magnitude()).max(),
        air_rotation_deg=np.rad2deg(air_rot.magnitude()).max(), net_rotation_deg=net.max(),
        final_net_rotation_deg=net[-1], air_lift_mm=lift, air_min_clearance_mm=control.lowest_gap_mm,
    )


def grid(*, rotation=False, skill_cls=SlideSkill, seeds=None, contact_force_n=.5, tilt_target_deg=5.):
    cases = itertools.product((0., .5, .8), range(0, 360, 45), (0., -1., 1., -2., 2.), (0., 1.))
    for seed, (radius, heading, yaw, tilt) in enumerate(cases):
        if seeds is not None and seed not in seeds:
            continue
        theta = np.deg2rad(heading)
        offset = radius * np.array([np.cos(theta), np.sin(theta)])
        # Use the smoke prior construction on a realized in-gate start radius.
        perturbed = theta + np.deg2rad(30.)
        prior = -1.2 * radius * np.array([np.cos(perturbed), np.sin(perturbed)])
        direction = (90 if prior[0] < -1e-9 else 180) if rotation else None
        plant = SlidePlant(offset, tilt_deg=tilt, disturbances=True, seed=seed, rotation_direction=direction,
                           slide_contact=True)
        moves = []
        if rotation:
            step = plant.step

            def record(d_pos, d_rv):
                moves.append((np.asarray(d_pos).copy(), np.asarray(d_rv).copy()))
                return step(d_pos, d_rv)

            plant.step = record
        skill = skill_cls(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING,
                          contact_force_n=contact_force_n, tilt_deg=tilt_target_deg)
        reports = skill.run(prior, yaw, start_tilt_xy=(0., tilt))
        seated = plant.seated()  # Evaluation only.
        final = reports[-2] if reports[-1].name == "retreat" else reports[-1]
        touchdown = skill.deadline - TIME_LIMIT_S
        retreat_time = reports[-1].duration_s if reports[-1].name == "retreat" else 0.
        yield dict(seed=seed, realized_start_radius_mm=radius, start_heading_deg=heading,
                   start_x_mm=round(offset[0], 8), start_y_mm=round(offset[1], 8),
                   s1_estimate_radius_mm=round(np.linalg.norm(prior), 8),
                   prior_error_x_mm=round(prior[0] + offset[0], 8),
                   prior_error_y_mm=round(prior[1] + offset[1], 8),
                   yaw_error_deg=yaw, start_tilt_deg=tilt,
                   seated=int(seated), controller_seated=int(final.flag == "seated"), outcome=final.flag,
                   peak_rim_n=round(plant.peak_rim_force, 8),
                   peak_rim_phase=max(plant.peak_rim_by_phase, key=plant.peak_rim_by_phase.get), peak_lateral_n=round(plant.peak_lateral, 8),
                   time_s=round(plant.sim_time(), 3),
                   touchdown_s=round(touchdown, 3) if np.isfinite(touchdown) else "",
                   search_s=round(plant.sim_time() - touchdown - retreat_time, 3) if np.isfinite(touchdown) else "",
                   loaded_slide_mm=round(skill.loaded_travel_mm, 6),
                   loaded_slide_s=round(skill.search_ended_s - skill.search_started_s, 3)
                   if skill.search_ended_s is not None else "",
                   wall_blocks=sum(report.flag == "wall_block" for report in reports),
                   slip_accumulated_mm=round(plant.slip_mm, 8),
                   slip_displacement_mm=round(plant.measured_slip_mm(), 8), contact_cycles=plant.contact_cycles,
                   skills="|".join(dict.fromkeys(report.name for report in reports)),
                   skill_flags="|".join(report.flag for report in reports if report.flag != "continue_rotation"),
                   **(replay_rotation(plant, moves, direction, tilt) if rotation else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--capture", action="store_true", help="also bracket nominal line-only capture")
    parser.add_argument("--grid-only", action="store_true", help="skip the unchanged F1 baselines")
    parser.add_argument("--rotation", action="store_true", help="evaluate in-hand rotation against a matched air replay")
    parser.add_argument("--smoke-replay", action="store_true", help="fit A and validate saved A/C commands")
    parser.add_argument("--contact-force", type=float, default=.5)
    parser.add_argument("--calibrate-only", action="store_true", help="replay saved probe evidence and skip the grid")
    args = parser.parse_args()
    if args.smoke_replay:
        from scipy.optimize import brentq

        fit = smoke_replay("A", fit=True, slide_contact=True)
        np.testing.assert_allclose(InHandRotation.SLIDE_GAINS, fit["fit_gains"], atol=1e-6)

        def error(gain):
            observed, _, generated = smoke_replay(
                "A", slide_contact=True, pad_shear_from_normal=gain,
            )["slide_peaks_deg"]
            return generated - observed

        fitted_gain = brentq(error, 0., .6, xtol=1e-5)
        np.testing.assert_allclose(PAD_SHEAR_FROM_NORMAL, fitted_gain, atol=1e-4)
        print(json.dumps(dict(**fit, generated_pad_shear_gain=fitted_gain)))
        print(json.dumps(saved_entry_evidence()))
        for label in ("A", "C"):
            print(json.dumps(smoke_replay(label, slide_contact=True)))
            print(json.dumps(smoke_closed_loop(label, contact_force_n=args.contact_force)))
        print(json.dumps(smoke_rejection()))
        return
    if args.calibrate_only:
        calibration_replay()
        return
    args.out.mkdir(parents=True, exist_ok=True)

    if args.capture:
        for row in line_capture():
            print(json.dumps(row), flush=True)

    if not args.grid_only:
        for row in itertools.chain(peck_baseline(), peck_baseline(contactdiag=True)):
            print(json.dumps(row), flush=True)

    temp = args.out / "mc.csv.tmp"
    with temp.open("w", newline="") as stream:
        writer = None
        for row in grid(rotation=args.rotation, contact_force_n=args.contact_force):
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=row.keys())
                writer.writeheader()
            writer.writerow(row)
    temp.replace(args.out / "mc.csv")
    with (args.out / "mc.csv").open(newline="") as stream:
        results = list(csv.DictReader(stream))
    print("Cases:", len(results), "outcomes:", dict(Counter(case["outcome"] for case in results)))
    print("Seated:", sum(int(case["seated"]) for case in results),
          "maximum rim N:", max(float(case["peak_rim_n"]) for case in results),
          "median s:", np.median([float(case["time_s"]) for case in results]))
    if args.rotation:
        angles = [float(case["net_rotation_deg"]) for case in results]
        print("Net rotation >= 0.2 deg:", sum(a >= ROTATION_LIMIT_DEG for a in angles), "max deg:", max(angles))


if __name__ == "__main__":
    main()
