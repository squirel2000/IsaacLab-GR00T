from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("motion_quality")
class JointJump(BaseCheck):
    name = "joint_jump"
    label, plain = "關節單幀跳動", "關節在一幀內跳開，前後兩幀都沒有同樣的速度"
    codes = ("motion.jump",)
    keys = {"jump": ("單幀跳動上限", "≤", "rad")}

    def find(self, ep, m):
        ix = [i for x in self.limbs(ep, ("arm", "hand")).values() for i in x]
        if not ix or len(ep.t) <= 3:
            return []
        d = np.abs(np.diff(ep.state[:, ix], axis=0))
        jump = d[1:-1] - np.maximum(d[:-2], d[2:])           # a step neither neighbour shares is not motion
        t, j = np.unravel_index(int(jump.argmax()), jump.shape)
        m["state_jump"] = float(jump[t, j])
        if not jump[t, j] > self.th("jump"):
            return []
        return [Finding("motion.jump", f"channel:{ep.state_names[ix[j]]}", f"jumps {jump[t, j]:.2f} rad in one frame at frame {t + 2}")]
