"""Numpy residuals in the unadjusted, environment-origin EEF action frame.

O6 FINGER_PATTERNS goes from open=0 to mug_grasp=+0.89 for all four
MCP pitches and +0.26 for thumb CMC pitch. Positive is therefore closure.
Thumb yaw stays at its base value. build_hand_joint_positions follows the
Pink hand_joint_names order; resolve names rather than assuming left comes
first. Actual Pink order is index, middle, pinky, ring, thumb pitch,
thumb yaw for L_, then R_; the existing fakes swap ring and pinky.
"""

import numpy as np
from scipy.spatial.transform import Rotation

RESIDUAL_BOUNDS = np.array([0.02] * 3 + [np.deg2rad(10.0)] * 3 + [0.2, 0.2])
LEFT_CLOSURE_JOINTS = tuple(f"L_{finger}_mcp_pitch" for finger in ("index", "middle", "ring", "pinky"))
LEFT_THUMB_JOINT = "L_thumb_cmc_pitch"
DEFAULT_HAND_JOINT_NAMES = tuple(
    f"{side}_{joint}" for side in ("L", "R") for joint in (
        "index_mcp_pitch", "middle_mcp_pitch", "pinky_mcp_pitch", "ring_mcp_pitch",
        "thumb_cmc_pitch", "thumb_cmc_yaw"))


def alpha_schedule(iteration: int, ramp_iters: int) -> float:
    """Zero at iteration zero, one at ramp_iters; a zero ramp means full scale."""
    if iteration < 0 or ramp_iters < 0:
        raise ValueError("iteration and ramp_iters must be nonnegative")
    return 1.0 if ramp_iters == 0 else min(iteration / ramp_iters, 1.0)


def promote_perturbation(promoted, success_history, iteration, alpha, force_at, threshold=0.8, window=10):
    """Perturbation curriculum: small amplitude until the last `window` iterations average above `threshold`
    at full alpha, and never later than `force_at` so the final checkpoints train at full amplitude."""
    if promoted or iteration >= force_at:
        return True
    recent = success_history[-window:]
    return alpha >= 1 and len(recent) == window and sum(recent) / window > threshold


def apply_residual(base_unadjusted, residual, alpha, hand_joint_names=DEFAULT_HAND_JOINT_NAMES):
    """Return [N,D] actions; residual has 8 normalized components per env.

    Each rotation-vector component is bounded by 10 degrees, as specified;
    its vector norm can reach sqrt(3)*10 degrees. Composition is on the left
    so the rotation axes belong to the world, not the moving hand.
    """
    base = np.asarray(base_unadjusted, dtype=float)
    residual = np.asarray(residual, dtype=float)
    if base.ndim != 2 or base.shape[1] != 14 + len(hand_joint_names):
        raise ValueError("base must be [N,14 + len(hand_joint_names)]")
    if residual.shape != (len(base), 8):
        raise ValueError("residual must be [N,8]")
    if not np.isfinite(residual).all() or not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("finite residual and alpha in [0,1] required")
    indices = [14 + list(hand_joint_names).index(name) for name in LEFT_CLOSURE_JOINTS + (LEFT_THUMB_JOINT,)]
    delta = alpha * RESIDUAL_BOUNDS * np.clip(residual, -1, 1)
    out = base.copy()
    out[:, :3] += delta[:, :3]
    # Preserve exact bits for the R0 identity (including non-unit base quats).
    active = np.any(delta[:, 3:6] != 0, axis=1)
    if active.any():
        rot = Rotation.from_rotvec(delta[active, 3:6]) * Rotation.from_quat(base[active, 3:7][:, [1, 2, 3, 0]])
        out[active, 3:7] = rot.as_quat()[:, [3, 0, 1, 2]]
    out[:, indices[:4]] += delta[:, 6:7]
    out[:, indices[4]] += delta[:, 7]
    return out
