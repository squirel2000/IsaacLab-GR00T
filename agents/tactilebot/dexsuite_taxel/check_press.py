"""Acceptance gates for the taxel press test (analytic comparison); writes var/press/PRESS_REPORT.md.

  gap > skin_h          : every pixel is 0
  0 <= gap <= skin_h    : max |measured - analytic| <= 0.1 mm over the whole map
  gap < 0 (plate inside the shell, non-physical): reported only
"""
import json
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "dexsuite_taxel"

from . import oracle

VAR = Path(__file__).resolve().parent / "var/press"
TOL_M = 1e-4


def check(npz_path) -> dict:
    z = np.load(npz_path)
    rows, ok = [], True
    for g, d in zip(z["gaps_m"], z["depth_m"]):
        model = oracle.expected_depth(z["pts_link"], z["nrm_in_link"], float(z["skin_h"]), z["plate_normal_link"],
                                      float(z["plate_z_ref"]) + float(g), float(z["max_dist"])).reshape(d.shape)
        err = float(np.abs(d - model).max())
        if g > z["skin_h"]:
            gate, passed = "gap>skin: zero", bool(np.all(d == 0.0))
        elif g >= 0.0:
            gate, passed = "map vs model<=0.1mm", err <= TOL_M
        else:
            gate, passed = "reported only", True
        ok &= passed
        rows.append({"gap_mm": float(g) * 1000, "peak_mm": float(d.max()) * 1000, "model_peak_mm": float(model.max()) * 1000,
                     "max_err_mm": err * 1000, "nonzero_frac": float((d > 1e-6).mean()), "gate": gate, "pass": bool(passed)})
    return {"file": Path(npz_path).name, "rows": rows, "pass": bool(ok)}


def main() -> int:
    res = [check(p) for p in sorted(VAR.glob("press_*.npz"))]
    lines = ["# taxel 按壓測試報告", ""]
    for r in res:
        lines += [f"## {r['file']} — {'PASS' if r['pass'] else 'FAIL'}", "",
                  "| 間隙 (mm) | 峰值 (mm) | 模型峰值 (mm) | 最大誤差 (mm) | 非零比例 | 判準 | 通過 |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {x['gap_mm']:.2f} | {x['peak_mm']:.3f} | {x['model_peak_mm']:.3f} | {x['max_err_mm']:.4f} | "
                  f"{x['nonzero_frac']:.3f} | {x['gate']} | {x['pass']} |" for x in r["rows"]]
        lines.append("")
    (VAR / "PRESS_REPORT.md").write_text("\n".join(lines) + "\n")
    (VAR / "press_results.json").write_text(json.dumps(res, indent=2) + "\n")
    print("\n".join(lines))
    return 0 if res and all(r["pass"] for r in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
