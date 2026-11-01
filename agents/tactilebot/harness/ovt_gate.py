"""Weight-task decision from the OpenViTac port spec (§6): validity check, then 'is touch necessary'."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from stats import EPS, Rate

NECESSARY_GAP = 0.20
NO_EVIDENCE_GAP = 0.05
CHANCE = 0.5


@dataclass
class OvtGate:
    decision: Literal["necessary", "no_evidence", "uncertain", "invalid"]
    reasons: list[str] = field(default_factory=list)


def weight_gate(rates: dict[str, Rate], vision: str = "vision_only",
                tactile: tuple[str, ...] = ("tactile", "univtac")) -> OvtGate:
    v = rates.get(vision)
    if v is None or v.n == 0:
        return OvtGate("uncertain", [f"missing results for {vision}"])
    lo, hi = v.ci
    if not (lo <= CHANCE <= hi):
        head = f"{vision} {v.p:.2f} (95% CI {lo:.2f}-{hi:.2f}) excludes 0.5: "
        if lo > CHANCE:
            why = "above chance: possible visual or proprioceptive (qpos) leakage; investigate before interpreting"
        else:
            why = ("below chance: manipulation success too low or pipeline problem (a classifier at chance would "
                   "still succeed ~50% if it can grasp/place); check grasp success and per-label results")
        return OvtGate("invalid", [head + why])
    ts = {k: rates[k] for k in tactile if k in rates and rates[k].n > 0}
    if not ts:
        return OvtGate("uncertain", [f"missing results for {', '.join(tactile)}"])
    reasons = []
    necessary = False
    worse = []
    for name, t in ts.items():
        gap = t.p - v.p
        sep = t.ci[0] > hi
        reasons.append(f"{name} {t.p:.2f} vs {vision} {v.p:.2f}: gap {gap:+.2f}, CIs "
                       f"{'separated' if sep else 'overlap'}")
        if gap >= NECESSARY_GAP - EPS and sep:
            necessary = True
        if gap <= -(NO_EVIDENCE_GAP - EPS):
            worse.append(f"{name} is {-gap:.2f} below {vision}: suspect a training/encoder/pipeline problem")
    if necessary:
        return OvtGate("necessary", reasons)
    if worse:
        return OvtGate("uncertain", reasons + worse)
    missing = [k for k in tactile if k not in ts]
    if missing:
        # spec §6: no_evidence needs every tactile variant measured; partial data cannot rule touch out
        return OvtGate("uncertain", reasons + [f"missing results for {', '.join(missing)}: "
                                               "cannot conclude no_evidence on partial data"])
    if all(abs(t.p - v.p) < NO_EVIDENCE_GAP - EPS for t in ts.values()):
        return OvtGate("no_evidence", reasons)
    return OvtGate("uncertain", reasons)


property_gate = weight_gate  # same rule for any decision task (weight, roughness)
