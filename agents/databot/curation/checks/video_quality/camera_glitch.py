from __future__ import annotations

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraGlitch(BaseCheck):
    name = "camera_glitch"
    label, plain = "單幀錯誤畫面", "有一幀突然變成別的畫面，下一幀又回到原樣"
    codes = ("camera.glitch",)
    keys = {"glitch_step": ("進出該幀的變化下限", "≥", "灰階"), "glitch_return": ("前後兩幀差異占變化的比例上限", "≤", "比例")}

    def find(self, ep, m):
        out = []
        for cam, x in self.cameras(ep).items():
            odd = self.odd_frames(x)
            if len(odd):
                m[f"cam_glitch/{cam}"] = odd.tolist()
                out.append(Finding("camera.glitch", f"camera:{cam}", f"frame {', '.join(map(str, odd[:5]))} shows another picture, then the view returns"))
        return out
