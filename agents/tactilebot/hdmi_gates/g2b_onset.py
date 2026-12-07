"""G2b entry-onset detection: causal "has the plug entered yet?" state, onset = first persistent switch.

    conda run -n env_gr00t python hdmi_gates/g2b_onset.py --data var/hdmi_gates/g2b/full --out .../onset.json

The per-step "within 100 ms after the event" classifier in g2b_analyze.py has very few positives and either
misses or floods (seat recall <= 0.37, 11-15). Here every frame after the event is positive (balanced state
label), and an onset is declared when P(entered) > 0.5 for K consecutive frames. Leave-one-grasp-out.

Feature sets (all causal; no plug pose, phase, time or labels enter X):
  tactile   pad marker mean/std, 3x4 depth pooling, raw/filtered gel F/T, gc velocities (as g2b_analyze)
  proprio   + gc descent since first contact [mm], normal force, descent minus gel compliance x force
Baseline rule: descent-minus-compliance > theta (theta and compliance fitted on the training grasps).
"""

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from . import g2b_analyze as G
except ImportError:
    import g2b_analyze as G

CONTACT_N = 3.0   # first contact: normal force change since the probe start [N]
LAG = 6           # frames (12 steps, 0.1 s) for the delta features
K = 3             # consecutive frames above 0.5 to declare an onset


def probe_features(p, rows):
    """Per-frame causal features for one probe (frames = rows with tactile)."""
    x = p["x"]
    markers = x[:, :252].reshape(-1, 2, 63, 2)
    tac = np.concatenate([markers.mean(2).reshape(-1, 4), markers.std(2).reshape(-1, 4), x[:, 252:]], axis=1)
    fz = np.array([np.add(r["Fw_left"], r["Fw_right"])[2] for r in rows])
    gz = np.array([r["gc"][2] for r in rows]) * 1000
    hit = np.flatnonzero(np.abs(fz - fz[0]) > CONTACT_N)
    c = hit[0] if len(hit) else len(rows)
    drop = np.where(np.arange(len(rows)) >= c, gz[min(c, len(rows) - 1)] - gz, 0.0)
    fn = fz - fz[0]
    pro = np.c_[drop, fn]
    def with_delta(a):
        prev = np.vstack([np.repeat(a[:1], LAG, 0), a[:-LAG]]) if len(a) > LAG else np.repeat(a[:1], len(a), 0)
        return np.c_[a, a - prev]
    return with_delta(tac), with_delta(pro), drop, fn


def onset(prob, steps):
    run = 0
    for i, v in enumerate(prob > 0.5):
        run = run + 1 if v else 0
        if run >= K:
            return int(steps[i - K + 1])
    return None


def score(pred, true, dt, tol):
    """One onset per probe: TP within tol steps; a wrong or spurious onset is an FP (and an FN if true)."""
    tp = fp = fn = 0
    timing = []
    for p, t in zip(pred, true):
        if t is not None and p is not None and abs(p - t) <= tol:
            tp += 1
            timing.append((p - t) * dt * 1000)
        else:
            fp += p is not None
            fn += t is not None
    return {"recall": tp / (tp + fn) if tp + fn else None, "precision": tp / (tp + fp) if tp + fp else None,
            "true": tp + fn, "tp": tp, "fp": fp, "tolerance_ms": tol * dt * 1000,
            "timing_median_ms": float(np.median(timing)) if timing else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--kinds", nargs="+", default=["seat", "edge"], choices=list(G.EVENT_DEPTH_M))
    a = ap.parse_args()
    probes, raw = G.load(a.data)
    # Rows per probe: g2b_analyze.load keeps only features; rebuild the matching row list here.
    frames = []
    valid = [s for s in raw if s.get("valid_placement", False)]
    for p, s in zip(probes, valid):
        rows = [r for r in s["trace"] if r["phase"] in G.ACTIVE]
        used, tactile = [], None
        for r in rows:
            tactile = r.get("tactile", tactile)
            if tactile is not None:
                used.append(r)
        assert [r["step"] for r in used] == list(p["steps"]), "probe/row mismatch"
        frames.append(probe_features(p, used))
    groups = np.array([p["group"] for p in probes])
    folds = G.logo_splits(groups)
    dt = probes[0]["dt"]
    report = {"n_probes": len(probes), "K": K, "lag_frames": LAG, "contact_N": CONTACT_N, "results": {}}
    for kind in a.kinds:
        true = [p["events"][kind] for p in probes]
        ys = [(p["steps"] >= t).astype(int) if t is not None else np.zeros(len(p["steps"]), int)
              for p, t in zip(probes, true)]
        res = {}
        for fs in ("tactile", "proprio"):
            for model in ("logreg", "gbm"):
                pred = [None] * len(probes)
                for tr, te in folds:
                    X = np.vstack([np.c_[frames[i][0], frames[i][1]] if fs == "proprio" else frames[i][0] for i in tr])
                    y = np.concatenate([ys[i] for i in tr])
                    w = np.where(y == 1, 0.5 / max(y.mean(), 1e-6), 0.5 / max(1 - y.mean(), 1e-6))
                    est = (make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)) if model == "logreg"
                           else HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=15, min_samples_leaf=20,
                                                               random_state=0))
                    kw = {"logisticregression__sample_weight": w} if model == "logreg" else {"sample_weight": w}
                    est.fit(X, y, **kw)
                    for i in te:
                        Z = np.c_[frames[i][0], frames[i][1]] if fs == "proprio" else frames[i][0]
                        pred[i] = onset(est.predict_proba(Z)[:, 1], probes[i]["steps"])
                res[f"{model}|{fs}"] = {f"tol{t}": score(pred, true, dt, t) for t in (12, 24)}
        # rule: drop - c * fn > theta, (c, theta) grid-fit on training grasps (F1 at tol 12)
        pred = [None] * len(probes)
        grid = [(c, th) for c in (0.0, 0.01, 0.02, 0.03, 0.04) for th in np.arange(0.2, 2.01, 0.1)]
        for tr, te in folds:
            def f1(c, th):
                r = score([onset((frames[i][2] - c * frames[i][3] > th).astype(float), probes[i]["steps"]) for i in tr],
                          [true[i] for i in tr], dt, 12)
                return 2 * r["tp"] / max(2 * r["tp"] + r["fp"] + (r["true"] - r["tp"]), 1)
            c, th = max(grid, key=lambda g: f1(*g))
            for i in te:
                pred[i] = onset((frames[i][2] - c * frames[i][3] > th).astype(float), probes[i]["steps"])
        res["rule|proprio"] = {f"tol{t}": score(pred, true, dt, t) for t in (12, 24)}
        report["results"][kind] = res
        for k, v in res.items():
            print(kind, k, json.dumps({t: {m: (round(x, 3) if isinstance(x, float) else x) for m, x in r.items()}
                                       for t, r in v.items()}), flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
