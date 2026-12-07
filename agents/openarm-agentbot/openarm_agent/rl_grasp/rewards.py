"""CPU reward and verifier arithmetic, sampled at RoboAPI call boundaries.

Thresholds mirror grasp_bench and grasp_verify. Kept here as numbers
so importing rewards never loads carb, Isaac, or the skill constants.
No contact penalty: the current scene has frame transformers and cameras,
but no fingertip or bottle/mat contact sensors. Proximity is not contact.
"""

import numpy as np
from scipy.spatial.transform import Rotation

IN_HAND_M = 0.003
UPRIGHT_MAX_TILT_DEG = 30.0
LIFTED_M = 0.03
MAX_DRIFT_M = 0.012
MAX_ROT_DRIFT_DEG = 10.0
HELD_MIN_RISE_M = 0.01
AXES = ("y", "x", "roll", "pitch", "yaw")
SUCCESS_WEIGHT = 10.0
IN_HAND_WEIGHT = 0.5
HEIGHT_WEIGHT = 0.1
STABILITY_WEIGHT = 0.02
LIFT_STABILITY_WEIGHT = 0.05
PUSH_WEIGHT = 0.1
RESIDUAL_L2_WEIGHT = 0.001
# R2: R1 held the mug tilted (median 3.6 -> 10.7 deg); penalty per TILT_REF_DEG of tilt at pick, in hand only.
TILT_REF_DEG = 10.0
# R2b: keep the base skill's mug-in-hand pose so the open-loop place skill still lands (R3-A: R2 grasps held the mug
# ~12 mm / ~5 deg off it and placed off-centre). Median position / mean rotation of R0's 61 passed grasp-bench
# picks (EEF frame, wxyz); penalty per 10 mm and per 10 deg of deviation at pick, in hand only, each capped at 2.
NOMINAL_IN_HAND_POS_M = (0.15742, -0.10606, 0.00392)
NOMINAL_IN_HAND_QUAT = (0.64791, -0.72644, 0.01418, 0.22868)
IN_HAND_REF_M, IN_HAND_REF_DEG = 0.010, 10.0


def relative_pose(hand_pos, hand_quat, mug_pos, mug_quat):
    """Batched or scalar object pose in EEF coordinates, wxyz throughout."""
    hand = Rotation.from_quat(np.asarray(hand_quat)[..., [1, 2, 3, 0]])
    mug = Rotation.from_quat(np.asarray(mug_quat)[..., [1, 2, 3, 0]])
    return hand.inv().apply(np.asarray(mug_pos) - hand_pos), (hand.inv() * mug).as_quat()[..., [3, 0, 1, 2]]


def tilt_deg(quat):
    z = Rotation.from_quat(np.asarray(quat)[..., [1, 2, 3, 0]]).apply([0, 0, 1])
    return np.rad2deg(np.arccos(np.clip(z[..., 2], -1, 1)))


def axis_metrics(reference, current, rise):
    pos0, quat0 = reference
    pos, quat = current
    r0 = Rotation.from_quat(np.asarray(quat0)[[1, 2, 3, 0]])
    r = Rotation.from_quat(np.asarray(quat)[[1, 2, 3, 0]])
    return {"drift_m": float(np.linalg.norm(pos - pos0)),
            "drift_deg": float(np.rad2deg((r0.inv() * r).magnitude())), "rise_m": float(rise)}


def in_hand_deviation(rel_pos, rel_quat):
    """(metres, degrees) of a mug-in-EEF pose from the base skill's nominal one."""
    pos = float(np.linalg.norm(np.asarray(rel_pos) - NOMINAL_IN_HAND_POS_M))
    q, q0 = np.asarray(rel_quat, float), np.asarray(NOMINAL_IN_HAND_QUAT)
    turn = Rotation.from_quat(q0[[1, 2, 3, 0]]).inv() * Rotation.from_quat(q[[1, 2, 3, 0]])
    return pos, float(np.rad2deg(turn.magnitude()))


def evaluate(pick_rise, pick_tilt, lift_rise, per_axis, pushed_m=0.0, close_in_hand=False, tilt_weight=0.0,
             grasp_rel=None, in_hand_weight=0.0):
    """Return strict success, p45 row fields, and one-shot shaping terms.

    Decisions use unrounded samples; JSON fields alone are rounded, like
    perturb_test. p45's `passed` excludes its separate `lifted` flag; strict
    RL success requires both. Missing axes never qualify as a completed test.
    """
    in_hand = bool(pick_rise >= IN_HAND_M and pick_tilt <= UPRIGHT_MAX_TILT_DEG)
    failed = next((axis for axis in AXES if axis in per_axis and
                   (per_axis[axis]["drift_m"] > MAX_DRIFT_M or
                    per_axis[axis]["drift_deg"] > MAX_ROT_DRIFT_DEG or
                    per_axis[axis]["rise_m"] < HELD_MIN_RISE_M)), None)
    passed = in_hand and len(per_axis) == len(AXES) and failed is None
    lifted = in_hand and lift_rise >= LIFTED_M
    success = bool(passed and lifted)
    row = {"in_hand": in_hand, "lifted": bool(lifted), "passed": bool(passed),
           "failed_axis": (failed if lifted else "lift") if in_hand else "lift",
           "mug_dz_m": float(pick_rise), "mug_tilt_deg": float(pick_tilt),
           "per_axis": {axis: {"drift_mm": round(1000 * v["drift_m"], 2),
                               "drift_deg": round(v["drift_deg"], 2), "rise_m": round(v["rise_m"], 4)}
                        for axis, v in per_axis.items()}}
    drift = sum(min(v["drift_m"] / MAX_DRIFT_M, 2.0) +
                min(v["drift_deg"] / MAX_ROT_DRIFT_DEG, 2.0) for v in per_axis.values()) / len(AXES)
    terms = {"success": SUCCESS_WEIGHT * success,
             "in_hand": IN_HAND_WEIGHT * (float(close_in_hand) + float(in_hand)) / 2,
             "height": HEIGHT_WEIGHT * np.clip(pick_rise / LIFTED_M, 0, 1),
             "stability": -STABILITY_WEIGHT * drift,
             "push": -PUSH_WEIGHT * min(pushed_m / 0.01, 2.0),
             "tilt": -tilt_weight * min(pick_tilt / TILT_REF_DEG, 2.0) if in_hand else 0.0,
             "in_hand_pose": 0.0}
    if in_hand and in_hand_weight and grasp_rel is not None:
        pos, deg = in_hand_deviation(*grasp_rel)
        terms["in_hand_pose"] = -in_hand_weight * (min(pos / IN_HAND_REF_M, 2.0) + min(deg / IN_HAND_REF_DEG, 2.0)) / 2
    return success, row, terms


def residual_penalty(residual, horizon):
    """Normalize per-step L2 by horizon so it cannot swamp sparse success."""
    return -RESIDUAL_L2_WEIGHT * np.mean(np.asarray(residual) ** 2, axis=-1) / horizon


def lift_stability_penalty(metrics, steps):
    """Small dense drift cost during the leave/lift, normalized by its length."""
    drift = min(metrics["drift_m"] / MAX_DRIFT_M, 2.0)
    turn = min(metrics["drift_deg"] / MAX_ROT_DRIFT_DEG, 2.0)
    return -LIFT_STABILITY_WEIGHT * (drift + turn) / max(steps, 1)
