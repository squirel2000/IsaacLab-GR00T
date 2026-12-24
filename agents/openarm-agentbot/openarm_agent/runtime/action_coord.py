"""EEF quaternion adjustment applied before env.step, mirrored from data_collect_agent.adjust_action_coord.

Kept here in numpy so it can be unit-tested without Isaac Sim. The offsets depend on the Isaac Lab generation
(see runtime/quat.py): 2.3.2 packs WXYZ and its Pink IK URDF had the old left link7 frame; 3.0 packs XYZW and its
converter turns the left link7 frame 180 deg about X, which the left offset absorbs (now equal to the right one).
"""

import numpy as np

from openarm_agent.runtime import quat

# eef frame quaternion in world frame, per simulator generation (same short-term fix as data_collect_agent.py)
EEF_OFFSETS = {
    # Isaac Lab 2.3.2 collector (snapshot a9d39203), WXYZ.
    "wxyz": {"left": (0.707, 0.0, -0.707, 0.0), "right": (0.0, 0.707, 0.0, 0.707)},
    # Isaac Lab 3.0 collector (1c38b4d data_collect_agent.py:372-373), XYZW.
    "xyzw": {"left": (0.707, 0.0, 0.707, 0.0), "right": (0.707, 0.0, 0.707, 0.0)},
}
LEFT_Q_IN_WORLD = EEF_OFFSETS[quat.SIM_QUAT_ORDER]["left"]
RIGHT_Q_IN_WORLD = EEF_OFFSETS[quat.SIM_QUAT_ORDER]["right"]


def quaternion_multiply(q_world_target, q_offset, order: str | None = None) -> np.ndarray:
    """q_result = q_world_target ⊗ q_offset (active rotation), quaternions in the simulator's order.

    Written out like the collector (no normalisation: the 0.707 offsets are slightly off unit length and the
    collector feeds the product to Pink IK as is).
    """
    order = quat.SIM_QUAT_ORDER if order is None else order
    if order == "wxyz":
        w1, x1, y1, z1 = q_world_target
        w2, x2, y2, z2 = q_offset
    else:
        x1, y1, z1, w1 = q_world_target
        x2, y2, z2, w2 = q_offset
    w = w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2
    x = w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2
    y = w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2
    z = w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2
    return np.array([w, x, y, z]) if order == "wxyz" else np.array([x, y, z, w])


def adjust_action_coord(action: np.ndarray, order: str | None = None) -> np.ndarray:
    """Return a copy of [left_eef(7), right_eef(7), hands(n)] with OpenArm eef quats re-framed."""
    order = quat.SIM_QUAT_ORDER if order is None else order
    offsets = EEF_OFFSETS[order]
    adjusted = np.array(action, dtype=float, copy=True)
    adjusted[3:7] = quaternion_multiply(adjusted[3:7], offsets["left"], order)
    adjusted[10:14] = quaternion_multiply(adjusted[10:14], offsets["right"], order)
    return adjusted
