"""Apply the acceptance thresholds to saved press runs and write a report.

Gates (decided before implementation; the sensor measures penetration / cos(theta) along each tilted surface normal,
so a flat plate on a curved pad does NOT give peak == delta — the gate compares the whole map with the analytic model):
  delta < 0 (gap)       : non-zero pixel fraction < 0.001
  delta == 0 (tangent)  : peak < 0.05 mm (numerical grazing only)
  0 < delta <= 6 mm     : max |measured - analytic| <= 0.1 mm over the whole map
  contact area          : non-decreasing over the gated deltas
  delta > 6 mm          : reported only (plate-thickness / second-pass regime, outside the sensor's validity)
"""
import json
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from . import naming
from . import press_metrics as pm
from .paths import ASSETS_DIR

VAR = Path(__file__).resolve().parent / "var/press"
D_MAX = 0.015
GATED_MAX_DELTA = 0.006
MAP_TOL_M = 1e-4
TANGENT_PEAK_M = 5e-5


def _group_of(site: str) -> tuple[str, str]:
    side, finger = site.split("_")[0], site.split("_")[1]
    return side, ("thumb" if finger == "thumb" else "four")


def check(npz_path) -> dict:
    z = np.load(npz_path, allow_pickle=False)
    site = str(z["site"])
    side, group = _group_of(site)
    stem = naming.group_stem(side, group)
    pts = np.load(ASSETS_DIR / f"{stem}_point.npy").reshape(-1, 3) / 1000.0
    nrm = np.load(ASSETS_DIR / f"{stem}_normal.npy").reshape(-1, 3)
    scene = json.loads(Path(str(npz_path).replace("payloads_", "scene_").replace(".npz", ".json")).read_text())
    n_out, ref = np.asarray(scene["n_out_link"]), float(scene["pad_ref_outer_m"])
    tac = np.asarray(z["tacmap"])
    rows, ok, gated_areas, gated_tac_peaks = [], True, [], []
    for delta, depth in zip(z["deltas_m"], z["depth_m"]):
        delta = float(delta)
        s = pm.depth_stats(depth, D_MAX)
        model = pm.expected_depth(pts, nrm, n_out, ref, delta, D_MAX).reshape(depth.shape)
        err = float(np.abs(np.asarray(depth, dtype=np.float64) - model).max())
        if delta < 0:
            gate, passed = "gap: zero", pm.check_zero(s) and int(tac[len(rows)].max()) == 0
        elif delta == 0:
            gate, passed = "tangent: peak<0.05mm", s["peak_m"] < TANGENT_PEAK_M
        elif delta <= GATED_MAX_DELTA:
            gate, passed = "map vs model <=0.1mm", err <= MAP_TOL_M
            gated_areas.append(s["area_px"])
            gated_tac_peaks.append(int(tac[len(rows)].max()))
        else:
            gate, passed = "reported only", True
        ok &= bool(passed)
        rows.append({"delta_mm": delta * 1000, "peak_mm": s["peak_m"] * 1000, "model_peak_mm": float(model.max()) * 1000,
                     "max_err_mm": err * 1000, "nonzero_frac": s["nonzero_frac"], "area_px": s["area_px"],
                     "gate": gate, "pass": bool(passed)})
    mono = pm.is_non_decreasing(gated_areas) and pm.is_non_decreasing(gated_tac_peaks)   # area and uint8 tacmap peak
    return {"site": site, "rows": rows, "area_monotonic": bool(mono), "pass": bool(ok and mono)}


def main() -> int:
    results = [check(p) for p in sorted(VAR.glob("payloads_*.npz"))]
    lines = ["# 按壓測試報告", ""]
    for r in results:
        lines += [f"## {r['site']} — {'PASS' if r['pass'] else 'FAIL'}（面積單調：{r['area_monotonic']}）", "",
                  "| δ (mm) | 峰值 (mm) | 模型峰值 (mm) | 全圖最大誤差 (mm) | 非零像素比例 | 面積 (px) | 判準 | 通過 |",
                  "|---|---|---|---|---|---|---|---|"]
        lines += [f"| {x['delta_mm']:.1f} | {x['peak_mm']:.3f} | {x['model_peak_mm']:.3f} | {x['max_err_mm']:.4f} | "
                  f"{x['nonzero_frac']:.4f} | {x['area_px']} | {x['gate']} | {x['pass']} |" for x in r["rows"]]
        lines.append("")
    (VAR / "PRESS_REPORT.md").write_text("\n".join(lines) + "\n")
    (VAR / "press_results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("\n".join(lines))
    return 0 if results and all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
