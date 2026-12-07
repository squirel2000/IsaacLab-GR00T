"""G0b: attachment-spring vs exported-contact force on the 395 g-style hold, across masses.

Reads <g0b_dir>/a/*/results.json and b/*/results.json. Fits one constant offset c (mean over runs of
attach_reading - (-m g)) and reports the residual error after removing it; if a tare was recorded,
also reports the tared reading.

    python g0b_attach.py <g0b_dir>
"""

import glob
import json
import re
import sys

import numpy as np

G = 9.8  # uipc gravity
rows = []
for p in sorted(glob.glob(sys.argv[1] + "/[ab]/w*_e*/results.json")):
    sub, tag = p.split("/")[-3], p.split("/")[-2]
    mass, eps = re.match(r"w([\d.]+)_e(.+)", tag).groups()
    r = json.load(open(p))[0]
    if "error" in r:
        print(sub, tag, "ERROR", r["error"].strip().splitlines()[-1][:150])
        continue
    mg = float(mass) / 1000 * G
    rows.append({"set": sub, "mass_g": float(mass), "eps": eps, "mg": mg,
                 "contact_z": r["mean_F_sum"][2], "attach_z": r["attach_contact_sum_mean"][2],
                 "attach_std": r["attach_contact_sum_std"][2], "contact_std": r["std_F_sum"][2],
                 # set a (11-07): untared + an ad-hoc tare key; set b on: sensor API, attach_contact_sum_mean is tared
                 "tared_z": r["attach_contact_sum_mean"][2] if r.get("force_tare") else
                            (r.get("attach_tared_contact_sum_mean") or [None] * 3)[2],
                 "filtered_z": (r.get("filtered_contact_sum_mean") or [None] * 3)[2],
                 "tare": r.get("force_tare") or r.get("attach_tare_N")})
out = {"runs": rows}
for eps in sorted({r["eps"] for r in rows}):
    rs = [r for r in rows if r["eps"] == eps]
    c = float(np.mean([r["attach_z"] + r["mg"] for r in rs]))
    out[f"offset_eps{eps}_N"] = c
    for r in rs:
        r["contact_err_pct"] = (-r["contact_z"] / r["mg"] - 1) * 100
        r["attach_err_pct"] = (-r["attach_z"] / r["mg"] - 1) * 100
        r["attach_offcorr_err_pct"] = (-(r["attach_z"] - c) / r["mg"] - 1) * 100
        for k in ("tared", "filtered"):
            if r[f"{k}_z"] is not None:
                r[f"{k}_err_pct"] = (-r[f"{k}_z"] / r["mg"] - 1) * 100
print(f'{"set":3} {"mass":>5} {"eps":>5} {"mg":>6} {"contact":>8} {"err%":>6} {"attach":>7} {"err%":>6} {"offcorr%":>8} {"tared%":>7} {"filt%":>6} {"std_a":>5}')
for r in rows:
    print(f'{r["set"]:3} {r["mass_g"]:5.0f} {r["eps"]:>5} {r["mg"]:6.2f} {r["contact_z"]:8.3f} {r["contact_err_pct"]:6.1f} '
          f'{r["attach_z"]:7.3f} {r["attach_err_pct"]:6.1f} {r["attach_offcorr_err_pct"]:8.1f} '
          f'{r.get("tared_err_pct", float("nan")):7.1f} {r.get("filtered_err_pct", float("nan")):6.1f} {r["attach_std"]:5.2f}')
print({k: round(v, 3) for k, v in out.items() if k.startswith("offset")})
json.dump(out, open(sys.argv[1] + "/g0b_attach_summary.json", "w"), indent=1)
