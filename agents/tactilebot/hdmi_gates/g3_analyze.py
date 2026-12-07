"""G3 paired-policy success readout; CPU only."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

GATES = {"tactile_success": .90, "success_gain": .20}


def wilson(successes, n):
    if not n:
        return None
    z = 1.959963984540054
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [max(0., centre - half), min(1., centre + half)]


def evaluate(episodes):
    result = {}
    for policy in ("tactile", "ft"):
        rows = [e for e in episodes if e["policy"] == policy]
        n = len(rows)
        successes = sum(bool(e.get("success")) and e.get("collection_complete", False) for e in rows)
        forces = {}
        for e in rows:
            for phase, force in e.get("max_force_by_phase_N", {}).items():
                forces[phase] = max(forces.get(phase, 0.), force)
        result[policy] = {"n": n, "successes": successes, "success_rate": successes / n if n else None,
            "wilson95": wilson(successes, n),
            "mean_corrections": float(np.mean([e["corrections"] for e in rows])) if n else None,
            "failures": dict(Counter(e.get("outcome", "incomplete") if e.get("collection_complete") else "incomplete"
                                      for e in rows if not (e.get("success") and e.get("collection_complete")))),
            "force_max_by_phase_N": forces}
    tactile, ft = (result[p]["success_rate"] for p in ("tactile", "ft"))
    gain = tactile - ft if tactile is not None and ft is not None else None
    gates = {"tactile_success": tactile is not None and tactile >= GATES["tactile_success"],
             "success_gain": gain is not None and gain >= GATES["success_gain"] - 1e-12}
    gates["all"] = all(gates.values())
    return {"gates": GATES, "policies": result, "success_gain": gain, "gates_eval": gates}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    paths = sorted({p.resolve() for d in a.data for p in d.rglob("g3_*.npy")})
    episodes = [e for p in paths for e in np.load(p, allow_pickle=True).reshape(-1) if e.get("schema") == "g3-v1"]
    report = evaluate(episodes)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["policies"]), flush=True)
    print("gates", "PASS" if report["gates_eval"]["all"] else "FAIL", json.dumps(report["gates_eval"]), flush=True)


if __name__ == "__main__":
    main()
