"""Aggregate per-seed evaluation results; bootstrap CI over seeds; markdown report."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

VAR = Path(__file__).resolve().parent / "var"


def bootstrap_ci(values, n_boot: int = 10000, alpha: float = 0.05, seed: int = 0):
    rng = np.random.default_rng(seed)
    v = np.asarray(values, dtype=np.float64)
    means = np.array([rng.choice(v, size=len(v), replace=True).mean() for _ in range(n_boot)])
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))


def summarize(rows) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[(r["task"], r["arm"])].append(float(r["success_rate"]))
    out: dict = defaultdict(dict)
    for (task, arm), vals in groups.items():
        entry = {"n_seeds": len(vals), "mean": float(np.mean(vals)), "min": float(min(vals)), "max": float(max(vals)),
                 "ci": bootstrap_ci(vals)}
        if len(vals) < 3:
            entry["warning"] = "fewer than 3 seeds"
        out[task][arm] = entry
    return dict(out)


def main() -> int:
    rows = [json.loads(p.read_text()) for p in sorted((VAR / "eval").glob("*.json"))]
    s = summarize(rows)
    lines = ["# B1 表徵比較結果", ""]
    for task, arms in s.items():
        lines += [f"## {task}", "", "| 表徵 | seeds | 平均 | 範圍 | 95% bootstrap 區間 | 備註 |", "|---|---|---|---|---|---|"]
        for arm in sorted(arms):
            e = arms[arm]
            lines.append(f"| {arm} | {e['n_seeds']} | {e['mean']:.3f} | {e['min']:.3f}–{e['max']:.3f} | "
                         f"{e['ci'][0]:.3f}–{e['ci'][1]:.3f} | {e.get('warning', '')} |")
        lines.append("")
    (VAR / "RESULTS.md").write_text("\n".join(lines) + "\n")
    (VAR / "results_summary.json").write_text(json.dumps(s, indent=2) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
