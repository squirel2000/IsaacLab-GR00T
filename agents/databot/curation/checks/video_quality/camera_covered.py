from __future__ import annotations

import numpy as np

from ...signals import runs
from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraCovered(BaseCheck):
    name = "camera_covered"
    label, plain = "鏡頭被遮住", "整張畫面的亮度在兩幀內突然改變，或連續多幀幾乎全黑"
    codes = ("camera.covered",)
    keys = {"light_jump": ("兩幀內的亮度變化上限", "≤", "灰階"), "covered_share": ("暗像素超過多少算被遮住", "≤", "比例"),
            "covered_frames": ("連續被遮住幾幀才算", "≤", "幀")}

    def find(self, ep, m):
        out, limit = [], self.th("light_jump")
        for cam, x in self.cameras(ep).items():
            d = np.abs(x.light[2:] - x.light[:-2])
            m[f"cam_light_jump/{cam}"] = float(d.max())
            gone = [(a, b) for a, b in runs(x.dim > self.th("covered_share")) if b - a >= self.th("covered_frames")]
            m[f"cam_covered/{cam}"] = max((b - a for a, b in gone), default=0)
            if gone:                                         # an arm that moves in slowly gives no jump
                out.append(Finding("camera.covered", f"camera:{cam}", "picture is black, frames " + ", ".join(f"{a} to {b - 1}" for a, b in gone)))
            elif d.max() > limit and not len(self.odd_frames(x)):
                at = int(d.argmax()) + 1
                a, b = next(((a, b) for a, b in runs(np.abs(x.light - np.median(x.light)) > limit) if a - 2 <= at <= b + 1), (at, at + 1))
                out.append(Finding("camera.covered", f"camera:{cam}", f"brightness jumps {d.max():.0f} levels, frames {a} to {b - 1}"))
        return out
