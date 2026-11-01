import numpy as np

from dexsuite_taxel import analyze


def test_bootstrap_ci_brackets_the_mean_and_is_deterministic():
    vals = [0.5, 0.6, 0.7]
    lo, hi = analyze.bootstrap_ci(vals, n_boot=2000, alpha=0.05, seed=0)
    assert lo <= np.mean(vals) <= hi and lo >= 0.5 and hi <= 0.7
    assert analyze.bootstrap_ci(vals, 2000, 0.05, 0) == (lo, hi)


def test_summarize_groups_by_task_and_arm_and_reports_seed_ranges():
    rows = [{"task": "Reorient", "arm": "R1", "seed": s, "success_rate": v} for s, v in [(1, 0.5), (2, 0.6), (3, 0.7)]]
    rows += [{"task": "Reorient", "arm": "R3", "seed": s, "success_rate": v} for s, v in [(1, 0.2), (2, 0.9), (3, 0.5)]]
    out = analyze.summarize(rows)
    assert out["Reorient"]["R1"]["n_seeds"] == 3 and abs(out["Reorient"]["R1"]["mean"] - 0.6) < 1e-9
    assert out["Reorient"]["R3"]["min"] == 0.2 and out["Reorient"]["R3"]["max"] == 0.9
    assert out["Reorient"]["R3"]["ci"][0] <= out["Reorient"]["R3"]["mean"] <= out["Reorient"]["R3"]["ci"][1]


def test_summarize_flags_arms_with_fewer_than_three_seeds():
    rows = [{"task": "Lift", "arm": "R0", "seed": 1, "success_rate": 0.3}]
    assert analyze.summarize(rows)["Lift"]["R0"]["warning"] == "fewer than 3 seeds"
