"""Findings -> one verdict per episode. Raw data is never touched; the verified layer only records this decision."""
from __future__ import annotations

from pathlib import Path

import yaml

DEFAULT = Path(__file__).with_name("configs") / "policy.yaml"
VERDICTS = yaml.safe_load(DEFAULT.read_text(encoding="utf-8"))["verdicts"]
ORDER = tuple(VERDICTS)
CLEAN, WARNED, HELD, NEVER = ORDER
USABLE = (CLEAN, WARNED)
STATUS = {k: v["status"] for k, v in VERDICTS.items()}


def load(path: Path = DEFAULT) -> dict:
    p = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    for code, rule in p["checks"].items():
        if rule.get("verdict") not in ORDER:
            raise ValueError(f"{path}: checks.{code}.verdict={rule.get('verdict')!r} is not one of {ORDER}")
    return p


def worst(findings: list[dict], policy: dict) -> str:
    """Verdict of one check on its own."""
    return max((policy["checks"][f["check"]]["verdict"] for f in findings), key=ORDER.index, default=CLEAN)


def decide(r: dict, policy: dict, releases: dict[tuple[str, str], dict] | None = None,
           cameras: list[str] | None = None, limbs: list[str] | None = None) -> dict:
    """cameras / limbs: what one training set takes. A lighter fault on something that is left out does not count against it;
    REJECT_HARD always does, so a recipe that leaves a stuck camera out never brings its episode back. Only the list made
    when the data was collected (card 'use') takes a camera out of the checks."""
    rules, verdict, reasons, released = policy["checks"], CLEAN, [], []
    dropped = sorted({f["scope"].split(":", 1)[1] for f in r["findings"] if rules.get(f["check"], {}).get("fix") == "drop_limb"})
    for f in r["findings"]:
        if f["check"] not in rules:
            raise KeyError(f"policy.yaml: checks.{f['check']} is missing")
        kind, _, name = f["scope"].partition(":")
        if kind == "limb" and name in dropped and rules[f["check"]].get("fix") != "drop_limb":
            continue                                          # that limb is no longer in the data
        v = rules[f["check"]]["verdict"]
        left_out = (kind == "camera" and cameras is not None and name not in cameras) or (kind == "limb" and limbs is not None and name not in limbs)
        if left_out and v != NEVER:
            continue
        human = (releases or {}).get((r["uid"], f["check"]))
        if v == HELD and human:
            released.append({**f, **human})
            v = WARNED
        reasons.append(f"{v} {f['check']} {f['scope']}: {f['detail']}")
        verdict = max(verdict, v, key=ORDER.index)
    unused = r.get("unused") or {}
    return {"verdict": verdict, "decision": VERDICTS[verdict]["decision"], "reasons": reasons, "drop_limbs": sorted({*dropped, *unused.get("limbs", [])}),
            "drop_cameras": sorted(unused.get("cameras", [])), "released": released}
