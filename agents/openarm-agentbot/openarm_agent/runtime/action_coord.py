"""EEF quaternion adjustment applied before env.step, mirrored from data_collect_agent.adjust_action_coord.

Kept here in numpy so it can be unit-tested without Isaac Sim.
"""

import numpy as np

# eef frame quaternion in world frame (same short-term fix as data_collect_agent.py)
LEFT_Q_IN_WORLD = (0.707, 0.0, -0.707, 0.0)
RIGHT_Q_IN_WORLD = (0.0, 0.707, 0.0, 0.707)


def quaternion_multiply(q_world_target, q_offset) -> np.ndarray:
    """q_result = q_world_target ⊗ q_offset (wxyz, active rotation)."""
    w1, x1, y1, z1 = q_world_target
    w2, x2, y2, z2 = q_offset
    return np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ])


def adjust_action_coord(action: np.ndarray) -> np.ndarray:
    """Return a copy of [left_eef(7), right_eef(7), hands(n)] with OpenArm eef quats re-framed."""
    adjusted = np.array(action, dtype=float, copy=True)
    adjusted[3:7] = quaternion_multiply(adjusted[3:7], LEFT_Q_IN_WORLD)
    adjusted[10:14] = quaternion_multiply(adjusted[10:14], RIGHT_Q_IN_WORLD)
    return adjusted
