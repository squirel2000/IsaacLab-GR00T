from __future__ import annotations

import numpy as np

from ..base import Finding
from ..registry import register_check
from ._command import CommandCheck


@register_check("motion_quality")
class CommandTracking(CommandCheck):
    """Error after the best shift of 0 to 12 frames, so a constant delay of the robot is not counted as an error."""
    name = "command_tracking"
    label, plain = "追蹤誤差（與同組比）", "扣掉固定延遲後，實際位置和指令的誤差高於同組"
    codes = ("command.tracking",)
    keys = {"tracking_floor": ("低於這個誤差不判", "≥", "rad"), "group_sd": ("偏離幾個穩健標準差", "≤", "倍")}
    group = True

    def find(self, ep, m):
        if ep.card["source"]["value"] == "human_retargeted":  # no robot executed a retargeted command
            return []
        n = len(ep.t)
        for g, _, s, a in self.pairs(ep):
            if np.ptp(a, axis=0).max() < self.th("move_min"):
                continue
            rms = [float(np.sqrt(((a[: n - k] - s[k:]) ** 2).mean())) for k in range(13)]
            m[f"track_rms/{g}"], m[f"track_lag/{g}"] = min(rms), int(np.argmin(rms))
        return []

    def compare(self, r, base):
        return [Finding("command.tracking", f"limb:{g}", f"{np.degrees(x):.3g} degrees, normal {np.degrees(mid):.3g}, {d:+.1f} robust sd")
                for g, x, mid, d in self.outside_group(r, base, "track_rms/", "high", self.th("tracking_floor"))]
