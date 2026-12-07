"""G0b: is the slow swing of the summed gel F_z physical? Per 60-step window of the hold, compare
the mean reading with the momentum balance -m (g + dv/T) of the plug (v from plug z, central diff),
and correlate the per-step error with the plug's vertical velocity.

    python g0b_windows.py <g0b_dir>
"""

import glob
import json
import re
import sys

import numpy as np

G, DT, W = 9.8, 1 / 120, 60
out = {}
for f in sorted(glob.glob(sys.argv[1] + "/w*_e*/trace_*.json")):
    tag = f.split("/")[-2]
    m = float(re.match(r"w([\d.]+)_", tag).group(1)) / 1000
    t = json.load(open(f))
    z = np.array([r["prism"][2] for r in t])
    fz = np.array([r["F_left"][2] + r["F_right"][2] for r in t])
    v = np.gradient(z, DT)
    rows = []
    for i in range(60, len(t) - W, W):  # skip the first 0.5 s after lift
        a = (v[i + W - 1] - v[i]) / ((W - 1) * DT)
        rows.append((fz[i:i + W].mean(), -m * (G + a)))
    rows = np.array(rows)
    err = fz + m * G  # per-step error vs static weight (m a is < 1e-3 N here)
    vt = v[60:]
    out[tag] = {
        "window_read_N": rows[:, 0].round(3).tolist(), "window_momentum_N": rows[:, 1].round(3).tolist(),
        "window_err_std_N": float((rows[:, 0] - rows[:, 1]).std()),
        "plug_acc_max_mps2": float(np.abs(np.gradient(v[60:], DT)).max()),
        "plug_v_std_mmps": float(vt.std() * 1000),
        "corr_err_vs_plug_vz": float(np.corrcoef(err[60:], vt)[0, 1]),
        "slope_err_per_vz_N_per_mmps": float(np.polyfit(vt * 1000, err[60:], 1)[0]),
    }
    o = out[tag]
    print(f"{tag:14s} win_err_std {o['window_err_std_N']:.2f} N  v_std {o['plug_v_std_mmps']:.2f} mm/s  "
          f"corr(err,vz) {o['corr_err_vs_plug_vz']:+.2f}  slope {o['slope_err_per_vz_N_per_mmps']:+.3f} N/(mm/s)")
json.dump(out, open(sys.argv[1] + "/g0b_windows.json", "w"), indent=1)
