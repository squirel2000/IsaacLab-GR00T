"""Taxel layout on a parametric fingertip (cylinder + hemisphere), in the fingertip link frame (metres)."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class FingertipShape:
    radius: float
    straight_length: float
    axis: tuple
    pad_dir: tuple
    base: tuple


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def keep_mask(rows: int = 8, cols: int = 8, cut: int = 2) -> np.ndarray:
    """Keep a cell if its Manhattan distance to the nearest grid corner is >= cut (8x8, cut=2 -> 52 cells)."""
    ii, jj = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    d = np.minimum(ii, rows - 1 - ii) + np.minimum(jj, cols - 1 - jj)
    return d >= cut


def tip_surface(shape: FingertipShape, rows: int = 8, cols: int = 8, theta_span_deg: float = 60.0,
                s_start_frac: float = 0.2):
    """Return (points[rows,cols,3], normals_out[rows,cols,3]); rows run along the finger, columns across the pad."""
    axis = _unit(shape.axis)
    pad = np.asarray(shape.pad_dir, dtype=np.float64)
    pad = _unit(pad - (pad @ axis) * axis)
    lat = np.cross(axis, pad)
    base = np.asarray(shape.base, dtype=np.float64)
    r, lc = float(shape.radius), float(shape.straight_length)
    arc = 0.5 * np.pi * r
    total = lc + arc
    s_vals = np.linspace(s_start_frac * lc, total - 0.05 * arc, rows)
    thetas = np.deg2rad(np.linspace(-theta_span_deg, theta_span_deg, cols))
    pts = np.zeros((rows, cols, 3))
    nrm = np.zeros((rows, cols, 3))
    for i, s in enumerate(s_vals):
        for j, th in enumerate(thetas):
            d = np.cos(th) * pad + np.sin(th) * lat
            if s <= lc:
                pts[i, j] = base + axis * s + r * d
                nrm[i, j] = d
            else:
                phi = (s - lc) / r
                centre = base + axis * lc
                n = np.cos(phi) * d + np.sin(phi) * axis
                pts[i, j] = centre + r * n
                nrm[i, j] = n
    return pts, nrm


def pad_coords(points_m: np.ndarray, shape: FingertipShape) -> np.ndarray:
    """2-D taxel coordinates [rows, cols, 2] for the centre of pressure: x = distance along the finger axis from the base,
    y = arc length around the finger measured from the pad direction (the mean normal of the wrapped grid is the axis, so a
    projection on the mean-normal plane would collapse the rows)."""
    axis = _unit(shape.axis)
    pad = np.asarray(shape.pad_dir, dtype=np.float64)
    pad = _unit(pad - (pad @ axis) * axis)
    lat = np.cross(axis, pad)
    rel = np.asarray(points_m, dtype=np.float64) - np.asarray(shape.base, dtype=np.float64)
    along = rel @ axis
    radial = rel - along[..., None] * axis
    theta = np.arctan2(radial @ lat, radial @ pad)
    return np.stack([along, theta * float(shape.radius)], axis=-1)


def to_official_npy(points_m: np.ndarray, normals_out: np.ndarray, native: int = 72, step: int = 9):
    """Official TacMap npy convention: millimetres, INWARD normals, [native,native,3]; the sensor reads [::step, ::step]."""
    rows, cols = points_m.shape[:2]
    if native % step != 0 or native // step != rows or rows != cols:
        raise ValueError(f"native={native} / step={step} must equal the taxel grid size {rows}x{cols}")
    block = native // rows
    p = np.repeat(np.repeat(points_m * 1000.0, block, axis=0), block, axis=1).astype(np.float32)
    n = np.repeat(np.repeat(-normals_out, block, axis=0), block, axis=1).astype(np.float32)
    return p, n


def write_assets(cfg: dict, out_dir) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    g = cfg["grid"]
    mask = keep_mask(g["rows"], g["cols"], g["corner_cut"])
    arrays = {"mask": mask}
    fingers = []
    for finger in cfg["fingers"]:
        sh = cfg["shape"].get(finger, cfg["shape"]["default"])
        shape = FingertipShape(radius=sh["radius"], straight_length=sh["straight_length"], axis=tuple(sh["axis"]),
                               pad_dir=tuple(sh["pad_dir"]), base=tuple(sh["base"]))
        pts, nrm = tip_surface(shape, g["rows"], g["cols"], g["theta_span_deg"], g["s_start_frac"])
        p_mm, n_in = to_official_npy(pts, nrm, cfg["native_resolution"], cfg["resolution_step"])
        np.save(out_dir / f"taxel_{finger}_point.npy", p_mm)
        np.save(out_dir / f"taxel_{finger}_normal.npy", n_in)
        arrays[f"{finger}_points"] = pts
        arrays[f"{finger}_normals_out"] = nrm
        arrays[f"{finger}_xy"] = pad_coords(pts, shape)
        fingers.append({"finger": finger, "link": cfg["link_for"][finger], "shape": sh})
    np.savez(out_dir / "taxel_layout.npz", **arrays)
    info = {"taxels_per_finger": int(mask.sum()), "fingers": fingers, "grid": g}
    (out_dir / "manifest.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main() -> int:
    import yaml

    from .paths import ASSETS, CONFIG

    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    info = write_assets(cfg, ASSETS)
    print(f"wrote {len(info['fingers'])} fingers, {info['taxels_per_finger']} taxels each -> {ASSETS}")
    return 0


if __name__ == "__main__":
    import sys
    from pathlib import Path as _P

    sys.path.insert(0, str(_P(__file__).resolve().parents[1]))
    raise SystemExit(__import__("dexsuite_taxel.layout", fromlist=["main"]).main())
