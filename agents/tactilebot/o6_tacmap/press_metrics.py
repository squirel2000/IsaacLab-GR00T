"""Depth-map statistics and acceptance checks for the press test (pure numpy)."""
import numpy as np

EPS_M = 1e-6          # depth below this counts as "no contact"
AREA_EPS_M = 1e-4     # a pixel is part of the contact patch above 0.1 mm


def depth_stats(depth_m: np.ndarray, d_max: float = 0.015) -> dict:
    d = np.clip(np.nan_to_num(np.asarray(depth_m, dtype=np.float64)), 0.0, d_max)
    mask = d > AREA_EPS_M
    area = int(mask.sum())
    if area:
        rows, cols = np.nonzero(mask)
        weights = d[mask]
        centroid = (float((rows * weights).sum() / weights.sum()), float((cols * weights).sum() / weights.sum()))
    else:
        centroid = None
    return {"peak_m": float(d.max()), "nonzero_frac": float((d > EPS_M).mean()), "area_px": area, "centroid_rc": centroid}


def check_zero(stats: dict, max_frac: float = 1e-3) -> bool:
    return stats["nonzero_frac"] < max_frac


def check_peak(stats: dict, delta_m: float, d_max: float = 0.015, tol_m: float = 1e-3) -> bool:
    expected = min(float(delta_m), d_max)
    return abs(stats["peak_m"] - expected) <= tol_m


def is_non_decreasing(seq) -> bool:
    values = list(seq)
    return all(b >= a for a, b in zip(values, values[1:]))


def expected_depth(points_m: np.ndarray, normals_in: np.ndarray, n_out: np.ndarray, ref: float, delta: float,
                   d_max: float = 0.015) -> np.ndarray:
    """Analytic TacMap depth for a flat plate whose inner face is `delta` inside the outermost pad point.

    The sensor casts each ray from its surface point along the stored (inward) normal and reports the distance to the
    plate face, so depth = penetration / cos(theta) for tilted points, and 0 (no hit, not clipped) when that distance
    exceeds the sensor's max distance. Verified against the simulated sensor to < 0.01 mm for delta <= 6 mm.
    """
    n_out = np.asarray(n_out, dtype=np.float64)
    s = np.asarray(points_m, dtype=np.float64) @ n_out
    cos = np.clip((-np.asarray(normals_in, dtype=np.float64)) @ n_out, 1e-6, None)
    pen = np.clip(s - (ref - float(delta)), 0.0, None)
    dist = np.where(pen > 0.0, pen / cos, 0.0)
    return np.where(dist <= d_max, dist, 0.0)
