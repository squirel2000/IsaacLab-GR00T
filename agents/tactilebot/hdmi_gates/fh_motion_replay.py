"""Matched hand-command playback and step-aligned SO(3) residuals."""

import numpy as np
from scipy.spatial.transform import Rotation

LIFT_MM = 16.
CLEARANCE_MM = 2.


def replay_commands(motion, normal, advance):
    """Send lifted absolute world EE targets with their original tick counts."""
    normal = np.asarray(normal, dtype=float)
    if normal.shape != (3,) or not np.isclose(np.linalg.norm(normal), 1.):
        raise ValueError("invalid socket normal")
    commands = motion["commands"]
    if not commands:
        raise ValueError("empty hand motion")
    offset = commands[0]["step"]
    lift = np.r_[normal * LIFT_MM / 1000., np.zeros(4)]
    for command in commands:
        steps = command["steps"]
        if command["step"] != offset or not isinstance(steps, int) or steps <= 0:
            raise ValueError(f"hand motion has an invalid segment at step {offset}")
        end = np.asarray(command["hand_end_m_wxyz"], dtype=float)
        if end.shape != (7,) or not np.isfinite(end).all() or not np.isclose(np.linalg.norm(end[3:]), 1.):
            raise ValueError(f"invalid hand pose at step {offset}")
        advance(end + lift, steps, command["phase"])
        offset += steps
    return offset - commands[0]["step"]


def check_clearance(clearance_mm, external_n):
    if not np.isfinite(clearance_mm) or clearance_mm < CLEARANCE_MM:
        raise ValueError(f"replay clearance {clearance_mm:.3f} mm below {CLEARANCE_MM:g} mm")
    if not np.isfinite(external_n) or external_n != 0.:
        raise ValueError(f"replay external plug contact {external_n:.6g} N")


def rotation_residuals(run, air, contact_mask):
    """Subtract episode-relative SO(3) changes at identical physics offsets."""
    run, air, contact_mask = np.asarray(run), np.asarray(air), np.asarray(contact_mask, dtype=bool)
    if (run.shape != air.shape or run.ndim != 2 or run.shape[1] != 3
            or len(run) < 2 or contact_mask.shape != (len(run),)):
        raise ValueError("rotation traces do not share the same physics offsets")
    raw, control = Rotation.from_rotvec(run, degrees=True), Rotation.from_rotvec(air, degrees=True)
    raw, control = raw[0].inv() * raw, control[0].inv() * control
    angles = np.rad2deg((control.inv() * raw).magnitude())
    return float(angles[-1]), float(angles[contact_mask].max()) if contact_mask.any() else None
