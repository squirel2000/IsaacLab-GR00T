# agents/tactilebot/b2d/harness/b2d_tactile.py
"""Tactile sanity tools for G3.

Depth encodings (`encoding=`):
  "zero" (default): the field is an indentation depth, 0 = no contact, larger = deeper, clipped at d_max.
      Verified on the official Bench2Dex replay data (task 06): 0 = no contact.
  "saturated": a pixel without contact reads a distance >= d_max (kept for completeness).
GR00T normalises clip(depth, 0, d_max) / d_max."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def _as_depth(depth, allow_nonfinite: bool) -> np.ndarray:
    d = np.asarray(depth, dtype=np.float64)
    if d.ndim != 3:
        raise ValueError(f"depth must be [T,H,W] (ndim == 3), got ndim={d.ndim} shape={d.shape}")
    if not allow_nonfinite and not np.isfinite(d).all():
        raise ValueError("depth contains NaN/inf; inspect it with diagnose_depth() "
                         "or pass allow_nonfinite=True to count non-finite pixels as no contact")
    return d


ENCODINGS = ("zero", "saturated")


def _check_encoding(encoding: str) -> None:
    if encoding not in ENCODINGS:
        raise ValueError(f"encoding must be one of {ENCODINGS}, got {encoding!r}")


def _contact_mask(d: np.ndarray, d_max: float, tol: float, encoding: str) -> np.ndarray:
    # non-finite pixels (only reachable with allow_nonfinite=True) are never contact
    _check_encoding(encoding)
    with np.errstate(invalid="ignore"):
        if encoding == "zero":
            return np.isfinite(d) & (d > d_max * tol)
        return np.isfinite(d) & (d < d_max * (1.0 - tol))


def _weights(d: np.ndarray, d_max: float, tol: float, encoding: str) -> np.ndarray:
    """Per-pixel contact strength in [0, d_max]; 0 where there is no contact."""
    m = _contact_mask(d, d_max, tol, encoding)
    dd = np.where(np.isfinite(d), d, 0.0)
    w = np.clip(dd, 0.0, d_max) if encoding == "zero" else d_max - dd
    return np.where(m, w, 0.0)


def diagnose_depth(depth: np.ndarray, d_max: float, tol: float = 1e-3, encoding: str = "zero") -> dict:
    """Value census of a depth array: non-finite shares plus stats of the finite values.
    zero encoding adds frac_zero/frac_nonzero; saturated adds frac_saturated; both add frac_contact."""
    _check_encoding(encoding)
    d = np.asarray(depth, dtype=np.float64)
    n = d.size
    fin = d[np.isfinite(d)]
    out = {"encoding": encoding,
           "nan_share": float(np.isnan(d).sum() / n) if n else float("nan"),
           "posinf_share": float(np.isposinf(d).sum() / n) if n else float("nan"),
           "neginf_share": float(np.isneginf(d).sum() / n) if n else float("nan"),
           "finite_share": float(fin.size / n) if n else float("nan")}
    keys = ["min", "max", "p1", "p50", "p99", "frac_contact",
            "frac_zero" if encoding == "zero" else "frac_saturated"]
    if encoding == "zero":
        keys.append("frac_nonzero")
    if fin.size:
        p1, p50, p99 = np.percentile(fin, [1, 50, 99])
        out.update(min=float(fin.min()), max=float(fin.max()), p1=float(p1), p50=float(p50), p99=float(p99),
                   frac_contact=float(_contact_mask(fin, d_max, tol, encoding).mean()))
        if encoding == "zero":
            out.update(frac_zero=float((fin == 0).mean()), frac_nonzero=float((fin != 0).mean()))
        else:
            out.update(frac_saturated=float((np.abs(fin - d_max) <= d_max * tol).mean()))
    else:
        out.update({k: float("nan") for k in keys})
    return out


def contact_fraction(depth: np.ndarray, d_max: float, tol: float = 1e-3, allow_nonfinite: bool = False,
                     encoding: str = "zero") -> np.ndarray:
    """Share of pixels per frame in contact: depth > d_max*tol ("zero") or depth < d_max*(1-tol)
    ("saturated"). `tol` is relative and is meant for float32 depth (round-off around 0 / d_max
    must not count as contact)."""
    d = _as_depth(depth, allow_nonfinite)
    return _contact_mask(d, d_max, tol, encoding).reshape(d.shape[0], -1).mean(axis=1)


def contact_intervals(frac, on: float = 0.002, off: float = 0.0005) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    inside, start = False, 0
    for i, v in enumerate(frac):
        if not inside and v >= on:
            inside, start = True, i
        elif inside and v < off:
            inside = False
            out.append((start, i))
    if inside:
        out.append((start, len(frac)))
    return out


def check_contact_pattern(frac, require_release: bool = False, on: float = 0.002) -> list[str]:
    frac = np.asarray(frac)
    problems: list[str] = []
    if frac.size and frac[0] >= on:
        problems.append("contact already present in the first frame")
    intervals = contact_intervals(frac, on=on)
    if not intervals:
        problems.append("no contact event found")
    elif require_release and intervals[-1][1] == len(frac):
        problems.append("contact not released by the last frame")
    return problems


def contact_centroid(depth: np.ndarray, d_max: float, tol: float = 1e-3, allow_nonfinite: bool = False,
                     encoding: str = "zero") -> np.ndarray:
    d = _as_depth(depth, allow_nonfinite)
    w = _weights(d, d_max, tol, encoding)      # same contact threshold as contact_fraction
    out = np.full((d.shape[0], 2), np.nan)
    rows = np.arange(d.shape[1])[None, :, None]
    cols = np.arange(d.shape[2])[None, None, :]
    total = w.sum(axis=(1, 2))
    has = total > 0
    out[has, 0] = (w * rows).sum(axis=(1, 2))[has] / total[has]
    out[has, 1] = (w * cols).sum(axis=(1, 2))[has] / total[has]
    return out


def compare_reference(ours: np.ndarray, ref: np.ndarray, d_max: float, tol: float = 1e-3,
                      on: float = 0.002, allow_nonfinite: bool = False, encoding: str = "zero") -> dict:
    """Compare two [T,H,W] depth stacks (contact agreement, abs diff, contact centroid distance).

    allow_nonfinite=True drops non-finite pixels from max_abs_diff/median_abs_diff, so they can hide
    differences; allow_nonfinite=True must not be used for G3 verdicts.
    """
    _check_encoding(encoding)
    a_all = _as_depth(ours, allow_nonfinite)
    b_all = _as_depth(ref, allow_nonfinite)
    n = min(len(a_all), len(b_all))
    same_shape = a_all.shape == b_all.shape
    nan = float("nan")
    a, b = a_all[:n], b_all[:n]
    if a.shape[1:] != b.shape[1:]:
        return {"same_shape": False, "frames": n, "contact_agreement": nan, "max_abs_diff": nan,
                "median_abs_diff": nan, "centroid_dist": nan, "both_ever_contact": False}
    on_a = contact_fraction(a, d_max, tol, allow_nonfinite, encoding) >= on
    on_b = contact_fraction(b, d_max, tol, allow_nonfinite, encoding) >= on
    both = on_a & on_b
    ca, cb = contact_centroid(a, d_max, tol, allow_nonfinite, encoding), contact_centroid(b, d_max, tol, allow_nonfinite, encoding)
    both &= ~np.isnan(ca[:, 0]) & ~np.isnan(cb[:, 0])
    centroid_dist = float(np.linalg.norm(ca[both] - cb[both], axis=1).mean()) if both.any() else nan
    with np.errstate(invalid="ignore"):        # inf - inf under allow_nonfinite
        diff = np.abs(a - b)
    diff = diff[np.isfinite(diff)]
    return {"same_shape": bool(same_shape), "frames": int(n),
            "contact_agreement": float((on_a == on_b).mean()) if n else nan,
            "max_abs_diff": float(diff.max()) if diff.size else nan,
            "median_abs_diff": float(np.median(diff)) if diff.size else nan,
            "centroid_dist": centroid_dist,
            "both_ever_contact": bool(on_a.any() and on_b.any())}


def _heat(frame: np.ndarray, d_max: float, encoding: str = "zero") -> np.ndarray:
    import cv2
    _check_encoding(encoding)
    f = np.clip(np.asarray(frame, dtype=np.float64), 0.0, d_max) / d_max
    strength = f if encoding == "zero" else 1.0 - f       # 1 = touching / deepest
    return cv2.applyColorMap((strength * 255).astype(np.uint8), cv2.COLORMAP_JET)


def _write(path: Path, img: np.ndarray) -> None:
    import cv2
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        ok = cv2.imwrite(str(path), img)
    except cv2.error as e:          # e.g. unsupported extension
        raise IOError(f"could not write {path}") from e
    if not ok:
        raise IOError(f"could not write {path}")


def save_heatmap(frame: np.ndarray, d_max: float, path: Path, encoding: str = "zero") -> None:
    import cv2
    _write(Path(path), cv2.resize(_heat(frame, d_max, encoding), None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST))


def alignment_strip(rgb: np.ndarray, depth: np.ndarray, d_max: float, indices: list[int], path: Path,
                    encoding: str = "zero") -> None:
    """One column per frame index: the camera image above, the tactile heatmap below."""
    import cv2
    if len(indices) == 0:
        raise ValueError("alignment_strip needs at least one frame index")
    size = rgb.shape[1], rgb.shape[2]
    cols = []
    for i in indices:
        top = cv2.cvtColor(np.asarray(rgb[i], dtype=np.uint8), cv2.COLOR_RGB2BGR)
        heat = cv2.resize(_heat(depth[i], d_max, encoding), (size[1], size[0]), interpolation=cv2.INTER_NEAREST)
        cv2.putText(heat, f"t={i}", (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
        cols.append(np.vstack([top, heat]))
    _write(Path(path), np.hstack(cols))
