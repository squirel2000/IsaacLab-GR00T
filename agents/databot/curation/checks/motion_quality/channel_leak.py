from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("motion_quality")
class ChannelLeak(BaseCheck):
    """A limb whose state repeats another limb's command, also when mirrored. Two joints matching over a whole episode is
    not chance: it is the leader arm of a teleoperation pair. Only sets recorded before the leader/follower mode was dropped
    have it. Two hands that are commanded alike, as a simulation script does, are no leak."""
    name = "channel_leak"
    label, plain = "狀態重複另一隻手臂的指令", "只出現在舊的 leader／follower 遙操資料"
    codes = ("channel.leak",)
    keys = {"leak": ("兩者的中位差上限", "≥", "rad")}

    def find(self, ep, m):
        out, move = [], self.th("move_min")
        near = lambda x, a: min(np.median(np.abs(x - a)), np.median(np.abs(x + a))) < self.th("leak")
        own = {n: ep.action[:, j] for j, n in enumerate(ep.action_names)}
        act = {(g, j): ep.action[:, j] for g, x in ep.groups("action").items() if g.endswith(("arm", "hand")) for j in x if np.ptp(ep.action[:, j]) >= move}
        for g, ix in self.limbs(ep, ("arm", "hand")).items():
            moving = [i for i in ix if np.ptp(ep.state[:, i]) >= move]
            pair = {ep.state_names[i]: ep.action_names[j] for i in moving for (other, j), a in act.items() if other != g
                    and near(ep.state[:, i], a) and not (ep.state_names[i] in own and near(own[ep.state_names[i]], a))}
            if len(pair) >= 2 and len(pair) >= len(moving) / 2:
                s, a = next(iter(pair.items()))
                out.append(Finding("channel.leak", f"limb:{g}", f"{len(pair)} of {len(moving)} joints repeat another limb's command, e.g. {s} = {a}"))
        return out
