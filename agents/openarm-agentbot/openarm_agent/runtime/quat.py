"""Quaternion order of the simulator this process drives — the one place in the package that knows it.

Isaac Lab 2.3.2 (gr00t_script snapshot a9d39203) packs quaternions WXYZ; Isaac Lab 3.0 packs XYZW. The order is read
from the loaded gr00t_script: its ``quat_wxyz_to_xyzw`` really converts in 2.3.2 and is an identity (kept only for
its call sites) in 3.0. Code that hard-codes ``[[1, 2, 3, 0]]`` or reads a quaternion as ``w, x, y, z`` is wrong on
one of the two; route every quaternion through ``to_rotation`` / ``from_rotation`` instead.

Isaac Lab 3.0 also changed the runtime USD->URDF converter behind Pink IK (left link7 frame +180 deg about X), so
``SIM_QUAT_ORDER == "xyzw"`` is also the switch for the 3.0 EEF offsets in ``action_coord``.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent import GR00T_SCRIPT_ROOT  # noqa: F401  (puts gr00t_script on sys.path)

if (GR00T_SCRIPT_ROOT / "utils/quaternion_utils.py").is_file():
    from utils.quaternion_utils import quat_wxyz_to_xyzw as _gr00t_wxyz_to_xyzw
else:  # Isaac Lab from f02a8534 on (3.0, XYZW): gr00t_script moved to asus_isaac; pure geometry still works here
    def _gr00t_wxyz_to_xyzw(q):
        return q

ORDERS = ("wxyz", "xyzw")


def detect_order(wxyz_to_xyzw=_gr00t_wxyz_to_xyzw) -> str:
    """'wxyz' if gr00t_script's converter moves w to the end (2.3.2), 'xyzw' if it is an identity (3.0)."""
    probe = np.asarray(wxyz_to_xyzw(np.array([1.0, 0.0, 0.0, 0.0])), dtype=float).reshape(-1)
    if np.allclose(probe, [0.0, 0.0, 0.0, 1.0]):
        return "wxyz"
    if np.allclose(probe, [1.0, 0.0, 0.0, 0.0]):
        return "xyzw"
    raise RuntimeError(f"gr00t_script quat_wxyz_to_xyzw([1,0,0,0]) = {probe}: unknown quaternion convention")


SIM_QUAT_ORDER = detect_order()


def _order(order):
    order = SIM_QUAT_ORDER if order is None else order
    if order not in ORDERS:
        raise ValueError(f"order must be one of {ORDERS}, got {order!r}")
    return order


def to_xyzw(q, order: str | None = None) -> np.ndarray:
    q = np.asarray(q, dtype=float)
    return q[..., [1, 2, 3, 0]] if _order(order) == "wxyz" else q.copy()


def from_xyzw(q_xyzw, order: str | None = None) -> np.ndarray:
    q = np.asarray(q_xyzw, dtype=float)
    return q[..., [3, 0, 1, 2]] if _order(order) == "wxyz" else q.copy()


def to_rotation(q, order: str | None = None) -> Rotation:
    """Simulator-order quaternion(s) -> scipy Rotation."""
    return Rotation.from_quat(to_xyzw(q, order))


def from_rotation(rotation: Rotation, order: str | None = None) -> np.ndarray:
    """scipy Rotation -> simulator-order quaternion(s)."""
    return from_xyzw(rotation.as_quat(), order)


def identity(order: str | None = None) -> np.ndarray:
    return from_xyzw([0.0, 0.0, 0.0, 1.0], order)


def multiply(q_a, q_b, order: str | None = None) -> np.ndarray:
    """Hamilton product q_a ⊗ q_b (apply q_b in q_a's frame), both in simulator order."""
    return from_rotation(to_rotation(q_a, order) * to_rotation(q_b, order), order)


def compose_rel_pose(frame_pos, frame_quat, xyz, rpy_deg, order: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """World pose from a frame pose and an offset in that frame (xyz m; scipy 'xyz' Euler angles in degrees).

    Same convention as gr00t_script's UnifiedPickPlaceSkill target (rel_pose in SKILLS).
    """
    frame = to_rotation(frame_quat, order)
    pos = np.asarray(frame_pos, dtype=float) + frame.apply(np.asarray(xyz, dtype=float))
    rot = frame * Rotation.from_euler("xyz", np.asarray(rpy_deg, dtype=float), degrees=True)
    return pos, from_rotation(rot, order)


def relative_pose(frame_pos, frame_quat, pos, quat, order: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Inverse of compose_rel_pose: (xyz in the frame, 'xyz' Euler degrees) of a world pose."""
    frame = to_rotation(frame_quat, order)
    xyz = frame.inv().apply(np.asarray(pos, dtype=float) - np.asarray(frame_pos, dtype=float))
    rpy = (frame.inv() * to_rotation(quat, order)).as_euler("xyz", degrees=True)
    return xyz, rpy


def tilt_deg(quat, order: str | None = None) -> float:
    """Angle between the body z axis and world z."""
    z = to_rotation(quat, order).apply([0.0, 0.0, 1.0])
    return float(np.degrees(np.arccos(np.clip(z[2], -1.0, 1.0))))


def yaw_deg(quat, order: str | None = None) -> float:
    return float(to_rotation(quat, order).as_euler("xyz", degrees=True)[2])


def angle_deg(q_a, q_b, order: str | None = None) -> float:
    """Rotation angle between two orientations."""
    return float(np.degrees((to_rotation(q_a, order) * to_rotation(q_b, order).inv()).magnitude()))
