from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraRepeats(BaseCheck):
    """Repeats while the view changes mean that the camera is slower than the file says."""
    name = "camera_repeats"
    label, plain = "重複畫面", "畫面在變的時候，影片裡有多少幀是重複的"
    codes = ("camera.repeats",)
    keys = {"repeat_share": ("最差 2 秒內的重複比例上限", "≤", "比例")}

    def find(self, ep, m):
        out = []
        for cam, x in self.cameras(ep).items():
            near = np.maximum.reduce([np.roll(x.step, k) for k in range(-2, 3)]) > 0.5
            if not near.any():
                continue
            w = min(int(2 * ep.fps), len(x.step))
            r = np.convolve((x.step < self.th("same_picture")) & near, np.ones(w), "valid").max() / w
            m[f"cam_fps/{cam}"] = float(ep.fps * (1 - r))
            if r > self.th("repeat_share"):
                out.append(Finding("camera.repeats", f"camera:{cam}", f"only {m[f'cam_fps/{cam}']:.0f} new pictures per second in the worst 2 s"))
        return out
