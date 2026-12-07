"""Score saved F2 formal insertion/replay pairs without starting the simulator."""

import argparse
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

import numpy as np
from scipy.spatial.transform import Rotation

if __package__:
    from .fh_motion_replay import check_clearance, rotation_residuals
else:
    from fh_motion_replay import check_clearance, rotation_residuals


ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill/fh_f2_formal"
EXPECTED = 18


def read_json(path):
    return json.loads(path.read_text())


def read_ledger(path):
    # The launcher rewrites this file in place after each pair.
    for attempt in range(4):
        try:
            return read_json(path)
        except FileNotFoundError:
            return []
        except json.JSONDecodeError:
            if attempt == 3:
                raise
            sleep(.05)


def command_offsets(motion):
    commands = motion["commands"]
    if not commands:
        raise ValueError("no recorded commands")
    origin = commands[0]["step"]
    end = origin
    phase_ends = {}
    for command in commands:
        if command["step"] != end or not isinstance(command["steps"], int) or command["steps"] <= 0:
            raise ValueError(f"invalid motion segment at step {end}")
        end += command["steps"]
        phase_ends[command["phase"]] = end - origin
    return origin, end - origin, phase_ends


def frame_calibration(root):
    """Read the F2b calibration for the stock slot orientation and optical mount."""
    try:
        capture = root.parent / "fh_f2b"
        registration = read_json(capture / "first_registration.json")
        labels = read_json(capture / "capture" / registration["frame"] / "labels.json")
        pitch = read_json(capture / "geometry_summary_a3.json")["selected"][0]["pitch_deg"]
    except FileNotFoundError:
        return None
    if not registration["passed"]:
        return None
    camera = Rotation.from_quat(registration["mount"]["camera_in_hand_wxyz"][3:], scalar_first=True)
    opening = Rotation.from_quat(labels["truth_opening_world_m_wxyz"][3:], scalar_first=True)
    return float(pitch), camera, opening


def accepted_frames(directory, vision, origin, inhand, command, calibration):
    # A normal accepted observation uses its last two frames. A closer
    # verification uses one new frame against the previously accepted reference.
    frames = iter(frame for frame in vision["frames"] if frame["label"] != "coarse")
    if calibration is not None:
        pitch, camera_in_hand, opening = calibration
        pitch_flag = "--wrist-cam-pitch-deg"
        if pitch_flag not in command or float(command[command.index(pitch_flag) + 1]) != pitch:
            calibration = None
    accepted = []
    for call in vision["calls"]:
        if call["name"] != "observe":
            continue
        group = [next(frames) for _ in range(call["params"]["frames"])]
        if call["termination"] != "accepted":
            continue
        for frame in group[-2:]:
            estimated = frame["relative"]
            row = dict(label=frame["label"], step=frame["step"], estimate=estimated,
                       truth_yaw_deg=None, yaw_error_deg=None, xyz_error_mm=None)
            if calibration is not None:
                with np.load(directory / f"{frame['label']}_wrist.npz") as wrist:
                    camera_world = Rotation.from_matrix(wrist["camera_to_world"][:3, :3])
                tick = frame["step"] - origin
                if not 0 <= tick < len(inhand):
                    raise ValueError(f"vision frame {frame['label']} is outside the rotation trace")
                plug_in_hand = Rotation.from_rotvec(inhand[tick], degrees=True)
                relative = (opening.inv() * camera_world * camera_in_hand.inv() * plug_in_hand).as_matrix()
                yaw = float(np.rad2deg(np.arctan2(relative[1, 0], relative[0, 0])))
                row.update(truth_yaw_deg=yaw, yaw_error_deg=(estimated[2] - yaw + 180.) % 360. - 180.)
            accepted.append(row)
    return accepted


def score_pair(record, calibration):
    run, control = record["summary"], record["control"]["summary"]
    directory = Path(run["artifact"])
    motion = read_json(directory / "motion.json")
    vision = read_json(directory / "vision.json")
    origin, ticks, phase_ends = command_offsets(motion)
    with np.load(directory / "rotation.npz") as trace:
        inhand, contact = trace["inhand_deg"], trace["contact"]
    if inhand.shape != (ticks + 1, 3) or contact.shape != (ticks + 1,):
        raise ValueError("insertion trace length differs from motion ticks plus baseline")

    def reported(name, termination):
        return next((call for call in vision["calls"]
                     if call["name"] == name and call["termination"] == termination), None)

    dt = motion["dt_s"]
    unload = reported("unload", "unloaded")
    unload_tick = phase_ends["fh_unload"] if unload and unload["params"]["hold_s"] >= .5 else None
    withdraw_tick = phase_ends["fh_withdraw_hold"] if reported("withdraw", "clear") else None
    s7 = reported("seat_check", "seated") is not None
    truth = run["truth_seated"]
    runtime = record["launch"]["runtime_s"]
    frames = accepted_frames(directory, vision, origin, inhand, record["launch"]["command"], calibration)
    row = dict(condition=record["condition"], outcome=run["outcome"], truth_seated=truth,
               min_tip_depth_mm=run["truth_depth_mm"], s7_seated=s7, s7_truth_agreement=s7 == truth,
               entry_peak_n=run["peak_entry_n"], in_hole_peak_n=run["peak_in_hole_n"],
               withdrawal_peak_n=run["peak_withdraw_n"] if "fh_withdraw" in phase_ends else None,
               ticks=ticks, simulation_s=ticks * dt, insertion_wall_s=runtime,
               origin_step=origin, unload_end_tick=unload_tick, withdrawal_end_tick=withdraw_tick,
               unload_hold_s=unload["params"]["hold_s"] if unload else None,
               r13_final_deg=None, withdrawal_final_deg=None, loaded_peak_deg=None,
               replay_outcome=control["outcome"], accepted_frames=frames)
    if control["outcome"] != "clear":
        row["rotation_issue"] = control.get("reason", "replay failed")
        return row

    check_clearance(control["min_clearance_mm"], control["peak_external_contact_n"])
    row.update(replay_min_clearance_mm=control["min_clearance_mm"],
               replay_peak_external_contact_n=control["peak_external_contact_n"])
    if control["ticks"] != ticks or control["seed"] != motion["seed"] or motion["setup"] != run["setup"]:
        raise ValueError("insertion and replay metadata differ")
    with np.load(Path(control["artifact"]) / "rotation.npz") as trace:
        air = trace["inhand_deg"]
    _, row["loaded_peak_deg"] = rotation_residuals(inhand, air, contact)
    for field, tick in (("r13_final_deg", unload_tick), ("withdrawal_final_deg", withdraw_tick)):
        if tick is not None:
            prefix = slice(tick + 1)  # Offset zero is the post-pickup baseline.
            row[field], _ = rotation_residuals(inhand[prefix], air[prefix], contact[prefix])

    if "fh_withdraw" in phase_ends and unload_tick is not None:
        end = phase_ends["fh_withdraw"]
        row["withdrawal_motion_s"] = (end - unload_tick) * dt
        row["withdrawal_loaded_ticks"] = int(np.count_nonzero(contact[unload_tick + 1:end + 1]))
        row["withdrawal_motion_ticks"] = end - unload_tick
        pull = [cmd for cmd in motion["commands"] if cmd["phase"] == "fh_withdraw"]
        displacement = np.subtract(pull[-1]["hand_end_m_wxyz"][:3], pull[0]["hand_start_m_wxyz"][:3])
        row["withdrawal_command_displacement_mm"] = float(np.linalg.norm(displacement) * 1000.)
    return row


def gate_counts(rows):
    def count(field, threshold, inclusive=False):
        values = [row[field] for row in rows if row[field] is not None]
        passed = sum(v <= threshold if inclusive else v < threshold for v in values)
        return dict(pass_count=passed, fail_count=len(values) - passed, unknown=len(rows) - len(values))

    return dict(seating=dict(seated=sum(row["truth_seated"] for row in rows), target=16),
                rim=count("entry_peak_n", 3., inclusive=True),
                in_hole=count("in_hole_peak_n", 5., inclusive=True),
                r13=count("r13_final_deg", .3), loaded_peak=count("loaded_peak_deg", 1.))


def table(rows):
    def number(x, digits=3):
        return "n/a" if x is None else f"{x:.{digits}f}"

    headers = ("Condition", "Truth", "Depth mm", "Rim N", "Hole N", "Pull N", "R13 °",
               "Out °", "Peak °", "S7 agrees", "Max abs. vision yaw error °", "Sim s", "Run wall s", "Outcome")
    yield "| " + " | ".join(headers) + " |"
    yield "| " + " | ".join("---" for _ in headers) + " |"
    for row in rows:
        yaw_errors = [abs(f["yaw_error_deg"]) for f in row["accepted_frames"] if f["yaw_error_deg"] is not None]
        values = [row["condition"], "yes" if row["truth_seated"] else "no",
                  *(number(row[key]) for key in ("min_tip_depth_mm", "entry_peak_n", "in_hole_peak_n",
                                                 "withdrawal_peak_n", "r13_final_deg",
                                                 "withdrawal_final_deg", "loaded_peak_deg")),
                  "yes" if row["s7_truth_agreement"] else "no",
                  number(max(yaw_errors, default=None)), number(row["simulation_s"], 2),
                  number(row["insertion_wall_s"], 1), row["outcome"]]
        yield "| " + " | ".join(values) + " |"


def atomic_write(path, content):
    handle = NamedTemporaryFile(mode="w", dir=path.parent, prefix=f".{path.name}.",
                                encoding="utf-8", delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="F2 formal batch output directory")
    root = parser.parse_args().root.resolve()
    records = read_ledger(root / "fh_f1_launches.json")
    calibration = frame_calibration(root)
    rows, issues = [], {}
    for name, record in {record["condition"]: record for record in records}.items():
        try:
            control = record.get("control", {})
            if "summary" not in control:
                raise ValueError(control.get("reason", "pair is incomplete"))
            rows.append(score_pair(record, calibration))
        except (KeyError, IndexError, StopIteration, ValueError, OSError) as error:
            issues[name] = str(error) or type(error).__name__

    gates = gate_counts(rows)
    report = [f"# F2 formal scores ({len(rows)}/{EXPECTED} pairs)", "",
              f"Truth seating {gates['seating']['seated']}/{EXPECTED} (target ≥16). "
              f"Batch coverage {'complete' if len(rows) == EXPECTED else 'partial'}.", ""]
    for name, label in (("rim", "Rim ≤3 N"), ("in_hole", "In-hole ≤5 N"),
                        ("r13", "R13 at unload hold end <0.3° (sim gate, 2026-11-25)"), ("loaded_peak", "Loaded peak <1.0°")):
        counts = gates[name]
        report.append(f"- {label} — {counts['pass_count']} pass, {counts['fail_count']} fail, "
                      f"{counts['unknown']} n/a among scored pairs.")
    report.extend(["", *table(rows), "",
                   "Pull is peak total tared load in withdrawal and its clear hold. "
                   "Vision XYZ truth is unavailable in compact traces. "
                   "Yaw uses the F2b optical mount and stock opening attitude."])
    if issues:
        report.append(f"{len(issues)} ledger condition(s) could not be scored. See score.json.")
    result = dict(expected_pairs=EXPECTED, scored_pairs=len(rows), gates=gates, conditions=rows,
                  issues=issues, vision_xyz_truth_available=False)
    atomic_write(root / "score.json", json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n")
    atomic_write(root / "score.md", "\n".join(report) + "\n")
    print("\n".join(table(rows)))


if __name__ == "__main__":
    main()
