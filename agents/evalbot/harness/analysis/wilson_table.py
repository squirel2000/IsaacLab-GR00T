"""Success-rate table with 95% Wilson intervals, and the Gate A overlap check.

    python analysis/wilson_table.py "Isaac-GR00T N1.7:clean:var/eval/logs/x_combined_episodes.log" ...
"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis.aggregate import aggregate  # noqa: E402


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        raise ValueError("Wilson interval needs n > 0 episodes")
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _stats(rows):
    out = []
    for label, tier, log in rows:
        a = aggregate(log)
        out.append((label, tier, a["success"], a["n"], wilson(a["success"], a["n"])))
    return out


def build_table(rows: list[tuple[str, str, Path]]) -> str:
    lines = ["| Arm | Tier | Success | SR | 95% Wilson CI |", "|---|---|---|---|---|"]
    for label, tier, k, n, (lo, hi) in _stats(rows):
        lines.append(f"| {label} | {tier} | {k}/{n} | {100 * k / n:.1f}% | [{100 * lo:.1f}%, {100 * hi:.1f}%] |")
    return "\n".join(lines)


def gate_lines(rows: list[tuple[str, str, Path]], n_expected: int | None = None) -> list[str]:
    by_tier = defaultdict(list)
    for label, tier, k, n, ci in _stats(rows):
        by_tier[tier].append((n, ci))
    lines = []
    for tier, entries in by_tier.items():
        if len(entries) != 2:
            continue
        (n1, ci1), (n2, ci2) = entries
        if n_expected is not None and (n1 != n_expected or n2 != n_expected):
            lines.append(f"Gate A ({tier}): INVALID (n={n1},{n2}; expected {n_expected})")
        else:
            lines.append(f"Gate A ({tier}): {'PASS' if overlaps(ci1, ci2) else 'FAIL'}")
    return lines


def main() -> None:
    args = sys.argv[1:]
    n_expected = None
    if args and args[0] == "--n-expected":
        n_expected = int(args[1])
        args = args[2:]
    rows = []
    for arg in args:
        label, tier, log = arg.split(":", 2)
        rows.append((label, tier, Path(log)))
    print(build_table(rows))
    print("\n".join(gate_lines(rows, n_expected)))


if __name__ == "__main__":
    main()
