"""G1 blind-push calibration summary from var/hdmi_gates/g1/blind_n*/results.json.

Success rate per slot-estimate error (and per grasp angle / grasp offset), in-hand slip, and how much of
the slot opening each camera sees at the moment the plug reaches the rim (visibility_report depth test).
Pass: blind success <= 30 % at the chosen error (ideal = 100 % is g0_ideal_eps1e-3, 20/20).

    python g1_analyze.py <g1_dir>
"""

import glob
import json
import sys
from collections import defaultdict

import numpy as np

rows = []
for p in sorted(glob.glob(sys.argv[1] + "/blind_n*/results.json")):
    rows += [r for r in json.load(open(p))]
err = [r for r in rows if "error" in r]
ok = [r for r in rows if "error" not in r]
out = {"n": len(rows), "n_error": len(err), "by_noise": {}, "camera_visible_frac": {}}
for key in ("noise_mm", "grasp_rot", "grasp_dx_mm"):
    g = defaultdict(list)
    for r in ok:
        g[r[key]].append(r["success"])
    out[f"success_by_{key}"] = {str(k): f"{sum(v)}/{len(v)}" for k, v in sorted(g.items())}
for n in sorted({r["noise_mm"] for r in ok}):
    rs = [r for r in ok if r["noise_mm"] == n]
    s = np.mean([r["success"] for r in rs])
    out["by_noise"][str(n)] = {"success_rate": float(s), "pass_le_30pct": bool(s <= 0.30),
                               "slip_mm_median": float(np.median([r["slip_mm"] for r in rs]))}
cams = defaultdict(list)
for r in ok:
    for name, v in (r.get("visibility") or {}).items():
        if isinstance(v, dict):
            cams[name].append(v["visible_frac"])
out["camera_visible_frac"] = {k: {"mean": float(np.mean(v)), "max": float(np.max(v))} for k, v in cams.items()}
print(json.dumps(out, indent=1))
json.dump(out, open(sys.argv[1] + "/g1_summary.json", "w"), indent=1)
