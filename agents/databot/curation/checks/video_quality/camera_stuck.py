from __future__ import annotations

from ...signals import runs
from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraStuck(BaseCheck):
    """A live sensor never gives the same picture twice: its noise alone changes every frame."""
    name = "camera_stuck"
    label, plain = "鏡頭停格或全黑", "整段或中途畫面完全不變，或整段全黑"
    codes = ("camera.black", "camera.stuck", "camera.freeze")
    keys = {"same_picture": ("相鄰兩幀差多少以下算同一張", "≥", "灰階"), "refresh_step": ("停住的畫面因壓縮更新的最大變化", "≥", "灰階"),
            "still_share": ("一秒內多少比例相同算停住", "≤", "比例"),
            "hold_seconds": ("停多久才算停格", "≤", "秒"), "stuck_share": ("停住超過整集多少算整段停格", "≤", "比例"), "black_share": ("暗像素比例上限", "≤", "比例")}

    def find(self, ep, m):
        out = []
        for cam, x in self.cameras(ep, live=False).items():
            where = f"camera:{cam}"
            m[f"cam_noise/{cam}"] = x.noise
            if self.black(x):
                out.append(Finding("camera.black", where, "image is black"))
            elif self.stuck(ep, x):
                gone = self.still(ep, x)
                out.append(Finding("camera.stuck", where, f"feed is stuck in {gone.mean():.0%} of the frames, from frame {int(gone.argmax())}"))
            else:
                gone = runs(self.still(ep, x))
                m[f"cam_freeze/{cam}"] = max((b - a for a, b in gone), default=0)
                out += [Finding("camera.freeze", where, f"picture stops, frames {a} to {b}") for a, b in gone]
        return out
