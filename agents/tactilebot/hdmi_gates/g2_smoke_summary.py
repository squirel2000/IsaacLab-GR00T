"""Summarise one G2 press run: per press peak force, gap, contact, in-hand angle drift.

    python g2_smoke_summary.py <press_dir>
"""
import glob
import json
import sys

import numpy as np

out = {}
for p in sorted(glob.glob(sys.argv[1] + "/**/press_*.npy", recursive=True)):
    s = list(np.load(p, allow_pickle=True))
    Fz = [float(x["peak"]["left"]["force"][2] + x["peak"]["right"]["force"][2]) for x in s]
    Fxy = [float(np.linalg.norm(x["peak"]["left"]["force"][:2] + x["peak"]["right"]["force"][:2])) for x in s]
    gap = [x["gap_at_peak_mm"] for x in s]
    ang = [x["grasp_angle_meas_deg"] for x in s]
    near = [x.get("near_gap_mm", np.nan) for x in s]
    out[p] = {"n": len(s), "contact_lt_0.6mm": int(sum(g < 0.6 for g in gap)),
              "inserted": int(sum(x["plug_inserted"] for x in s)),
              "Fz_peak_N_median": float(np.median(Fz)), "Fz_peak_N_range": [float(min(Fz)), float(max(Fz))],
              "Fxy_peak_N_median": float(np.median(Fxy)), "Fxy_peak_N_max": float(max(Fxy)),
              "gap_mm_median": float(np.median(gap)), "gap_mm_max": float(max(gap)),
              "near_gap_mm_median": float(np.nanmedian(near)),
              "grasp_angle_first_last_deg": [ang[0], ang[-1]], "grasp_angle_range_deg": float(max(ang) - min(ang))}
print(json.dumps(out, indent=1))
