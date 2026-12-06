"""Grasp verifiers (Phase 4, borrowed from DexAgent's grasp verifiers).

A pick that lifted the mug 2 cm can still be a weak grasp: in P3.4 one mug tipped while being placed (seed 7) and
two picks lifted it barely (seeds 5, 9). After a pick, the hand lifts a little more and is perturbed; the grasp
passes when the mug followed the hand (its pose relative to the hand changed little) and is still held.
Only robot-side signals are used (hand pose from joint encoders, mug pose from perception or the simulator).

lift_and_shake (P4): sideways (y) shake only, used inside the P4 recovery runs.
perturb_test (P4b): the skill-stage robustness test of a grasp pose. Translations along y and x, then small
rotations (roll, pitch, yaw about world axes through the hand), each +-amplitude and back. It reports the drift
of the mug in the hand frame per axis, so a failing grasp shows which perturbation it cannot hold (the mug's
handle makes the grasp direction-dependent, P4.3). Recovery skills do not run it: they reuse a grasp that passed.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent.runtime.robo_api import quat_wxyz_to_xyzw, tilt_deg

SHAKE_LIFT_M = 0.03
SHAKE_AMP_M = 0.03
SHAKE_CYCLES = 2
SHAKE_SEGMENT_STEPS = 20  # per shake stroke: ~0.67 s at 30 Hz control, faster than a skill move (75 steps)
MAX_DRIFT_M = 0.012
MAX_TILT_DEG = 15.0
MIN_RISE_M = 0.03

PERTURB_LIFT_M = 0.05  # clear of the table and the mat for +-10 deg pitch/roll of the hand
PERTURB_AMP_M = 0.03
PERTURB_AMP_DEG = 10.0
PERTURB_AXES = ("y", "x", "roll", "pitch", "yaw")
MAX_ROT_DRIFT_DEG = 10.0
HELD_MIN_RISE_M = 0.01


def _quat(rot: Rotation) -> np.ndarray:
    x, y, z, w = rot.as_quat()
    return np.array([w, x, y, z])


def _rot(quat_wxyz) -> Rotation:
    return Rotation.from_quat(quat_wxyz_to_xyzw(np.asarray(quat_wxyz, float)))


def relative_pose(hand_pos, hand_quat, obj_pos, obj_quat) -> tuple[np.ndarray, Rotation]:
    """Object pose in the hand frame."""
    r_hand = _rot(hand_quat)
    return r_hand.inv().apply(np.asarray(obj_pos, float) - np.asarray(hand_pos, float)), r_hand.inv() * _rot(obj_quat)


def perturbed_target(base_pos, base_quat, axis: str, amount: float) -> dict:
    """Hand target moved by `amount` (m for x/y/z, deg for roll/pitch/yaw about world axes through the hand)."""
    pos, quat = np.asarray(base_pos, float).copy(), np.asarray(base_quat, float)
    if axis in ("x", "y", "z"):
        pos["xyz".index(axis)] += amount
        return {"pos": pos, "quat": quat}
    world_axis = {"roll": "x", "pitch": "y", "yaw": "z"}[axis]
    return {"pos": pos, "quat": _quat(Rotation.from_euler(world_axis, amount, degrees=True) * _rot(quat))}


def lift_and_shake(api, side: str = "left", obj: str = "mug", lift_m: float = SHAKE_LIFT_M,
                   amp_m: float = SHAKE_AMP_M, cycles: int = SHAKE_CYCLES) -> dict:
    """Lift the held object by lift_m, shake it +-amp_m sideways (y) `cycles` times, return to the lifted pose.

    Returns passed, the drift of the object relative to the hand (m), its tilt (deg) and rise above its start (m).
    """
    def offset():
        data = api._obs_data()
        return np.asarray(data[f"{obj}_pos"], float) - np.asarray(data[f"{side}_eef_pos"], float)

    before = offset()
    pose = api.hand_pose(side)
    base = np.asarray(pose["measured_pos"], float) + [0.0, 0.0, lift_m]
    quat = np.asarray(pose["measured_quat"], float)
    api.move_hand(side, {"pos": base, "quat": quat})
    player = api.player
    saved = player.steps_per_movement_segment
    player.steps_per_movement_segment = SHAKE_SEGMENT_STEPS
    try:
        for _ in range(cycles):
            for sign in (1.0, -1.0):
                api.move_hand(side, {"pos": base + [0.0, sign * amp_m, 0.0], "quat": quat})
        api.move_hand(side, {"pos": base, "quat": quat})
    finally:
        player.steps_per_movement_segment = saved
    check = api.check_quiet()
    drift = float(np.linalg.norm(offset() - before))
    tilt = tilt_deg(api._obs_data()[f"{obj}_quat"])
    rise = float(check[f"{obj}_dz_m"])
    passed = drift <= MAX_DRIFT_M and tilt <= MAX_TILT_DEG and rise >= MIN_RISE_M
    result = {"passed": passed, "drift_m": drift, "tilt_deg": tilt, "rise_m": rise}
    api.log.call("lift_and_shake", {"side": side, "obj": obj, "lift_m": lift_m, "amp_m": amp_m, "cycles": cycles},
                 result, 0.0)
    return result


def perturb_test(api, side: str = "left", obj: str = "mug", axes=PERTURB_AXES, lift_m: float = PERTURB_LIFT_M,
                 amp_m: float = PERTURB_AMP_M, amp_deg: float = PERTURB_AMP_DEG,
                 segment_steps: int = SHAKE_SEGMENT_STEPS) -> dict:
    """6-DoF robustness test of a held grasp: lift by lift_m, then per axis go +amp, -amp and back to the base pose.

    After each axis the mug's pose in the hand frame is compared with the one before the test. Stops at the first
    axis that drops the mug. Returns passed, per-axis drift (mm, deg), the worst drift and the first failing axis.
    """
    def rel():
        data = api._obs_data()
        return relative_pose(data[f"{side}_eef_pos"], data[f"{side}_eef_quat"], data[f"{obj}_pos"], data[f"{obj}_quat"])

    pos0, rot0 = rel()
    pose = api.hand_pose(side)
    base = np.asarray(pose["measured_pos"], float) + [0.0, 0.0, lift_m]
    quat = np.asarray(pose["measured_quat"], float)
    api.move_hand(side, {"pos": base, "quat": quat})
    lift_rise = float(api.check_quiet()[f"{obj}_dz_m"])
    player = api.player
    saved = player.steps_per_movement_segment
    player.steps_per_movement_segment = segment_steps
    per_axis, failed_axis = {}, None
    try:
        for axis in axes:
            amp = amp_m if axis in ("x", "y", "z") else amp_deg
            for amount in (amp, -amp, 0.0):
                api.move_hand(side, perturbed_target(base, quat, axis, amount))
            pos, rot = rel()
            rise = float(api.check_quiet()[f"{obj}_dz_m"])
            drift_mm = 1000.0 * float(np.linalg.norm(pos - pos0))
            drift_deg = float(np.degrees((rot0.inv() * rot).magnitude()))
            per_axis[axis] = {"drift_mm": round(drift_mm, 2), "drift_deg": round(drift_deg, 2), "rise_m": round(rise, 4)}
            if failed_axis is None and (drift_mm > 1000.0 * MAX_DRIFT_M or drift_deg > MAX_ROT_DRIFT_DEG
                                        or rise < HELD_MIN_RISE_M):
                failed_axis = axis
            if rise < HELD_MIN_RISE_M:  # dropped: the remaining axes say nothing
                break
    finally:
        player.steps_per_movement_segment = saved
    worst_mm = max((a["drift_mm"] for a in per_axis.values()), default=0.0)
    worst_deg = max((a["drift_deg"] for a in per_axis.values()), default=0.0)
    result = {"passed": failed_axis is None, "failed_axis": failed_axis, "per_axis": per_axis,
              "drift_mm": worst_mm, "drift_deg": worst_deg, "lift_rise_m": lift_rise,
              "rise_m": float(api.check_quiet()[f"{obj}_dz_m"])}
    api.log.call("perturb_test", {"side": side, "obj": obj, "axes": list(axes), "lift_m": lift_m, "amp_m": amp_m,
                                  "amp_deg": amp_deg}, result, 0.0)
    return result
