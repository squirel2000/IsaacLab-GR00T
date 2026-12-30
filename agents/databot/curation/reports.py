"""validated/qa/<episode>.<folder>.<time>.qa.json: the layout of the first version, so its readers keep working."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import policy as P
from .checks.registry import resolve_check_process
from .config_utils import Config

TAIPEI = timezone(timedelta(hours=8))


def plain(x):
    """Numbers and lists a report can hold; pictures stay out."""
    return x if isinstance(x, (int, float, str, bool)) or (isinstance(x, list) and len(x) < 50) else None


def build_report(r: dict, cfg: Config, raw_uri: str | None = None) -> dict:
    cats: dict[str, dict] = {}
    log, now = [], datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for cls in resolve_check_process(cfg.process):
        mine = [f for f in r["findings"] if f["check"] in cls.codes]
        result = "NOT_RUN" if cls.name in r["skipped"] else P.worst(mine, cfg.policy)
        c = cats.setdefault(cls.category, {"result": P.CLEAN, "checks": {}, "metrics": {}, "flags": [], "review": {"by": None, "at": None, "decision": None}})
        c["checks"][cls.name] = result
        if result in P.ORDER:
            c["result"] = max(c["result"], result, key=P.ORDER.index)
        c["flags"] += [{"id": cls.name, "level": cfg.policy["checks"][f["check"]]["verdict"], "code": f["check"], "scope": f["scope"], "detail": f["detail"],
                        "text": cfg.policy["checks"][f["check"]]["zh"]} for f in mine]
        c["metrics"] |= {k: plain(r["metrics"][k]) for k in r["measured"].get(cls.name, []) if plain(r["metrics"][k]) is not None}
        log.append({"at": now, "actor": cls.name, "action": P.STATUS.get(result, "NOT_RUN")})
    return {"episode_id": r["uid"], "task_index": (r["ref"] or {}).get("task_index"), "task_text": r["task"],
            "status": "LABELED" if r["decision"] == "keep" else P.STATUS[r["verdict"]], "verdict": r["verdict"], "decision": r["decision"], "reasons": r["reasons"],
            "categories": cats, "skipped": r["skipped"], "drop_limbs": r["drop_limbs"], "drop_cameras": r["drop_cameras"],
            "provenance": {"raw_uri": raw_uri, "raw_sha256": None, "conversion": None}, "versions": cfg.versions,
            "label": {"outcome_label": r["card"]["outcome"]["value"], "label_source": r["card"]["outcome"]["origin"]},
            "card": r["card"], "release": {"selected_in": [], "sampling_weight": None}, "audit_log": log}


def write_report(report: dict, folder: Path, name: str) -> Path:
    """Never overwrites: the time is part of the name."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{report['episode_id'].replace(':', '_').replace('/', '_')}.{name}.{datetime.now(TAIPEI):%Y%m%d_%H%M%S}.qa.json"
    p.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return p
