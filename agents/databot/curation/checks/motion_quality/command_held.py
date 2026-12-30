from __future__ import annotations

import numpy as np

from ...signals import longest
from ..base import Finding
from ..registry import register_check
from ._command import CommandCheck


@register_check("motion_quality")
class CommandHeld(CommandCheck):
    name = "command_held"
    label, plain = "指令更新太慢", "手或手臂在動，指令卻連續好幾幀沒有更新"
    codes = ("command.held",)
    keys = {"held_frames": ("連續幾幀沒更新", "<", "幀")}

    def needs(self, ep):
        if ep.card["source"]["value"] == "sim":
            return "a simulation computes every command, so none comes late; a finger may still be on its way to a fixed target"
        return super().needs(ep)

    def find(self, ep, m):
        out = []
        for g, _, s, a in self.pairs(ep):
            if np.ptp(a, axis=0).max() < self.th("move_min"):
                continue
            n = m[f"command_held/{g}"] = longest((np.abs(np.diff(a, axis=0)).max(1) < 1e-6) & (np.abs(np.diff(s, axis=0)).max(1) > 5e-3))
            if n >= self.th("held_frames"):
                out.append(Finding("command.held", f"limb:{g}", f"command frozen for {n} frames while the limb moves"))
        return out
