from __future__ import annotations

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class Declaration(BaseCheck):
    name = "declaration"
    label, plain = "來源與成敗宣告", "資料來源與成功／失敗有標記"
    codes = ("card.missing",)

    def find(self, ep, m):
        out = [Finding("card.missing", "episode", f"'{k}' is not declared") for k in ("source", "outcome") if ep.card[k]["value"] == "unknown"]
        if ep.card["source"]["origin"] == "default":
            out.append(Finding("card.missing", "episode", f"'source' is not declared, treated as {ep.card['source']['value']}"))
        return out
