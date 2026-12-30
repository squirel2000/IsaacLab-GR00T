from __future__ import annotations

import fnmatch

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class UseScope(BaseCheck):
    """The list of cameras and limbs training takes decides what is not looked at, so it is held against the data."""
    name = "use_scope"
    label, plain = "使用範圍與資料相符", "宣告要用的鏡頭與手臂都在，宣告沒用到的手臂真的沒動"
    codes = ("use.absent", "use.moves")
    keys = {"unused_travel": ("宣告沒用到的手臂可動範圍", "≤", "rad")}

    def needs(self, ep):
        return None if "use" in ep.card else "no list of the cameras and limbs training takes, so all of them are checked"

    def find(self, ep, m):
        out, use = [], ep.card["use"]["value"]
        for kind, have in (("cameras", [*ep.declared_cameras, *ep.videos]), ("limbs", ep.groups())):
            for w in use.get(kind) or []:
                if not fnmatch.filter(have, w):
                    out.append(Finding("use.absent", "episode", f"training takes {kind[:-1]} '{w}', which this episode does not have"))
        for g, ix in ep.groups().items():
            travel = float(np.ptp(ep.state[:, ix], axis=0).max())
            if not ep.used("limbs", g) and travel > self.th("unused_travel"):
                out.append(Finding("use.moves", "episode", f"{g} is listed as not used but moves {travel:.2f} rad"))
        return out
