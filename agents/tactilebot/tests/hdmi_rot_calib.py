"""Offline extraction and calibration from compact F2 matched pairs."""
import csv
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_gates import compliant_insert as ci
from hdmi_gates import vision_entry_skill as ve
from hdmi_gates.f2_formal_score import command_offsets, read_json, read_ledger
from hdmi_gates.fh_motion_replay import check_clearance

ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
ANCHOR = "o0.5_d0_t0"


@dataclass
class Pair:
    name: str
    summary: dict
    replay: dict
    dt: float
    phases: dict
    residual: np.ndarray
    run_drift: np.ndarray
    replay_drift: np.ndarray
    loaded: np.ndarray
    translation: np.ndarray
    pivot: np.ndarray
    height: np.ndarray
    lateral: np.ndarray
    moment: np.ndarray
    axial: np.ndarray
    total: np.ndarray
    calls: dict
    cap: dict | None


def relative(rotation):
    return rotation[0].inv() * rotation


def inverse_tanh(vectors, speed, gain, deadband):
    """Recover filtered active samples. Saturated/zero commands are censored."""
    magnitude = np.linalg.norm(vectors, axis=1)
    valid = (magnitude > 1e-5) & (magnitude < .998 * speed)
    values = np.full_like(vectors, np.nan)
    size = speed * np.arctanh(magnitude[valid] / speed) / gain + deadband
    values[valid] = vectors[valid] * (size / magnitude[valid])[:, None]
    return values


def extract(record, mount, stock_opening):
    run = record["summary"]
    control = record["control"]["summary"]
    if control["outcome"] != "clear":
        raise ValueError(f"replay {control['outcome']}")
    check_clearance(control["min_clearance_mm"], control["peak_external_contact_n"])
    directory = Path(run["artifact"])
    motion = read_json(directory / "motion.json")
    vision = read_json(directory / "vision.json")
    start, ticks, _ = command_offsets(motion)
    dt = motion["dt_s"]
    if (control["ticks"], control["seed"], run["setup"]) != (ticks, motion["seed"], motion["setup"]):
        raise ValueError("pair metadata mismatch")
    with np.load(directory / "rotation.npz") as trace:
        raw, loaded = trace["inhand_deg"], trace["contact"]
    with np.load(Path(control["artifact"]) / "rotation.npz") as trace:
        air = trace["inhand_deg"]
    if raw.shape != (ticks + 1, 3) or air.shape != raw.shape or loaded.shape != (ticks + 1,):
        raise ValueError("pair tick mismatch")

    commands = motion["commands"]
    begin = np.array([cmd["step"] - start for cmd in commands])
    end = begin + [cmd["steps"] for cmd in commands]
    tags = np.array([cmd["phase"].removeprefix("fh_") for cmd in commands])
    before, after = (np.array([cmd[key] for cmd in commands])
                     for key in ("hand_start_m_wxyz", "hand_end_m_wxyz"))
    before_r = Rotation.from_quat(before[:, 3:], scalar_first=True)
    after_r = Rotation.from_quat(after[:, 3:], scalar_first=True)
    descent = np.flatnonzero(np.isin(tags, ["vertical_entry", "insert"]))
    pre = begin[descent[0]]
    frame = [f for f in vision["frames"] if f.get("rejection") is None
             and "plug_tip_mm" in f and f["step"] <= start + pre][-1]
    with np.load(directory / f"{frame['label']}_wrist.npz") as wrist:
        camera = wrist["camera_to_world"]
    camera_r = Rotation.from_matrix(camera[:3, :3])
    hand_r = camera_r * mount[1].inv()
    hand_p = camera[:3, 3] - hand_r.apply(mount[0])
    tip_local = hand_r.inv().apply(np.asarray(frame["plug_tip_mm"])[:3, 3] / 1000. - hand_p)
    opening = np.asarray(frame["opening_mm"])
    axes = Rotation.from_matrix(opening[:3, :3])
    a = axes.inv().apply(before[:, :3] * 1000. + before_r.apply(tip_local) * 1000.)
    b = axes.inv().apply(after[:, :3] * 1000. + after_r.apply(tip_local) * 1000.)
    heights = a[:, 2] - a[descent[0], 2] + 1.
    calls = {call["name"]: call for call in vision["calls"]}
    seat = calls.get("seat_check")
    # A seat event gives a second registration check. Camera pose translation
    # conventions affect the pivot lever, so report the recorded seat separately.
    floor = None
    if seat and seat["termination"] == "seated":
        seat_end = end[descent[-1]]
        floor_seconds = ve.STALL_S + ve.IN_HOLE_STALL_S if seat["params"]["floor_stall"] else .15
        floor = seat_end - round(floor_seconds / dt)

    phase_tags = tags.copy().astype("U24")
    phase_tags[begin < pre] = "pre_contact"
    insert = tags == "insert"
    phase_tags[insert] = "shallow"
    phase_tags[insert & (heights <= -ve.DEEP_INSERT_DEPTH_MM)] = "deep"
    if floor is not None:
        phase_tags[insert & (begin >= floor)] = "floor"
    intervals = {}
    first = 0
    for last in np.r_[np.flatnonzero(phase_tags[1:] != phase_tags[:-1]) + 1, len(tags)]:
        phase = phase_tags[first]
        intervals[phase] = (int(begin[first]), int(end[last - 1]))
        first = last

    ref = stock_opening.inv() * before_r[descent[0]] * Rotation.from_rotvec(raw[0], degrees=True)
    run_rel, air_rel = [relative(Rotation.from_rotvec(values, degrees=True)) for values in (raw, air)]
    residual = ref.apply((air_rel.inv() * run_rel).as_rotvec(degrees=True))
    translation = np.zeros((ticks + 1, 3))
    pivot = np.zeros_like(translation)
    height = np.full(ticks + 1, np.nan)
    turn = (axes.inv() * after_r * before_r.inv() * axes).as_rotvec(degrees=True)
    lateral = np.full_like(translation[:, :2], np.nan)
    moment = np.full_like(lateral, np.nan)
    axial = np.full(ticks + 1, np.nan)
    total = np.full(ticks + 1, np.nan)
    for i in range(len(begin)):
        steps = end[i] - begin[i]
        window = slice(begin[i] + 1, end[i] + 1)
        translation[window] = (b[i] - a[i]) / steps
        pivot[window] = turn[i] / steps
        height[window] = heights[i] + translation[end[i], 2] * np.arange(1, steps + 1)
    rates = (b - a) / ((end - begin) * dt)[:, None]
    g = ci.Gains()
    corrections = insert & (heights <= -ve.IN_HOLE_DEPTH_MM)
    was_clipped = np.linalg.norm(np.cumsum(np.where(corrections[:, None], b[:, :2] - a[:, :2], 0.),
                                           axis=0), axis=1) >= g.lat_total_cap_mm - 1e-4
    selected = corrections & ~was_clipped
    lateral[begin[selected]] = inverse_tanh(rates[selected, :2], g.v_lat_max_mm_s, g.k_f,
                                            g.lat_deadband_n)
    selected = corrections & (heights <= -ve.DEEP_INSERT_DEPTH_MM)
    moment[begin[selected]] = inverse_tanh(turn[selected, :2] / dt, ve.PIVOT_SPEED_DEG_S,
                                           ve.PIVOT_GAIN_DEG_S_NMM, ve.PIVOT_DEADBAND_NMM)
    # Moving, unsaturated descent commands expose the prior filtered axial
    # sample. Shallow lateral force changes the effective axial target.
    vertical_active = ((tags == "vertical_entry") & (heights <= .9)
                       & (np.linalg.norm(rates, axis=1) < .249)
                       & (np.abs(rates[:, 2]) > .001))
    axial[begin[vertical_active]] = ve.FORCE_N + rates[vertical_active, 2] / (4. * g.kp_f)
    best = np.inf
    progressed = 0
    for index in np.flatnonzero(insert):
        tick_now = begin[index]
        if heights[index] <= best - .025:
            best, progressed = heights[index], tick_now
        in_hole = corrections[index]
        deep = heights[index] <= -ve.DEEP_INSERT_DEPTH_MM
        speed = ve.IN_HOLE_SPEED_MM_S if deep else ve.INSERT_SPEED_MM_S
        if not -speed + .001 < rates[index, 2] < -.001:
            continue
        limit = ve.IN_HOLE_STALL_S if in_hole else ve.STALL_S
        top = ve.IN_HOLE_TARGET_MAX_N if in_hole else ve.CAP_N
        ramp = np.clip(((tick_now - progressed) * dt - ve.STALL_S) / limit, 0., 1.)
        target = ve.INSERT_TARGET_N + (top - ve.INSERT_TARGET_N) * ramp
        if in_hole and not deep:
            xy = np.linalg.norm(lateral[tick_now])
            if not np.isfinite(xy):
                if was_clipped[index] or np.linalg.norm(rates[index, :2]) > 1e-5:
                    continue
                xy = g.lat_deadband_n
            target = min(target, np.sqrt(max(0., ve.SHANK_FEED_STOP_N**2 - xy**2)))
        axial[tick_now] = target + rates[index, 2] / (8. * g.kp_f)

    # In active unload, invert the unclipped axial admittance for the prior tick.
    unload = np.flatnonzero(tags == "unload")
    remaining = np.full(len(tags), np.inf)
    if len(unload):
        remaining[unload] = .5 - (a[unload, 2] - a[unload[0], 2])
    active = ((tags == "unload") & (rates[:, 2] > .0401) & (rates[:, 2] < .2499)
              & (remaining > .25 * dt))
    axial[begin[active]] = .03 + rates[active, 2] / 2.
    for window in motion["descent_windows"]:
        offset = window["start_step"] - start + 1
        samples = window["samples_n"]
        total[offset:offset + len(samples)] = samples

    cap = None
    if run["outcome"].endswith("cap"):
        with (directory.parent / "run.log").open() as stream:
            for line in stream:
                if "[vision_entry] cap phase=" in line:
                    fields = dict(field.split("=") for field in line.split("[vision_entry] cap ")[1].split())
                    cap = dict(phase=fields["phase"], step=int(fields["step"]),
                               total_n=float(fields["tared_force_n"]))
        if cap:
            total[cap["step"] - start] = cap["total_n"]
    return Pair(record["condition"], run, control, dt, intervals, residual,
                ref.apply(run_rel.as_rotvec(degrees=True)), ref.apply(air_rel.as_rotvec(degrees=True)),
                loaded, translation, pivot, height, lateral, moment, axial, total, calls, cap)


def load_pairs(root):
    capture = root.parent / "fh_f2b"
    registration = read_json(capture / "first_registration.json")
    mount = registration["mount"]["camera_in_hand_wxyz"]
    labels = read_json(capture / "capture" / registration["frame"] / "labels.json")
    opening = Rotation.from_quat(labels["truth_opening_world_m_wxyz"][3:], scalar_first=True)
    mount = np.array(mount[:3]), Rotation.from_quat(mount[3:], scalar_first=True)
    pairs, issues = [], {}
    for record in read_ledger(root / "fh_f1_launches.json"):
        try:
            pairs.append(extract(record, mount, opening))
        except (KeyError, OSError, ValueError, IndexError) as error:
            issues[record["condition"]] = str(error)
    for name in ("o1_d45_t1_d225", "o1_d135_t1_d315"):
        if not (root / name).exists():
            issues[name] = "insertion not started"
    for directory in sorted(root.glob("o*")):
        if directory.is_dir() and directory.name not in {p.name for p in pairs} | issues.keys():
            issues[directory.name] = ("insertion finished, replay absent from ledger"
                                      if list(directory.glob("attempt*/results.json"))
                                      else "insertion unfinished")
    return pairs, issues


def statistics(row, key, samples):
    values = samples[np.isfinite(samples)]
    row[f"{key}_samples"] = len(values)
    row[f"{key}_mean"] = float(np.mean(values)) if len(values) else None
    row[f"{key}_peak"] = float(np.max(values)) if len(values) else None


def phase_rows(pairs):
    for pair in pairs:
        for phase, (start, end) in pair.phases.items():
            current = slice(start + 1, end + 1)
            prior = slice(start, end)
            residual = Rotation.from_rotvec(pair.residual[[start, end]], degrees=True)
            increment = (residual[0].inv() * residual[1]).as_rotvec(degrees=True)
            row = dict(condition=pair.name, outcome=pair.summary["outcome"], phase=phase,
                       start_tick=start, end_tick=end, duration_s=(end - start) * pair.dt,
                       loaded_ticks=int(pair.loaded[current].sum()),
                       net_deg=np.linalg.norm(pair.residual[end]),
                       net_short_deg=pair.residual[end, 0], net_long_deg=pair.residual[end, 1],
                       net_yaw_deg=pair.residual[end, 2],
                       increment_short_deg=increment[0], increment_long_deg=increment[1],
                       increment_yaw_deg=increment[2],
                       raw_run_drift_deg=np.linalg.norm(pair.run_drift[end]),
                       raw_replay_drift_deg=np.linalg.norm(pair.replay_drift[end]),
                       commanded_pivot_deg=(np.linalg.norm(pair.pivot[current, :2], axis=1).sum()
                                            if phase in ("shallow", "deep", "floor") else 0.),
                       hand_rotation_deg=np.linalg.norm(pair.pivot[current], axis=1).sum(),
                       commanded_dz_mm=pair.translation[current, 2].sum())
            for index, axis in enumerate(("short", "long", "yaw")):
                row[f"raw_run_{axis}_deg"] = pair.run_drift[end, index]
                row[f"raw_replay_{axis}_deg"] = pair.replay_drift[end, index]
            statistics(row, "raw_total_n_observed", pair.total[current])
            statistics(row, "filtered_axial_n_active_estimate", pair.axial[prior])
            statistics(row, "filtered_lateral_n_active_estimate", np.linalg.norm(pair.lateral[prior], axis=1))
            statistics(row, "filtered_tip_moment_nmm_active_estimate", np.linalg.norm(pair.moment[prior], axis=1))
            yield row


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def exposure(loaded, lateral_n, moment_nmm, pull_mm_s):
    """Dimensionless shear index. Loaded samples with censored wrench get unit exposure."""
    shear = 1. + .5 * np.minimum(lateral_n / .10, 3.) + .25 * np.minimum(moment_nmm / 3., 3.)
    return np.asarray(loaded) * shear, np.asarray(loaded) * np.clip(pull_mm_s, 0., 1.)


ELASTIC_TAU_S = .35


def pair_features(pair):
    from scipy.signal import lfilter

    n = len(pair.loaded)
    pull = np.zeros(n)
    start, end = pair.phases.get("withdraw", (0, 0))
    pull[start + 1:end + 1] = pair.translation[start + 1:end + 1, 2] / pair.dt
    lateral = np.r_[np.linalg.norm(pair.lateral[1:], axis=1), 0.]
    moment = np.r_[np.linalg.norm(pair.moment[1:], axis=1), 0.]
    shear, extraction = exposure(pair.loaded, np.nan_to_num(lateral), np.nan_to_num(moment), pull)
    relaxation = -np.expm1(-pair.dt / ELASTIC_TAU_S)
    elastic = lfilter([relaxation], [1., relaxation - 1.], shear)
    dose = np.cumsum(shear) * pair.dt
    return np.column_stack((elastic, dose, np.cumsum(extraction) * pair.dt,
                            -np.expm1(-dose / 1.)))


def valid_unload(pair):
    return pair.calls.get("unload", {}).get("termination") == "unloaded"


def fit_pairs(pairs):
    """Split by endpoint availability, keeping all ticks of each pair together."""
    observed = [p for p in pairs if valid_unload(p)]
    censored = [p for p in pairs if not valid_unload(p)]
    hold = {p.name for p in observed[1::3] + censored[2::3]}
    train = [p for p in pairs if p.name not in hold]
    air = np.mean([p.residual[p.phases["pre_contact"][1]] for p in train], axis=0)
    design, target = [], []
    for pair in train:
        features = pair_features(pair)
        # Exclude cap-terminal outliers from the fit. Their motion after a
        # safety event is outside the domain of a slow creep model.
        endpoints = [end for phase, (_, end) in pair.phases.items()
                     if phase != "pre_contact" and (end < len(features) - 1
                       or pair.summary["outcome"] not in ("cap", "unload_cap"))]
        if endpoints:
            weight = 1. / np.sqrt(len(endpoints))
            design.append(weight * features[endpoints])
            target.append(weight * (pair.residual[endpoints] - air))
    x = np.concatenate(design)
    y = np.concatenate(target)
    # Mild fixed shrinkage of the less-observed elastic and pull contributions.
    penalty = np.diag([.20, .05, .20, .20])
    coefficients = np.linalg.lstsq(np.vstack((x, penalty)),
                                   np.vstack((y, np.zeros((len(penalty), 3)))), rcond=None)[0]
    return air, coefficients, hold


def model_score(pairs, air, coefficients, hold):
    rows = []
    for pair in pairs:
        pre = pair.phases["pre_contact"][1]
        air_fraction = np.minimum(1., np.arange(len(pair.loaded)) / pre)
        prediction = air_fraction[:, None] * air + pair_features(pair) @ coefficients
        measured = np.linalg.norm(pair.residual, axis=1)
        modeled = np.linalg.norm(prediction, axis=1)
        phases = {phase: dict(measured_deg=measured[end], modeled_deg=modeled[end])
                  for phase, (_, end) in pair.phases.items()}
        peak = dict(measured_deg=float(max(measured[pair.loaded], default=0.)),
                    modeled_deg=float(max(modeled[pair.loaded], default=0.)))
        rows.append(dict(condition=pair.name, split="holdout" if pair.name in hold else "fit",
                         phases=phases, peak=peak, valid_unload=valid_unload(pair),
                         clear_withdrawal=pair.calls.get("withdraw", {}).get("termination") == "clear"))
    anchor = next(row for row in rows if row["condition"] == ANCHOR)
    holdout_finals = [row["phases"]["unload"] for row in rows
                      if row["split"] == "holdout" and row["valid_unload"]]
    gate = (all(abs(row["modeled_deg"] - row["measured_deg"]) <= .25 * row["measured_deg"]
                for row in [*anchor["phases"].values(), anchor["peak"]])
            and bool(holdout_finals)
            and all(abs(row["modeled_deg"] - row["measured_deg"]) <= .1 for row in holdout_finals))
    return rows, gate


def save_calibration(output):
    pairs, issues = load_pairs(ROOT / "fh_f2_formal")
    air, coefficients, holdout = fit_pairs(pairs)
    rows, gate = model_score(pairs, air, coefficients, holdout)
    write_csv(output / "phases.csv", list(phase_rows(pairs)))
    result = dict(gate_pass=gate, air_deg=air.tolist(), coefficients=coefficients.tolist(),
                  feature_order=["elastic", "shear_dose_s", "loaded_pull_mm", "initial_settling"],
                  pairs=rows, missing=issues)
    (output / "calibration.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result


if __name__ == "__main__":
    print("Calibration gate:", save_calibration(ROOT / "fh_f2_calib")["gate_pass"])
