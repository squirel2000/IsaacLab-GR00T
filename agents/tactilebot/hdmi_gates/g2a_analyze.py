"""G2a offline analysis: in-hand pose from the grasp imprint, static-hold force noise, transport slip.

    python g2a_analyze.py [--data var/hdmi_gates/g2a/grasp] [--out var/hdmi_gates/g2a/g2a_report.json]

Each grasp gives two imprint samples (after settle, after the transport move) with their own labels;
both stay in the same group. Splits: leave-one-angle-out (held-out angle value never trained on) and
GroupKFold over grasp configurations (angle x offset). Gates: angle MAE <= 3 deg, offset MAE <= 1 mm.
"""

import argparse
import glob
import json
from pathlib import Path

import numpy as np
from sklearn.model_selection import GroupKFold

import g2_nonlinear as G

ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/g2a"
GATES = {"angle_mae_deg": 3.0, "offset_mae_mm": 1.0}


def load(data: Path):
    rows, eps = [], []
    for p in sorted(glob.glob(str(data / "grasp_*.npy"))):
        s = np.load(p, allow_pickle=True)[0]
        cfg = (s["grasp_rot_cmd"], s["grasp_dx_cmd"])
        for fr, lab in ((s["imprint"], s["label"]), (s["imprint_after"], s["label_after"])):
            rows.append({"x": G.frame_arrays(fr), "angle": lab["rotvec_deg"][1], "offset": lab["offset_mm"][0],
                         "rot": cfg[0], "cfg": cfg, "file": Path(p).name})
        eps.append(s)
    return rows, eps


def noise_summary(eps) -> dict:
    """Static hold with the plug in hand, no external contact: quiet level and chatter of the summed gel force."""
    per = []
    for s in eps:
        F = np.array([np.add(r["Fw_left"], r["Fw_right"]) for r in s["hold"]])
        Ff = np.array([np.add(r["Ff_left"], r["Ff_right"]) for r in s["hold"]])
        n, nf = np.linalg.norm(F, axis=1), np.linalg.norm(Ff, axis=1)
        q = n[n <= 3.0]
        grip = float(np.mean([abs(r["Fw_left"][1]) for r in s["hold"]]))
        per.append({"quiet_median_N": float(np.median(q)) if len(q) else None, "chatter_frac": float((n > 3.0).mean()),
                    "raw_p95_N": float(np.percentile(n, 95)), "raw_max_N": float(n.max()),
                    "filt_p95_N": float(np.percentile(nf, 95)), "grip_N": grip})
    agg = lambda k: [float(np.nanmedian([p[k] for p in per if p[k] is not None])), float(np.nanmax([p[k] for p in per if p[k] is not None]))]
    return {"n": len(per), "median_and_max": {k: agg(k) for k in per[0]}, "frac_episodes_with_chatter": float(np.mean([p["chatter_frac"] > 0.05 for p in per]))}


def slip_summary(eps) -> dict:
    mm = np.array([s["slip"]["slip_mm"] for s in eps])
    deg = np.array([s["slip"]["slip_deg"] for s in eps])
    return {"slip_mm_median": float(np.median(mm)), "slip_mm_max": float(mm.max()),
            "slip_deg_median": float(np.median(deg)), "slip_deg_max": float(deg.max()),
            "n_over_1mm": int((mm > 1).sum()), "n_over_1deg": int((deg > 1).sum())}


def cv(rows, model, kind, split, epochs):
    X = [r["x"] for r in rows]
    y = np.array([[r["angle"], r["offset"]] for r in rows])
    if split == "loao":
        g = np.array([r["rot"] for r in rows])
        folds = [(np.where(g != v)[0], np.where(g == v)[0]) for v in sorted(set(g))]
    else:
        g = np.array([hash(r["cfg"]) for r in rows])
        folds = list(GroupKFold(n_splits=5).split(X, y, g))
    pred = np.zeros_like(y)
    for tr, te in folds:
        p = G.fit_predict(model, [X[i] for i in tr], y[tr], [X[i] for i in te], "reg", kind, epochs)
        pred[te] = np.asarray(p).reshape(len(te), 2)
    err = np.abs(pred - y)
    out = {"angle_mae_deg": float(err[:, 0].mean()), "offset_mae_mm": float(err[:, 1].mean())}
    if split == "loao":
        rot = np.array([r["rot"] for r in rows])
        out["angle_mae_by_rot"] = {str(v): float(err[rot == v, 0].mean()) for v in sorted(set(rot))}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=ROOT / "grasp")
    ap.add_argument("--out", type=Path, default=ROOT / "g2a_report.json")
    ap.add_argument("--epochs", type=int, default=150)
    ap.add_argument("--models", nargs="*", default=["ridge", "gbm", "mlp", "cnn"])
    ap.add_argument("--merge", action="store_true", help="keep the cv entries already in --out")
    a = ap.parse_args()
    rows, eps = load(a.data)
    ang = np.array([r["angle"] for r in rows])
    off = np.array([r["offset"] for r in rows])
    rep = {"gates": GATES, "n_grasps": len(eps), "n_samples": len(rows),
           "label_range": {"angle_deg": [float(ang.min()), float(ang.max())], "offset_mm": [float(off.min()), float(off.max())]},
           "noise": noise_summary(eps), "slip": slip_summary(eps), "cv": {}}
    if a.merge and a.out.exists():
        rep["cv"] = json.load(open(a.out))["cv"]
    print(json.dumps({k: v for k, v in rep.items() if k != "cv"}, indent=1), flush=True)
    for model in a.models:
        for kind in ("tactile", "ft", "both"):
            for split in ("k5", "loao"):
                r = cv(rows, model, kind, split, a.epochs)
                rep["cv"][f"{model}|{kind}|{split}"] = r
                print(model, kind, split, json.dumps(r), flush=True)
    json.dump(rep, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
