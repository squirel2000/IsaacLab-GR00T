"""Wilson intervals and the Gate A1 rule from the spec (§7)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

INSERT_TASKS = ("insert_hole", "insert_tube")
NEG_TASK = "lift_can"
STRESS = ("C1", "C2", "C3", "C4")
EPS = 1e-9   # rates are k/n floats: a gap of exactly 5 pp or 15 pp must land on the boundary, not beside it


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class Rate:
    success: int
    n: int

    @property
    def p(self) -> float:
        return self.success / self.n if self.n else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        return wilson_ci(self.success, self.n)


@dataclass
class GateResult:
    decision: Literal["continue", "hold", "uncertain"]
    reasons: list[str] = field(default_factory=list)


def gate_a1(rates: dict[tuple[str, str, str], Rate], tactile_variant: str,
            vision_variant: str = "vision_only") -> GateResult:
    reasons: list[str] = []

    def pair(task, cond):
        t, v = rates.get((task, tactile_variant, cond)), rates.get((task, vision_variant, cond))
        return (t, v) if t and v and t.n > 0 and v.n > 0 else None

    missing = [f"{task}/C0" for task in (*INSERT_TASKS, NEG_TASK) if not pair(task, "C0")]
    missing += [f"{task}/C1" for task in INSERT_TASKS if not pair(task, "C1")]
    if missing:
        return GateResult("uncertain", [f"missing results: {', '.join(missing)}"])

    neg_t, neg_v = pair(NEG_TASK, "C0")
    neg_ok = abs(neg_t.p - neg_v.p) <= 0.05 + EPS
    if not neg_ok:
        reasons.append(f"{NEG_TASK} gap {neg_t.p - neg_v.p:+.2f} exceeds ±0.05")

    c1_gaps = [pair(t, "C1")[0].p - pair(t, "C1")[1].p for t in INSERT_TASKS]
    if all(g < 0.05 - EPS for g in c1_gaps):
        return GateResult("hold", reasons + [f"C1 gaps {[round(g, 2) for g in c1_gaps]} all < 0.05"])

    for task in INSERT_TASKS:
        t0, v0 = pair(task, "C0")
        base_gap = t0.p - v0.p
        for cond in STRESS:
            pr = pair(task, cond)
            if not pr:
                continue
            t, v = pr
            gap = t.p - v.p
            separated = t.ci[0] > v.ci[1]
            if gap >= 0.15 - EPS and separated and gap >= base_gap - EPS and neg_ok:
                return GateResult("continue", reasons + [
                    f"{task}/{cond}: gap {gap:+.2f} (C0 {base_gap:+.2f}), CIs separated"])
    reasons.append("no stress condition met the continue rule")
    absent = [f"{task}/{cond}" for task in INSERT_TASKS for cond in ("C2", "C4") if not pair(task, cond)]
    if absent:
        reasons.append(f"missing stress results: {', '.join(absent)}")
    return GateResult("uncertain", reasons)
