"""Deployable M1-3 decisions. Pure functions; no simulator or diagnostic imports."""
import math
import numpy as np

# REPORT_A2: thumb gap separating cutoff .044483 rad (margin .026421).
THUMB_GAP_RAD = .0445
# REPORT_A2 G3-post: circle fraction cutoff .593437; use rounded .60.
UPRIGHT_CIRCLE_FRACTION = .60
# REPORT_A2: reference error <= .37 mm, live mat bias 17-33 mm;
# leave perception margin below the actual simulator's 16 mm xy condition.
RETRY_DIST_MM = 12.
PLACED_DIST_MM = 13.5
# REPORT_A2 upright z98 above table 75.4-76.0 mm (root near tabletop).
MUG_TOP_ROOT_M = .0757
DEFAULT_YAW_DEG = 0.


def holding(grasp_active, gap, lift_completed):
    return bool(lift_completed and grasp_active and gap is not None and math.isfinite(gap) and gap >= THUMB_GAP_RAD)


def upright(circle_fraction):
    return (bool(circle_fraction >= UPRIGHT_CIRCLE_FRACTION)
            if circle_fraction is not None and math.isfinite(circle_fraction) else None)


def status(mug_xy, reference_mat_xy, circle_fraction, grasp_active, gap, lift_completed):
    dist = None
    if mug_xy is not None and reference_mat_xy is not None:
        value = float(np.linalg.norm(np.asarray(mug_xy)[:2] - np.asarray(reference_mat_xy)[:2]) * 1000)
        if math.isfinite(value):
            dist = value
    up = upright(circle_fraction)
    held = holding(grasp_active, gap, lift_completed)
    opened = bool(not grasp_active and gap is not None and math.isfinite(gap) and gap < THUMB_GAP_RAD)
    return dict(mug_placed_est=bool(dist is not None and dist <= PLACED_DIST_MM and up is True and opened),
                upright_est=up, holding_est=held, dist_mm=dist)


def retry(state):
    return bool(state['dist_mm'] is not None and state['dist_mm'] > RETRY_DIST_MM
                and state['upright_est'] is True and not state['holding_est'])


def pose(xy, z_top, yaw_deg=None):
    yaw = math.radians(DEFAULT_YAW_DEG if yaw_deg is None else yaw_deg)
    return {'pos': np.r_[np.asarray(xy)[:2], z_top - MUG_TOP_ROOT_M],
            'quat': np.array([math.cos(yaw / 2), 0., 0., math.sin(yaw / 2)])}
