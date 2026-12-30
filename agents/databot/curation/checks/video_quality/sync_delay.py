from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class SyncDelay(BaseCheck):
    """A fixed camera sees the arm move when the joints report it. The shift that lines the two curves up is the delay."""
    name = "sync_delay"
    label, plain = "影像與關節錯位（與同組比）", "固定鏡頭的畫面變化和關節速度差幾幀，與同一組相機架設比較"
    codes = ("sync.delay",)
    keys = {"delay_frames": ("和同組差幾幀", "<", "幀"), "delay_fit": ("兩條曲線的相關下限", "≥", ""), "delay_scatter": ("同組延遲的散布上限", "≤", "幀"),
            "scatter_min": ("判斷散布最少集數", "≥", "集")}
    group = True

    def find(self, ep, m):
        mounts = (ep.card.get("camera_mounts") or {}).get("value", {})
        arms = [i for x in self.limbs(ep, ("arm",)).values() for i in x] or [i for x in self.limbs(ep, ("eef",)).values() for i in x]
        m["fixed_cameras"] = [c for c in self.cameras(ep, live=False) if mounts.get(c) == "fixed"]
        for cam, x in self.cameras(ep).items():
            if mounts.get(cam) != "fixed" or not arms or x.frames < 60:
                continue
            step = x.step.copy()
            for t in self.odd_frames(x):                     # one wrong frame must not disturb the estimate
                step[t - 1:t + 1] = np.median(step[max(t - 6, 0):t + 6])
            lag, fit = delay(step, np.linalg.norm(np.diff(ep.state[:, arms], axis=0), axis=1) * ep.fps)
            if fit > self.th("delay_fit"):
                m[f"cam_delay/{cam}"] = lag
        return []

    def compare(self, r, base):
        out, setup = [], base["setups"].get(r["dataset"], {"delay": {}})["delay"]
        for cam in r["metrics"].get("fixed_cameras", []):
            lag = r["metrics"].get(f"cam_delay/{cam}")
            if lag is None:
                r["skipped"][f"delay/{cam}"] = "picture and joint motion agree too little to measure a delay"
            elif cam not in setup:
                r["skipped"][f"delay/{cam}"] = (f"{self.unknown_setup(r)}: delay was not checked" if r["dataset"] not in base["setups"]
                                                else "too few accepted episodes of this camera setup show a delay to compare with")
            elif setup[cam][1] > self.th("delay_scatter"):
                r["skipped"][f"delay/{cam}"] = f"delays in this setup scatter by {setup[cam][1]:.1f} frames, too much to judge one episode"
            elif abs(lag - setup[cam][0]) >= self.th("delay_frames"):
                out.append(Finding("sync.delay", f"camera:{cam}", f"picture follows the joints by {lag} frames, normal {setup[cam][0]:.0f}"))
        return out


def delay(change: np.ndarray, speed: np.ndarray, reach: int = 15) -> tuple[int, float]:
    """Frames by which the picture follows the joints, and how well the two agree. Zero when a second, distant shift
    fits nearly as well: a repeating motion does not tell the two apart."""
    def shape(x, eps):
        return np.log(np.convolve(x, np.ones(5) / 5, "same") + eps)
    n = min(len(change), len(speed))
    a, b = shape(change[:n], .05), shape(speed[:n], .02)
    c = [np.corrcoef(a[k:], b[: n - k])[0, 1] if k >= 0 else np.corrcoef(a[: n + k], b[-k:])[0, 1] for k in range(-reach, reach + 1)]
    c = np.nan_to_num(c)
    k = int(c.argmax())
    return k - reach, float(c[k]) if c[k] - c[np.abs(np.arange(len(c)) - k) >= 4].max() >= 0.02 else 0.0
