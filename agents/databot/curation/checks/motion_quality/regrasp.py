from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("motion_quality")
class Regrasp(BaseCheck):
    """Counts how often the hand closes, with a hysteresis so that wobble while holding is not a new grasp."""
    name = "regrasp"
    label, plain = "標成功但手重抓", "標成成功，但手在這一集裡閉合兩次以上"
    codes = ("label.regrasp",)
    keys = {"hand_travel": ("手指至少動多少才判斷", "≥", "rad"), "hand_closed": ("閉合線（占行程）", ">", "比例"), "hand_open": ("張開線（占行程）", "<", "比例")}

    def find(self, ep, m):
        out = []
        for g, ix in self.limbs(ep, ("hand", "gripper")).items():
            span = np.ptp(ep.state[:, ix], axis=0)
            if span.max() < self.th("hand_travel"):
                continue
            x = ep.state[:, ix[int(span.argmax())]]
            x, count = (x - x.min()) / np.ptp(x), 0
            closed = x[0] > self.th("hand_open")             # a hand that starts half closed has not grasped anything yet
            for v in x:
                if not closed and v > self.th("hand_closed"):
                    closed, count = True, count + 1
                elif closed and v < self.th("hand_open"):
                    closed = False
            m[f"closures/{g}"] = count
            if count >= 2 and ep.card["outcome"]["value"] == "success":
                out.append(Finding("label.regrasp", f"limb:{g}", f"labelled success, but the hand closes {count} times"))
        return out
