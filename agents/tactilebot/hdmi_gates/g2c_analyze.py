"""G2c push-to-bottom + in-hand slip: does tactile add what proprio cannot know?

    conda run -n env_gr00t python hdmi_gates/g2c_analyze.py --data var/hdmi_gates/g2c/eps3 --out .../report.json

G2c v2 (eps 3e-3): aligned pushes bottom out, but low squeeze lets the plug slide into the hand.
Gc travel over-reads tip depth. Leave-one-grasp-out, push frames only; placement never enters learning.

Labels (ground truth, never features):
  depth      plug tip below the slot top [mm] per frame
  slip_mm    inhand z minus first approach inhand z [mm] per frame; negative = into hand, includes shear
  end class  bottomed (end depth >= floor - BOTTOM_MM) / false_bottom (>= ENTRY_MM) / entry_jam (reference)
  slip       residual in-hand axial shift after unloading [mm] (lift_tail vs approach; reference)

Feature sets (causal, per frame):
  proprio   gc travel since first contact, gel normal force, travel minus compliance x force,
            gc lateral drift, commanded gripper opening (the squeeze setpoint is proprio)
  tactile   proprio + marker mean/std per pad and their change since contact, 3x4 depth pooling, gel F/T

Depth/slip MAE gates use all probes, selecting the best tactile model separately for each target.
Clearly-better selects models separately per target at squeeze <= 40 N: both tactile MAEs <= 0.7 x
proprio MAEs, including the travel rule. Rule slip = min(hole_depth_mm - compensated travel, 0);
nominal hole depth is a known spec. Learned depth/slip predictions clip to [-1, hole+1] / [-5, 2] mm.
Coverage needs three grasps per squeeze and four probes with |end slip| >= 0.5 mm. Classes do not gate.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from . import g2b_analyze as G
except ImportError:
    import g2b_analyze as G

CLASSES = ("bottomed", "false_bottom", "entry_jam")
BOTTOM_MM = 0.8   # within this of the floor counts as bottomed
ENTRY_MM = 3.0    # stopped shallower than this is an entry jam
SLIP_MM = 0.15    # residual axial in-hand shift that counts as slip
CONTACT_N = G.CONTACT_N
CLEAR_MM = 1.5    # commanded tip clearance above the slot top at the probe start (hdmi_lab CLEAR)
LOW_SQUEEZE_N = 40
GATES = {"end_depth_mae_mm": 0.5, "end_slip_mae_mm": 0.3, "tactile_mae_ratio": 0.7,
         "grasps_per_squeeze": 3, "slip_coverage_mm": 0.5, "slip_probes": 4}


def end_class(depth, hole):
    return 0 if depth >= hole - BOTTOM_MM else 1 if depth >= ENTRY_MM else 2


def clip_depth(depth, hole):
    return np.clip(depth, -1.0, hole + 1.0)


def clip_slip(slip):
    return np.clip(slip, -5.0, 2.0)


def rule_slip(travel_comp, hole):
    return np.minimum(hole - np.asarray(travel_comp), 0.0)


def inhand(row):
    """Plug position in the gc frame [mm]."""
    g, p = np.asarray(row["gc"]), np.asarray(row["prism"])
    return Rotation.from_quat(np.r_[g[4:7], g[3]]).as_matrix().T @ (p[:3] - g[:3]) * 1000


def probe(sample, group):
    tr = sample["trace"]
    rows = [r for r in tr if r["phase"] == "push"]
    if not rows:
        return None
    top, hole = rows[0]["slot_top_z"], sample["hole_depth_mm"]
    pre = [r for r in tr if r["phase"] == "approach"]
    fz0 = np.add(pre[0]["Fw_left"], pre[0]["Fw_right"])[2] if pre else 0.0
    inhand0 = inhand(pre[0])[2] if pre else None
    tactile, previous, base, X, P, depth, slip_mm = None, None, None, [], [], [], []
    fz_all = np.array([np.add(r["Fw_left"], r["Fw_right"])[2] for r in rows]) - fz0
    hit = np.flatnonzero(np.abs(fz_all) > CONTACT_N)
    c = hit[0] if len(hit) else len(rows)
    # Travel from the commanded probe start (tip CLEAR_MM above the slot top), not from first contact: at low wall
    # friction (eps 3e-3) the plug slides 3-4 mm in before the load passes CONTACT_N (s4 q20: travel 6.3 vs 11.3 mm).
    gz0 = (pre[0] if pre else rows[0])["gc"][2] * 1000
    gxy0 = np.asarray(rows[0]["gc"][:2]) * 1000
    opened = (sample.get("grip") or {}).get("opened_um", 0.0) / 1000  # commanded gripper opening [mm]
    for i, r in enumerate(rows):
        tactile = r.get("tactile", tactile)
        if tactile is None:
            previous = r
            continue
        x = G.frame_features(r, tactile, previous)
        mk = x[:252].reshape(2, 63, 2)
        stats = np.r_[mk.mean(1).ravel(), mk.std(1).ravel()]
        if base is None or i <= c:
            base = stats
        fn = fz_all[i]
        travel = gz0 - r["gc"][2] * 1000 - CLEAR_MM
        pro = np.r_[travel, fn, travel - 0.022 * fn, np.asarray(r["gc"][:2]) * 1000 - gxy0, opened]
        P.append(pro)
        X.append(np.r_[pro, stats, stats - base, x[252:]])
        depth.append((top - r["plug_min_z"]) * 1000)
        slip_mm.append(inhand(r)[2] - inhand0 if inhand0 is not None else np.nan)
        previous = r
    if not depth:
        return None
    depth = np.array(depth)
    end = depth[-1]
    cls = end_class(end, hole)
    tail = [r for r in tr if r["phase"] == "lift_tail"]
    slip = float(inhand(tail[-1])[2] - inhand(pre[0])[2]) if tail and pre else None
    return {"P": np.array(P), "X": np.array(X), "depth": depth, "cls": cls, "slip": slip, "group": group,
            "slip_mm": np.array(slip_mm), "end_slip": float(slip_mm[-1]) if inhand0 is not None else None,
            "state": sample["state"], "squeeze": (sample.get("grip") or {}).get("target_N", 100.0),
            "end_depth": float(end), "end_travel": float(P[-1][0]), "hole_mm": float(hole)}


def load(dirs):
    probes = []
    for d in dirs:
        for path in sorted(Path(d).glob("g2b_*.npy")):
            for s in np.load(path, allow_pickle=True).reshape(-1):
                if s.get("schema") != "g2c-v1" or not s.get("valid_placement", False):
                    continue
                p = probe(s, str(path.resolve()))
                if p is not None:
                    probes.append(p)
    return probes


def coverage(probes):
    levels = sorted(set(p["squeeze"] for p in probes))
    counts = {str(s): len({p["group"] for p in probes if p["squeeze"] == s}) for s in levels}
    classes = {c: sum(p["cls"] == i for p in probes) for i, c in enumerate(CLASSES)}
    n_slip = sum(p["end_slip"] is not None and abs(p["end_slip"]) >= GATES["slip_coverage_mm"] for p in probes)
    return {"grasps_per_squeeze": counts, "class_counts": classes, "n_slip_probes": n_slip,
            "pass": bool(counts) and min(counts.values()) >= GATES["grasps_per_squeeze"]
                    and n_slip >= GATES["slip_probes"]}


def best_models(results, metric="end_depth_mae_mm"):
    best = {}
    for fs in ("proprio", "tactile"):
        names = [k for k, v in results.items() if k.split("|")[1].startswith(fs)
                 and v.get(metric) is not None and np.isfinite(v[metric])]
        best[fs] = min(names, key=lambda k: results[k][metric]) if names else None
    return best


def evaluate_gates(results, covered):
    """Select depth and slip models separately; compare only low-squeeze probes for C."""
    low = {k: v.get("low_squeeze", {}) for k, v in results.items()}
    selected, low_selected, raw, low_raw, gains = {}, {}, {}, {}, {}
    for target in ("depth", "slip"):
        metric = f"end_{target}_mae_mm"
        selected[target] = best_models(results, metric)
        low_selected[target] = best_models(low, metric)
        for fs in ("proprio", "tactile"):
            raw[f"{fs}_{metric}"] = results.get(selected[target][fs], {}).get(metric)
            low_raw[f"{fs}_{metric}"] = low.get(low_selected[target][fs], {}).get(metric)
        pro, tac = (low_raw[f"{fs}_{metric}"] for fs in ("proprio", "tactile"))
        gains[f"{target}_gain"] = pro is not None and tac is not None and tac <= GATES["tactile_mae_ratio"] * pro
    flags = {"coverage": bool(covered),
             "end_depth": raw["tactile_end_depth_mae_mm"] is not None
                          and raw["tactile_end_depth_mae_mm"] <= GATES["end_depth_mae_mm"],
             "end_slip": raw["tactile_end_slip_mae_mm"] is not None
                         and raw["tactile_end_slip_mae_mm"] <= GATES["end_slip_mae_mm"],
             "clearly_better": all(gains.values())}
    flags["all"] = all(flags.values())
    return flags | raw | gains | {"best_models": selected["depth"], "best_slip_models": selected["slip"],
        "low_squeeze": {"max_N": LOW_SQUEEZE_N, "best_models": low_selected["depth"],
                        "best_slip_models": low_selected["slip"]} | low_raw}


def metrics(probes, end_err, cls_pred, frame_err=None, slip_err=None, slip_frame_err=None):
    true, pred = np.array([p["cls"] for p in probes]), np.array(cls_pred)
    fb = true != 2
    err = np.asarray(end_err)
    low = np.array([p["squeeze"] <= LOW_SQUEEZE_N for p in probes])
    low_fb = low & fb
    se = np.asarray(slip_err if slip_err is not None else [None] * len(probes), dtype=float)
    valid = np.isfinite(se)
    return {"end_depth_mae_mm": float(err.mean()), "end_depth_max_mm": float(err.max()),
            "frame_depth_mae_mm": float(np.concatenate(frame_err).mean()) if frame_err else None,
            "end_slip_mae_mm": float(se[valid].mean()) if valid.any() else None,
            "end_slip_max_mm": float(se[valid].max()) if valid.any() else None,
            "frame_slip_mae_mm": float(np.concatenate(slip_frame_err).mean()) if slip_frame_err else None,
            "n_slip_probes": int(valid.sum()),
            "end_class_accuracy": float((pred == true).mean()),
            "bottom_vs_false_accuracy": float((pred[fb] == true[fb]).mean()) if fb.any() else None,
            "bottom_vs_false_majority_accuracy": float(np.bincount(true[fb], minlength=2).max() / fb.sum()) if fb.any() else None,
            "low_squeeze": {"n_probes": int(low.sum()),
                "end_depth_mae_mm": float(err[low].mean()) if low.any() else None,
                "end_slip_mae_mm": float(se[low & valid].mean()) if (low & valid).any() else None,
                "n_slip_probes": int((low & valid).sum()),
                "bottom_vs_false_accuracy": float((pred[low_fb] == true[low_fb]).mean()) if low_fb.any() else None,
                "bottom_vs_false_majority_accuracy": float(np.bincount(true[low_fb], minlength=2).max() / low_fb.sum()) if low_fb.any() else None},
            "confusion": [[int(((true == t) & (pred == q)).sum()) for q in range(3)] for t in range(3)],
            "end_depth_by_squeeze": {str(s): {"n_probes": sum(p["squeeze"] == s for p in probes),
                "mae_mm": float(err[[p["squeeze"] == s for p in probes]].mean())}
                for s in sorted(set(p["squeeze"] for p in probes))},
            "end_slip_by_squeeze": {str(s): {"n_probes": int(sum(p["squeeze"] == s for p in probes)),
                "n_labeled": int((valid & [p["squeeze"] == s for p in probes]).sum()),
                "mae_mm": float(se[valid & [p["squeeze"] == s for p in probes]].mean())
                          if (valid & [p["squeeze"] == s for p in probes]).any() else None}
                for s in sorted(set(p["squeeze"] for p in probes))}}


def evaluate(probes):
    groups = np.array([p["group"] for p in probes])
    folds = G.logo_splits(groups) if len(set(groups)) >= 2 else []
    report = {"gates": GATES, "n_probes": len(probes), "n_grasps": len(set(groups)),
              "probes": [{k: p[k] for k in ("state", "squeeze", "end_depth", "end_travel", "end_slip", "slip", "hole_mm")}
                         | {"class": CLASSES[p["cls"]]} for p in probes],
              "coverage": coverage(probes), "learning_skipped": not bool(folds), "results": {}}
    report["class_counts"] = report["coverage"]["class_counts"]
    binary_counts = [report["class_counts"][c] for c in CLASSES[:2]]
    report["bottom_vs_false_majority_accuracy"] = max(binary_counts) / sum(binary_counts) if sum(binary_counts) else None
    for fs, key in (("proprio", "P"), ("tactile", "X")):
        for model in ("ridge", "gbm"):
            if not folds:
                continue
            end_err, frame_err, cls_pred = [None] * len(probes), [], [None] * len(probes)
            slip_err, slip_frame_err = [None] * len(probes), []
            for tr, te in folds:
                Xtr = np.vstack([probes[i][key] for i in tr])
                for target in ("depth", "slip_mm"):
                    ytr = np.concatenate([probes[i][target] for i in tr])
                    valid = np.isfinite(ytr)
                    if not valid.any():
                        continue
                    reg = (make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 6, 17))) if model == "ridge"
                           else HistGradientBoostingRegressor(max_iter=200, max_leaf_nodes=15, min_samples_leaf=20,
                                                              random_state=0))
                    reg.fit(Xtr[valid], ytr[valid])
                    for i in te:
                        pred = reg.predict(probes[i][key])
                        d = clip_depth(pred, probes[i]["hole_mm"]) if target == "depth" else clip_slip(pred)
                        if target == "depth":
                            frame_err.append(np.abs(d - probes[i][target]))
                            end_err[i] = float(abs(d[-1] - probes[i][target][-1]))
                        else:
                            finite = np.isfinite(probes[i][target])
                            if finite.any():
                                slip_frame_err.append(np.abs(d[finite] - probes[i][target][finite]))
                            if finite[-1]:
                                slip_err[i] = float(abs(d[-1] - probes[i][target][-1]))
                # end class from the final frame of each probe
                E = np.stack([probes[i][key][-1] for i in tr])
                yc = np.array([probes[i]["cls"] for i in tr])
                if len(set(yc)) > 1:
                    clf = (make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000,
                                                                              class_weight="balanced"))
                           if model == "ridge" else HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=7,
                                                                                    min_samples_leaf=3,
                                                                                    random_state=0))
                    clf.fit(E, yc)
                for i in te:
                    cls_pred[i] = int(clf.predict(probes[i][key][-1:])[0]) if len(set(yc)) > 1 else int(yc[0])
            report["results"][f"{model}|{fs}"] = metrics(probes, end_err, cls_pred, frame_err, slip_err, slip_frame_err)
    if probes:
        rule = [p["P"][-1][2] for p in probes]
        report["results"]["rule|proprio_travel"] = metrics(
            probes, [abs(d - p["end_depth"]) for d, p in zip(rule, probes)],
            [end_class(d, p["hole_mm"]) for d, p in zip(rule, probes)],
            slip_err=[float(abs(rule_slip(d, p["hole_mm"]) - p["end_slip"])) if p["end_slip"] is not None else None
                      for d, p in zip(rule, probes)])
    slips = [p["slip"] for p in probes if p["slip"] is not None]
    report["slip"] = {"n_slip": int(sum(s < -SLIP_MM for s in slips)), "threshold_mm": SLIP_MM,
                      "values_mm": [round(s, 3) for s in slips]}
    report["gates_eval"] = evaluate_gates(report["results"], report["coverage"]["pass"])
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    report = evaluate(load(a.data))
    for k, v in report["results"].items():
        print(k, json.dumps({m: (round(x, 3) if isinstance(x, float) else x) for m, x in v.items()}), flush=True)
    print("classes", report["class_counts"], "slip", report["slip"]["n_slip"], "/", len(report["slip"]["values_mm"]), flush=True)
    print("gates", "PASS" if report["gates_eval"]["all"] else "FAIL",
          json.dumps(report["gates_eval"]), "coverage", json.dumps(report["coverage"]), flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
