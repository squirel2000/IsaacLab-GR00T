from __future__ import annotations

import numpy as np

from ..base import Finding
from ..registry import register_check
from ._command import CommandCheck


@register_check("motion_quality")
class CommandOffset(CommandCheck):
    name = "command_offset"
    label, plain = "指令與實際位置不符", "關節整集都停在離指令很遠的位置；抓著東西時手指到不了指令，不算"
    codes = ("command.offset", "channel.unused")
    keys = {"command_offset": ("九成時間都超過的偏差上限", "≤", "rad")}

    def find(self, ep, m):
        out = []
        for g, ix, s, a in self.pairs(ep):
            # the robot follows about 3 frames later; a finger that holds an object reaches its command before or after
            off = np.percentile(np.abs(a[:-3] - s[3:]), 10, axis=0)
            j = int(off.argmax())
            m[f"command_offset/{g}"] = float(off[j])
            if off[j] > self.th("command_offset"):           # an arm nobody used: state and command are two constants
                still = max(np.ptp(a, axis=0).max(), np.ptp(s, axis=0).max()) < self.th("move_min")
                out.append(Finding("channel.unused" if still else "command.offset", f"limb:{g}",
                                   f"{ep.state_names[ix[j]]} stays {off[j]:.2f} rad away from its command" + (", and neither moves" if still else "")))
        return out
