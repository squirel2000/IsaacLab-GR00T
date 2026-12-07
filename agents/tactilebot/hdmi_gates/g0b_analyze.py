"""G0b: summarize the mass x eps_velocity weight sweep (var/hdmi_gates/g0b/w<mass>_e<eps>/results.json).

Per run: static sum F_z (mean of the last 240 control steps), plug-side contact total (12 samples),
ratio = reading / (m g). Per eps: one gain k = mean(m g / reading) over masses and the error left
after multiplying each reading by k. Writes g0b_summary.json next to the runs.

    python g0b_analyze.py <g0b_dir>
"""

import json
import re
import sys
from pathlib import Path

import numpy as np

G = 9.8  # uipc gravity
root = Path(sys.argv[1])
rows = []
for p in sorted(root.glob("w*_e*/results.json")):
    mass, eps = re.match(r"w([\d.]+)_e(.+)", p.parent.name).groups()
    r = json.load(open(p))[0]
    if "error" in r:
        rows.append({"mass_g": float(mass), "eps": eps, "error": r["error"][-300:]})
        continue
    mg = float(mass) / 1000 * G
    rows.append({
        "mass_g": float(mass), "eps": eps, "mg_N": mg,
        "sumFz_N": r["mean_F_sum"][2], "std_sumFz_N": r["std_F_sum"][2],
        "plug_side_Fz_N": r["by_body_tail_mean"]["plug"][2],
        "other_N": r["by_body_tail_mean"]["other"], "slot_N": r["by_body_tail_mean"]["slot"],
        "ratio": -r["mean_F_sum"][2] / mg, "err_pct": r["static_err_pct"],
        "squeeze_N": r["squeeze_N"], "cancel_ratio": r["cancel_ratio"],
        "plug_rel_gc_drift_mm": r["plug_rel_gc_z_drift_mm_tail"], "gc_z_pp_mm": r["gc_z_pp_mm_tail"],
        "dyn_rmse_N": r["dyn_rmse_N"],
    })
summary = {"runs": rows, "per_eps": {}}
for eps in sorted({r["eps"] for r in rows}):
    ok = [r for r in rows if r["eps"] == eps and "error" not in r]
    if not ok:
        continue
    k = float(np.mean([1 / r["ratio"] for r in ok]))
    summary["per_eps"][eps] = {
        "ratios": {r["mass_g"]: round(r["ratio"], 4) for r in ok},
        "gain_k": k, "ratio_spread_pct": float(np.ptp([r["ratio"] for r in ok]) * 100),
        "corrected_err_pct": {r["mass_g"]: round((r["ratio"] * k - 1) * 100, 2) for r in ok},
    }
allk = [1 / r["ratio"] for r in rows if "error" not in r]
if allk:
    k = float(np.mean(allk))
    summary["global_gain_k"] = k
    summary["global_corrected_err_pct"] = {f'{r["mass_g"]:g}g@{r["eps"]}': round((r["ratio"] * k - 1) * 100, 2)
                                           for r in rows if "error" not in r}
json.dump(summary, open(root / "g0b_summary.json", "w"), indent=1)
print(f'{"mass":>6} {"eps":>6} {"mg":>6} {"sumFz":>7} {"std":>5} {"plug":>6} {"ratio":>6} {"squeeze":>7} {"drift":>6} {"gc_pp":>5}')
for r in rows:
    if "error" in r:
        print(r["mass_g"], r["eps"], "ERROR", r["error"][-120:])
        continue
    print(f'{r["mass_g"]:6.0f} {r["eps"]:>6} {r["mg_N"]:6.2f} {r["sumFz_N"]:7.3f} {r["std_sumFz_N"]:5.2f} {r["plug_side_Fz_N"]:6.2f} '
          f'{r["ratio"]:6.3f} {r["squeeze_N"]:7.1f} {r["plug_rel_gc_drift_mm"]:6.2f} {r["gc_z_pp_mm"]:5.2f}')
print(json.dumps({k: v for k, v in summary.items() if k != "runs"}, indent=1))
