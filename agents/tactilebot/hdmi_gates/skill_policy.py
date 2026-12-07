"""Pure geometry for the privileged S1(a) oracle. Angles are degrees."""
import numpy as np


def rotation(rotvec_deg):
    """Rodrigues rotation matrix, without simulator/scipy dependencies."""
    v = np.deg2rad(np.asarray(rotvec_deg, dtype=float))
    a = np.linalg.norm(v)
    if a < 1e-12:
        return np.eye(3)
    x, y, z = v / a
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def relative_tilt(axis_hole):
    """Minimal +z-to-plug-axis rotation projected on hole x/y, in degrees.

    Axis points toward hole +z (flip an antiparallel plug convention). Positive
    x rotation tilts the axis toward -y; positive y tilts it toward +x.
    """
    a = np.asarray(axis_hole, dtype=float)
    a = a / np.linalg.norm(a)
    if a[2] < 0:
        a = -a
    cross = np.array([-a[1], a[0]])
    s = np.linalg.norm(cross)
    return cross * (np.rad2deg(np.arctan2(s, a[2])) / s) if s > 1e-12 else np.zeros(2)


def tilt_correction(rel_tilt_deg_2d, gain, step_cap_deg):
    """Hole-frame rotation opposing relative_tilt; cap vector norm, not components."""
    if not np.isfinite(gain) or not 0 < gain <= 1 or not np.isfinite(step_cap_deg) or step_cap_deg <= 0:
        raise ValueError("need 0 < gain <= 1 and positive step cap")
    v = -gain * np.asarray(rel_tilt_deg_2d, dtype=float)
    if v.shape != (2,) or not np.all(np.isfinite(v)):
        raise ValueError("tilt must be a finite 2-vector")
    v *= min(1., step_cap_deg / max(np.linalg.norm(v), 1e-12))
    return np.r_[v, 0.]


def rotate_pose_about_point(position, orientation, pivot, rotvec_deg):
    """Left-compose a rigid rotation about pivot, all in the same frame.

    Use the commanded pose to retain the existing load deflection; substituting
    a measured pose would also command cancellation of that deflection.
    """
    d = rotation(rotvec_deg)
    pivot = np.asarray(pivot, dtype=float)
    return pivot + d @ (np.asarray(position) - pivot), d @ np.asarray(orientation)


def start_vectors(offset_mm, offset_dir_deg, tilt_deg, tilt_dir_deg):
    """Hole-frame translation [mm] and rotation [deg]; +tilt leans toward dir.

    (-sin(dir), cos(dir), 0) cross +z points toward (cos(dir), sin(dir), 0).
    These are rigid ARM motions; no nominal in-hand target is changed.
    """
    values = np.asarray([offset_mm, offset_dir_deg, tilt_deg, tilt_dir_deg], dtype=float)
    if not np.all(np.isfinite(values)) or offset_mm < 0 or tilt_deg < 0:
        raise ValueError("start magnitudes must be nonnegative and all values finite")
    a, b = np.deg2rad([offset_dir_deg, tilt_dir_deg])
    return (offset_mm * np.array([np.cos(a), np.sin(a), 0.]),
            tilt_deg * np.array([-np.sin(b), np.cos(b), 0.]))


def face_correction(offset_xy_mm, rel_tilt_deg):
    """One truth translation (norm cap 2 mm), then full tilt correction (1 deg)."""
    v = -np.asarray(offset_xy_mm, dtype=float)
    if v.shape != (2,) or not np.all(np.isfinite(v)):
        raise ValueError("offset must be a finite 2-vector")
    v *= min(1., 2. / max(np.linalg.norm(v), 1e-12))
    return np.r_[v, 0.], tilt_correction(rel_tilt_deg, gain=1., step_cap_deg=1.)


def setup_tip_reference(vertices_world, body_position, body_rotation):
    """Freeze the upright lowest-1-mm vertices as rigid body-frame points [m].

    Call once before setup motion; never reselect at subsequent tilted poses.
    """
    v = np.asarray(vertices_world, dtype=float)
    selected = v[v[:, 2] < v[:, 2].min() + .001]
    return (selected - np.asarray(body_position)) @ np.asarray(body_rotation)


def setup_tip_world(reference_body, body_position, body_rotation):
    """Track the frozen vertices' centroid using only the current rigid pose."""
    return np.asarray(body_position) + np.asarray(body_rotation) @ np.mean(reference_body, axis=0)


def setup_tip_translation(requested_xy_mm, measured_xy_mm):
    """Hole-frame XY correction [m] for a measured setup reference [mm]."""
    requested, measured = (np.asarray(v, dtype=float) for v in (requested_xy_mm, measured_xy_mm))
    if requested.shape != (2,) or measured.shape != (2,) or not np.all(np.isfinite([requested, measured])):
        raise ValueError("need finite requested and measured XY pairs")
    return np.r_[requested - measured, 0.] / 1000
