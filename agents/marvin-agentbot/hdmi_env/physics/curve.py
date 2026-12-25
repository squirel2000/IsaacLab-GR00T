"""Measured force curves for the socket springs. A curve file replaces the assumed force_shape_* and peaks of config/connector.yaml.

File: CSV with the header depth_mm,in_n or depth_mm,in_n,out_n; lines starting with # are notes. in_n = force needed to push the plug in,
out_n = force needed to pull it out at this depth, both positive.
"""
import csv
from pathlib import Path

import numpy as np


def load_curve(path, full_depth: float, give: float | None = None, stretch: bool = False) -> dict:
    """Connector values for open_cell(connector=...).

    give = stiffness of arm and grip in N/mm when the file has the travel of the hand instead of the depth of the plug: depth = travel - force / give.
    stretch = scale the depth so that the last point is the full depth, for curves whose real depth is unknown.
    """
    rows = [r for r in Path(path).read_text().splitlines() if r.strip() and not r.startswith("#")]
    data = list(csv.DictReader(rows))
    depth, push = (np.array([float(r[k]) for r in data]) for k in ("depth_mm", "in_n"))
    pull = np.array([float(r["out_n"]) for r in data]) if "out_n" in data[0] else None
    if give:
        depth = depth - push / give
    if stretch:
        depth = depth * full_depth / depth[-1]
    if (np.diff(depth) <= 0).any() or depth[0] < 0 or (push < 0).any() or (pull is not None and (pull < 0).any()):
        raise ValueError(f"{path}: depth must rise and forces must not be negative")
    if depth[-1] < 0.9 * full_depth:
        raise ValueError(f"{path}: ends at {depth[-1]:.2f} mm, the socket is {full_depth} mm deep")
    out = dict(connector_state=1.0, insert_peak=float(push.max()), force_shape_depth=(depth / full_depth).tolist(), force_shape_ratio=(push / push.max()).tolist())
    if pull is not None:
        out |= dict(unplug_peak=float(pull.max()), force_shape_ratio_out=(pull / pull.max()).tolist())
    return out


def curve_error(depth, force, connector: dict, full_depth: float) -> float:
    """Largest gap between a simulated force over depth and the imported curve, as a share of its peak."""
    want = np.interp(depth, np.array(connector["force_shape_depth"]) * full_depth, connector["force_shape_ratio"]) * connector["insert_peak"]
    return float(np.abs(np.asarray(force) - want).max() / connector["insert_peak"])
