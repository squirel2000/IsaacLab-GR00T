from __future__ import annotations

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraBlur(BaseCheck):
    """Sharpness depends on the scene, so it is only compared with the same task and never with a fixed number."""
    name = "camera_blur"
    label, plain = "畫面模糊（與同組比）", "清晰度明顯低於同來源、同機型、同任務的成功資料"
    codes = ("camera.blur",)
    keys = {"group_sd": ("偏離幾個穩健標準差", "≤", "倍"), "group_min": ("同組最少集數", "≥", "集")}
    group = True

    def find(self, ep, m):
        m.update({f"cam_sharp/{c}": x.sharp for c, x in self.cameras(ep, live=False).items()})
        return []

    def compare(self, r, base):
        return [Finding("camera.blur", f"camera:{cam}", f"{x:.3g}, normal {mid:.3g}, {d:+.1f} robust sd")
                for cam, x, mid, d in self.outside_group(r, base, "cam_sharp/", "low")]
