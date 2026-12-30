from __future__ import annotations

import numpy as np

from ...signals import longest
from ..base import Finding
from ..registry import register_check
from ._command import CommandCheck


@register_check("motion_quality")
class JointStuck(CommandCheck):
    name = "joint_stuck"
    label, plain = "關節回報停住", "指令在動，關節回報卻完全不變"
    codes = ("motion.stuck",)
    keys = {"hold_seconds": ("停多久", "≤", "秒")}

    def find(self, ep, m):
        out = []
        for g, _, s, a in self.pairs(ep):
            if np.ptp(a, axis=0).max() < self.th("move_min"):
                continue
            n = longest((np.abs(np.diff(s, axis=0)).max(1) < 1e-6) & (np.abs(np.diff(a, axis=0)).max(1) > 5e-3))
            if n >= self.th("hold_seconds") * ep.fps:
                out.append(Finding("motion.stuck", f"limb:{g}", f"state frozen for {n} frames while the command moves"))
        return out
