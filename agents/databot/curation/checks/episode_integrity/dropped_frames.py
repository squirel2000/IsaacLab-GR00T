from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class DroppedFrames(BaseCheck):
    """Needs the camera's own time stamps. On a generated 30 fps grid no frame is ever missing, so there it does not run."""
    name = "dropped_frames"
    label, plain = "掉幀（相機原始時間）", "用相機自己的時間戳計算少了幾幀"
    codes = ("data.dropped_frames",)
    keys = {"dropped_share": ("掉幀比例上限", "≤", "比例")}

    def needs(self, ep):
        if len(ep.t) < 3:
            return "fewer than 3 frames"
        if np.abs(np.diff(ep.t) - 1 / ep.fps).max() < 1e-4:
            return "timestamps are a generated grid, so dropped frames cannot be seen; check the raw capture"
        return None

    def find(self, ep, m):
        dt = np.diff(ep.t)
        m["dropped_share"] = float((np.round(dt * ep.fps) - 1).clip(0).sum() / len(dt))
        if m["dropped_share"] < self.th("dropped_share"):
            return []
        return [Finding("data.dropped_frames", "episode", f"{m['dropped_share']:.1%} of frames missing, longest gap {dt.max() * 1e3:.0f} ms")]
