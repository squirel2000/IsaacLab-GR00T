from __future__ import annotations

import numpy as np

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class DataValues(BaseCheck):
    name = "data_values"
    label, plain = "數值與時間", "關節數值沒有 NaN 或 Inf，時間逐幀遞增"
    codes = ("data.nonfinite", "data.time_order")

    def find(self, ep, m):
        out = []
        bad = int((~np.isfinite(ep.state)).sum() + (~np.isfinite(ep.action)).sum())
        if bad:
            out.append(Finding("data.nonfinite", "episode", f"{bad} non-finite values in state/action"))
        if (np.diff(ep.t) <= 0).any():
            out.append(Finding("data.time_order", "episode", "timestamps do not increase"))
        m["frames"] = len(ep.t)
        return out
