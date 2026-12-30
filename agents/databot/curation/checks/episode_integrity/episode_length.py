from __future__ import annotations

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class EpisodeLength(BaseCheck):
    name = "episode_length"
    label, plain = "長度（與同組比）", "長度和同來源、同機型、同任務的成功資料相近"
    codes = ("episode.length",)
    keys = {"group_sd": ("偏離幾個穩健標準差", "≤", "倍"), "group_min": ("同組最少集數", "≥", "集")}
    group = True

    def find(self, ep, m):
        m["seconds"] = len(ep.t) / ep.fps
        return []

    def compare(self, r, base):
        return [Finding("episode.length", "episode", f"{x:.3g} s, normal {mid:.3g}, {d:+.1f} robust sd")
                for _, x, mid, d in self.outside_group(r, base, "seconds", "both")]
