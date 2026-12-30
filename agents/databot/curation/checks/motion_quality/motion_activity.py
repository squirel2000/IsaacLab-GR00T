from __future__ import annotations

import numpy as np

from ...signals import runs
from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("motion_quality")
class MotionActivity(BaseCheck):
    name = "motion_activity"
    label, plain = "機器人有沒有在動", "完全沒動，或大半時間停著"
    codes = ("motion.none", "motion.idle")
    keys = {"move_min": ("動多少才算有動", "≥", "rad"), "still_speed": ("低於多少算停著", "<", "rad/s"), "idle_share": ("靜止比例上限", "≤", "比例")}

    def find(self, ep, m):
        m["active_limbs"] = [g for g, ix in ep.groups().items() if ep.used("limbs", g) and np.ptp(ep.state[:, ix], axis=0).max() >= self.th("move_min")]
        if not m["active_limbs"]:
            return [Finding("motion.none", "episode", "no channel moves")]
        ix = [i for x in self.limbs(ep, ("arm", "hand")).values() for i in x] or list(range(ep.state.shape[1]))
        still = (np.abs(np.diff(ep.state[:, ix], axis=0)) * ep.fps < self.th("still_speed")).all(1)
        pause = [(a, b) for a, b in runs(still) if b - a >= self.th("hold_seconds") * ep.fps]
        n = len(ep.t)
        first = pause[0][1] if pause and pause[0][0] == 0 else 0
        last = pause[-1][0] + 1 if pause and pause[-1][1] == n - 1 else n
        m["idle_share"] = float(still.mean())
        m["moving_frames"] = [first, max(first, last)]       # idle head and tail left out
        if m["idle_share"] <= self.th("idle_share"):
            return []
        return [Finding("motion.idle", "episode", f"robot stands still in {m['idle_share']:.0%} of frames")]
