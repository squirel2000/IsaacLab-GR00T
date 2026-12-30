"""What normal looks like: learned from accepted episodes, then frozen in configs/baseline.json, so one new episode can be
judged alone. Only `python -m offline.cli scan` writes a new one; nothing in the cloud changes it.

Numbers are compared inside one cohort (source x robot x task). Pictures and camera delay are compared inside one camera
setup, because they belong to it.
"""
from __future__ import annotations

import base64

import numpy as np

from . import policy as P

LEARNED = ("track_rms/", "cam_sharp/", "seconds")
GOOD = ("success", "recovery")


def build(records: list[dict], name: str, th) -> dict:
    """th: thresholds by name. A rejected episode never shapes the reference."""
    ok = [r for r in records if r["card"]["outcome"]["value"] in GOOD and r.get("verdict", P.CLEAN) in P.USABLE]
    base = {"name": name, "episodes": len(ok), "cohorts": {}, "setups": {}}
    for c, rs in _by(ok, "cohort").items():
        m = {}
        for key in sorted({k for r in rs for k in r["metrics"] if k.startswith(LEARNED)}):
            v = np.array([r["metrics"][key] for r in rs if key in r["metrics"]], float)
            m[key] = [float(np.median(v)), float(np.median(np.abs(v - np.median(v)))) * 1.4826]      # 1.4826: MAD to sd of a normal distribution
        base["cohorts"][c] = {"n": len(rs), "metrics": m}
    for d, rs in _by(ok, "dataset").items():
        s = {"n": len(rs), "pictures": {}, "delay": {}}
        for cam in sorted({c for r in rs for c in r["metrics"].get("pictures", {})}):
            p = [r["metrics"]["pictures"][cam] for r in rs if cam in r["metrics"].get("pictures", {})]
            if len(p) >= th("setup_min"):
                s["pictures"][cam] = png(np.median(np.stack(p), 0).astype(np.uint8))
            lag = [r["metrics"][f"cam_delay/{cam}"] for r in rs if f"cam_delay/{cam}" in r["metrics"]]
            if len(lag) >= th("setup_min"):
                mid = float(np.median(lag))
                s["delay"][cam] = [mid, float(np.percentile(np.abs(np.array(lag) - mid), 90)) if len(lag) >= th("scatter_min") else 0.0]
        base["setups"][d] = s
    return base


def _by(rs: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rs:
        out.setdefault(r[key], []).append(r)
    return out


def png(x: np.ndarray) -> str:
    import cv2
    return base64.b64encode(cv2.imencode(".png", x)[1].tobytes()).decode()


def unpng(s: str) -> np.ndarray:
    import cv2
    return cv2.imdecode(np.frombuffer(base64.b64decode(s), np.uint8), cv2.IMREAD_GRAYSCALE)
