"""Analytic depth for a flat plate pressed on the taxel skin (reference for the simulated sensor)."""
import numpy as np


def expected_depth(points_m: np.ndarray, normals_in: np.ndarray, skin_h: float, plate_normal: np.ndarray,
                   plate_z0: float, max_dist: float) -> np.ndarray:
    """Depth the TacMap sensor reports for a plate occupying {x: x . plate_normal >= plate_z0}.

    Each ray starts on the skin (the shell point moved `skin_h` along the OUTWARD normal) and runs along the stored INWARD
    normal. A start point inside the plate sees the plate's inner face at distance (start . n_pl - z0) / (-dir . n_pl); no hit
    within `max_dist` reads 0 (it is not clipped), matching the official sensor.
    """
    n_pl = np.asarray(plate_normal, dtype=np.float64)
    n_pl = n_pl / np.linalg.norm(n_pl)
    d_in = np.asarray(normals_in, dtype=np.float64)
    start = np.asarray(points_m, dtype=np.float64) - skin_h * d_in           # outward = -inward
    height = start @ n_pl - plate_z0
    cos = -(d_in @ n_pl)
    dist = np.where((height > 0.0) & (cos > 1e-9), height / np.clip(cos, 1e-9, None), 0.0)
    return np.where(dist <= max_dist, dist, 0.0)
