"""Run gate G0 and write result.json. Exit code 0 only when every check passes."""
import argparse
import json
import time
from pathlib import Path

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.g0_scene import G0Cfg, run
from hdmi_env.physics.grip import GripCfg, hold
from hdmi_env.tools.doctor import gpu


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--min_free_mib", type=int, default=2000)
    a = p.parse_args()
    if (free := gpu()[0]) < a.min_free_mib:
        raise SystemExit(f"only {free} MiB of GPU memory free, need {a.min_free_mib}")
    wp.config.quiet = True
    t0, c, full = time.time(), load("connector"), load("connector")["insertion_depth"]
    now = c["connector_state"]
    cases = {"aligned": G0Cfg(), "offset_0.5": G0Cfg(offset_mm=0.5), "offset_1.0": G0Cfg(offset_mm=1.0),
             "tilt_2": G0Cfg(tilt_deg=2.0), "offset_and_tilt": G0Cfg(offset_mm=0.5, tilt_deg=1.0), "half_step": G0Cfg(dt=G0Cfg.dt / 2),
             "upside_down": G0Cfg(flipped=True)}
    r = {k: run(c, g) for k, g in cases.items()}
    worn = {s: run({**c, "connector_state": s}, G0Cfg()) for s in (0.45, 1.0, 1.2)}
    close = lambda got, want, tol: abs(got - want) <= tol * want
    checks = {
        "S1 insert peak within 10 %": close(r["aligned"]["insert_peak"], now * c["insert_peak"], 0.10),
        "S1 unplug peak within 10 %": close(r["aligned"]["unplug_peak"], now * c["unplug_peak"], 0.10),
        "worn and tight connectors within 10 %": all(
            close(v["insert_peak"], s * c["insert_peak"], 0.10) and close(v["unplug_peak"], s * c["unplug_peak"], 0.10)
            for s, v in worn.items()),
        "penetration <= 0.02 mm": max(v["penetration_mm"] for v in r.values()) <= 0.02,
        "0.5 mm offset is guided in": min(r[k]["seated"]["depth"] for k in ("offset_0.5", "offset_and_tilt")) >= full - 0.2,
        "1.0 mm offset is blocked": r["offset_1.0"]["seated"]["depth"] <= 0.5,
        "upside-down plug is blocked": r["upside_down"]["seated"]["depth"] <= 0.5,
        "half step changes peaks <= 5 %": all(
            close(r["half_step"][k], r["aligned"][k], 0.05) for k in ("insert_peak", "unplug_peak")),
    }
    still = hold(GripCfg(hold_s=10.0))  # with the force of the nearly new plug
    checks["false slip <= 0.05 mm in 10 s"] = not still["slipped"] and abs(still["shift_mm"]) <= 0.05
    slip = [dict(friction=mu, grip_n=n, pull_n=round(s * c["insert_peak"], 1), **hold(GripCfg(n, mu, s * c["insert_peak"], 1.0)))
            for mu in (0.6, 0.8, 1.0, 1.2) for n in (15.0, 20.0) for s in (0.45, now, 1.0, 1.2)]
    a.out.mkdir(parents=True, exist_ok=True)
    result = dict(passed=all(checks.values()), checks=checks, seconds=round(time.time() - t0, 1), still=still, slip_map=slip,
                  cases={k: {x: y for x, y in v.items() if x != "trace"} for k, v in r.items()})
    (a.out / "result.json").write_text(json.dumps(result, indent=1))
    (a.out / "traces.json").write_text(json.dumps({k: v["trace"] for k, v in r.items()}))
    for k, ok in checks.items():
        print("PASS" if ok else "FAIL", k)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
