"""G2b CPU-only, causal tactile/F/T readout with LOGO or an external test directory.

    conda run -n env_gr00t python hdmi_gates/g2b_analyze.py --data ... --out ...

Only tactile, raw/filtered gel wrench, and *relative* gripper motion enter X.
Geometry, phase, time, commanded trajectory and event/state labels never enter X.
A file is one grasp. All its probes and overlapping event windows stay together.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge, RidgeClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from .g2_nonlinear import marker_grid
except ImportError:
    from g2_nonlinear import marker_grid

STATES = ("aligned", "tilted", "partially_aligned", "off_hole")
# 11-15: the 4-state gate became 3 classes (aligned/tilted/offset) + |offset| regression. Partial (1 mm) vs
# off-hole (3 mm) both rest one rim on the top with a similar torque arm; the expert moves by the estimate and
# re-probes instead (a 1 mm offset then seats). The 4-state accuracy is still reported.
GATES = {"state3_accuracy": 0.85, "offset_mae_mm": 0.6, "event_recall": 0.9,
         "direction_median_deg": 30.0, "direction_8way_accuracy": 0.7,
         "probe_force_N": 15.0, "push_force_N": 15.0}  # probe gate raised from 10 N on 11-15 (lateral shear)
FEATURE_DIM = 252 + 24 + 24 + 8
ACTIVE = {"approach", "rock", "dither", "push"}
WITHDRAW = {"unload", "retouch", "lift", "unjam", "lift_tail"}  # recovery/withdrawal: audited, never learned
# Two entry events (11-15): the 0.3 mm crossing mostly fired when a tilted/offset edge dipped into the slot
# during approach/dither (55/59 outside push). "edge" keeps it (reported). "seat" (gated) = the plug sinks
# >= 1 mm after first contact: a lowest-point depth of 1 mm also fired on tilted corners that already hung
# 0.5-1.8 mm in the slot at contact while the face still sat on the top (17/41, none detectable).
EVENT_DEPTH_M = {"seat": 0.001, "edge": 0.0003}
CONTACT_N = 3.0  # first contact: summed gel normal force change since the probe start [N]
SAFETY_N = 17.0  # recovery/withdrawal travel cap; flagged in the audit only, not a G2b gate


def frame_features(row, tactile, previous=None):
    """Sorted markers, 3x4 depth pooling per pad, raw/filtered F/T, gc velocities.

    Missing tactile at odd steps uses the preceding sample only. No interpolation
    from the future. Units: gc translation mm/s, angular motion rad/s.
    """
    mk = np.concatenate([marker_grid(tactile[s]["marker"]).ravel() for s in ("left", "right")])
    pd = []
    for side in ("left", "right"):
        a = np.asarray(tactile[side]["press_depth_ds"], dtype=float)
        if a.shape != (30, 40):
            raise ValueError(f"Expected 30x40 depth, got {a.shape}")
        pd.extend(a.reshape(3, 10, 4, 10).mean((1, 3)).ravel())
    ft = np.concatenate([np.asarray(row[f"{key}_{s}"], float)
                         for key in ("Fw", "Tw", "Ff", "Tf") for s in ("left", "right")])
    motion = np.zeros(8)
    if previous is not None:
        dt = row["time_s"] - previous["time_s"]
        if dt <= 0:
            raise ValueError("Non-increasing trace times")
        v = (np.asarray(row["gc"][:3]) - previous["gc"][:3]) * 1000 / dt
        q0, q1 = (Rotation.from_quat(np.roll(r["gc"][3:], -1)) for r in (previous, row))
        w = (q1 * q0.inv()).as_rotvec() / dt
        motion = np.r_[v, np.linalg.norm(v), w, np.linalg.norm(w)]
    x = np.r_[mk, pd, ft, motion].astype(np.float32)
    if x.shape != (FEATURE_DIM,) or not np.isfinite(x).all():
        raise ValueError("Invalid sensor feature vector")
    return x


def crossing_step(rows, depth):
    """First persistent crossing of the plug's lowest point below slot top - depth (3 rows), after a row above."""
    for i in range(1, len(rows) - 2):
        top = rows[i].get("slot_top_z")
        if top is None:
            return None
        if rows[i - 1]["plug_min_z"] >= top - depth and all(r["plug_min_z"] < top - depth for r in rows[i:i + 3]):
            return rows[i]["step"]
    return None


def sink_step(rows, depth=EVENT_DEPTH_M["seat"]):
    """First row from which the plug origin stays >= depth below its height at first contact (3 rows)."""
    fz = np.array([np.add(r["Fw_left"], r["Fw_right"])[2] for r in rows])
    hit = np.flatnonzero(np.abs(fz - fz[0]) > CONTACT_N)
    if not len(hit):
        return None
    z0 = rows[hit[0]]["prism"][2]
    for i in range(hit[0] + 1, len(rows) - 2):
        if all(z0 - r["prism"][2] >= depth for r in rows[i:i + 3]):
            return rows[i]["step"]
    return None


def trace_features(rows):
    """Causal sensor history shared by offline loading and G3 inference."""
    tactile, previous, xx, used = None, None, [], []
    for r in rows:
        if r["phase"] not in ACTIVE:
            continue
        tactile = r.get("tactile", tactile)
        if tactile is not None:
            xx.append(frame_features(r, tactile, previous))
            used.append(r)
        previous = r
    return np.asarray(xx, dtype=np.float32).reshape(-1, FEATURE_DIM), used


def load(data):
    """Return usable probe sequences plus every raw probe for force/completeness audits."""
    probes, raw = [], []
    for path in sorted(Path(data).rglob("g2b_*.npy")):
        for index, sample in enumerate(np.load(path, allow_pickle=True).reshape(-1)):
            raw.append(sample)
            if sample.get("schema") not in ("g2b-v1", "g2b-v2"):
                raise ValueError(f"Unsupported G2b schema in {path}")
            if not sample.get("valid_placement", False):
                continue
            rows = [r for r in sample["trace"] if r["phase"] in ACTIVE]
            xx, used = trace_features(rows)
            if len(xx) < 2:
                continue
            probes.append({"x": np.stack(xx), "steps": np.array([r["step"] for r in used]),
                           "times": np.array([r["time_s"] for r in used]),
                           "phases": np.array([r["phase"] for r in used]),
                           "state": STATES.index(sample["state"]), "offset": np.asarray(sample["offset_mm"], float),
                           "event_step": sample["event_step"],
                           "events": {"seat": sink_step(rows),
                                      "edge": crossing_step(rows, EVENT_DEPTH_M["edge"])
                                      if "slot_top_z" in rows[0] else sample["event_step"]},
                           "group": str(path.resolve()),
                           "probe": index, "dt": sample["dt"], "outcome": sample["outcome"]})
    return probes, raw


def fixed_sequence(x, length):
    """Preserve chronology; left pad short histories, decimate long state sequences."""
    if len(x) >= length:
        return x[np.linspace(0, len(x) - 1, length).astype(int)]
    return np.concatenate([np.repeat(x[:1], length - len(x), axis=0), x])


def summary_features(x):
    """Two ordered windows, each with mean, standard deviation and endpoint change."""
    return np.stack([np.concatenate([np.r_[b.mean(0), b.std(0), b[-1] - b[0]]
                                    for b in np.array_split(a, 2)]) for a in x])


def logo_splits(groups):
    groups = np.asarray(groups)
    if len(set(groups)) < 2:
        raise ValueError("Leave-one-grasp-out needs at least two grasp files")
    return list(LeaveOneGroupOut().split(np.zeros(len(groups)), groups=groups))


def fit_predict(model, train, y, test, classification, epochs=60):
    """Fit normalization on training windows only. CNN runs exclusively on CPU."""
    if classification and len(np.unique(y)) == 1:
        return np.full(len(test), y[0])
    if model != "cnn":
        X, Z = summary_features(train), summary_features(test)
        if model == "ridge":
            estimator = RidgeClassifier(alpha=10, class_weight="balanced") if classification else Ridge(alpha=10)
        elif model == "gbm":
            estimator = (HistGradientBoostingClassifier if classification else HistGradientBoostingRegressor)(
                max_iter=80, max_leaf_nodes=15, min_samples_leaf=5, random_state=0)
        elif model == "mlp":
            estimator = (MLPClassifier if classification else MLPRegressor)(
                hidden_layer_sizes=(64, 32), max_iter=max(epochs, 2), random_state=0)
        else:
            raise ValueError(model)
        if not classification and y.ndim == 2 and model == "gbm":
            return np.column_stack([make_pipeline(StandardScaler(), HistGradientBoostingRegressor(
                max_iter=80, max_leaf_nodes=15, min_samples_leaf=5, random_state=0)).fit(X, y[:, j]).predict(Z)
                                    for j in range(y.shape[1])])
        return make_pipeline(StandardScaler(), estimator).fit(X, y).predict(Z)
    import torch
    from torch import nn
    torch.manual_seed(0)
    torch.set_num_threads(4)
    mu, sd = train.mean((0, 1)), train.std((0, 1)) + 1e-5
    X = torch.tensor((train - mu) / sd, dtype=torch.float32).transpose(1, 2)
    Z = torch.tensor((test - mu) / sd, dtype=torch.float32).transpose(1, 2)
    classes = np.unique(y) if classification else None
    target = torch.tensor(np.searchsorted(classes, y), dtype=torch.long) if classification else torch.tensor(y, dtype=torch.float32)
    outputs = len(classes) if classification else y.shape[1]
    net = nn.Sequential(nn.Conv1d(train.shape[-1], 32, 5, padding=2), nn.ReLU(),
                        nn.Conv1d(32, 32, 3, padding=1), nn.ReLU(), nn.AdaptiveAvgPool1d(1),
                        nn.Flatten(), nn.Linear(32, outputs)).cpu()
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-3)
    if classification:
        counts = np.bincount(np.searchsorted(classes, y), minlength=len(classes))
        loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(len(y) / (len(classes) * counts), dtype=torch.float32))
    else:
        loss_fn = nn.MSELoss()
    for _ in range(epochs):
        for ix in torch.randperm(len(X)).split(128):
            opt.zero_grad()
            loss = loss_fn(net(X[ix]), target[ix])
            loss.backward()
            opt.step()
    net.eval()
    with torch.no_grad():
        pred = torch.cat([net(b) for b in Z.split(256)]).numpy()
    return classes[pred.argmax(1)] if classification else pred


def force_stats(raw):
    phases = defaultdict(list)
    for s in raw:
        for r in s["trace"]:
            f = np.linalg.norm(np.add(r["Fw_left"], r["Fw_right"]))
            nf = np.linalg.norm(np.add(r["Ff_left"], r["Ff_right"]))
            phases[r["phase"]].append((f, nf))
    result = {}
    for phase, values in sorted(phases.items()):
        a = np.asarray(values)
        result[phase] = {"n_steps": len(a), "raw_max_N": float(a[:, 0].max()),
                         "raw_p95_N": float(np.percentile(a[:, 0], 95)),
                         "filtered_p95_N": float(np.percentile(a[:, 1], 95)),
                         "steps_over_cap": int((a[:, 0] > (GATES["push_force_N"] if phase == "push" else GATES["probe_force_N"])).sum())}
    return result


def release_step(norm, below=2.0, hold=24):
    """First index after which |F| stays < `below` N for `hold` steps (0.2 s) to the end of the trace."""
    ok = np.asarray(norm) < below
    for i in range(len(ok)):
        if ok[i:].all() and len(ok) - i >= hold:
            return i
    return None


def withdrawal_audit(raw):
    """Per-probe withdrawal and recovery loads; a lift maximum alone is mostly push preload carried over.

    Signed normal = world-z of the summed (tared) gel force: + compression, - extraction resistance.
    Flags any recovery/withdrawal step over SAFETY_N and lifts that never release; report only.
    """
    per = []
    for s in raw:
        rows = s["trace"]
        lift = [i for i, r in enumerate(rows) if r["phase"] in ("lift", "lift_tail")]
        rec = [r for r in rows if r["phase"] in WITHDRAW]
        F = lambda r: np.add(r["Fw_left"], r["Fw_right"])
        e = {"state": s["state"], "seed": s.get("seed"), "grasp_rot": s.get("grasp_rot_cmd"), "outcome": s.get("outcome"),
             "entry": s["event_step"] is not None, "withdraw": s.get("withdraw"),
             "recovery_max_N": max([float(np.linalg.norm(F(r))) for r in rec] + [0.0])}
        if lift:
            f = np.array([F(rows[i]) for i in lift])
            n = np.linalg.norm(f, axis=1)
            k = release_step(n)
            pre = float(np.linalg.norm(F(rows[lift[0] - 1]))) if lift[0] > 0 else None
            e.update({"pre_lift_N": pre, "lift_max_N": float(n.max()), "lift_peak_step": int(n.argmax()),
                      "compress_peak_N": float(max(f[:, 2].max(), 0)), "extract_peak_N": float(max(-f[:, 2].min(), 0)),
                      "release_s": None if k is None else k * s.get("dt", 1 / 120), "end_N": float(n[-1]),
                      "end_gap_mm": (rows[lift[-1]]["plug_min_z"] - rows[lift[-1]]["slot_top_z"]) * 1000
                      if "slot_top_z" in rows[lift[-1]] else None})
        e["flags"] = ([f"recovery>{SAFETY_N:g}N"] if e["recovery_max_N"] > SAFETY_N else []) + \
                     (["not_released"] if lift and e["release_s"] is None else [])
        per.append(e)
    med = lambda k, sel: float(np.median([e[k] for e in sel if e.get(k) is not None])) if any(
        e.get(k) is not None for e in sel) else None
    groups = {"entry": [e for e in per if e["entry"]], "no_entry": [e for e in per if not e["entry"]]}
    summary = {g: {"n": len(sel), **{f"median_{k}": med(k, sel) for k in
                                    ("pre_lift_N", "lift_max_N", "extract_peak_N", "release_s", "end_N")},
                   "n_not_released": sum("not_released" in e["flags"] for e in sel)} for g, sel in groups.items()}
    return {"summary": summary, "n_flagged": sum(bool(e["flags"]) for e in per),
            "flagged": [e for e in per if e["flags"]], "probes": per}


def event_metrics(probes, labels, predictions, probe_ids, indices, tolerance_steps=12, kind="seat"):
    """Per-step scores plus one-to-one onset matches (100 ms default @120 Hz).

    Collapse contiguous positive predictions into onsets. Extra onsets are false
    positives, including those in no-event probes. Never choose the closest peak
    after consulting the ground truth. Timing is signed predicted-minus-true.
    """
    precision, recall, _, _ = precision_recall_fscore_support(labels, predictions, average="binary", zero_division=0)
    tp, fp, fn, timing = 0, 0, 0, []
    for pi, p in enumerate(probes):
        sel = np.where(probe_ids == pi)[0]
        pred = predictions[sel].astype(bool)
        onset = sel[pred & ~np.r_[False, pred[:-1]]]
        steps = [int(p["steps"][indices[i]]) for i in onset]
        true = p["events"][kind]
        match = next((s for s in steps if true is not None and abs(s - true) <= tolerance_steps), None)
        if match is not None:
            tp += 1
            timing.append((match - true) * p["dt"] * 1000)
        fp += len(steps) - int(match is not None)
        fn += int(true is not None and match is None)
    return {"step_precision": float(precision), "step_recall": float(recall),
            "recall": tp / (tp + fn) if tp + fn else None,
            "precision": tp / (tp + fp) if tp + fp else None,
            "true_events": tp + fn, "matched_events": tp, "false_onsets": fp,
            "timing_median_ms": float(np.median(timing)) if timing else None,
            "timing_mae_ms": float(np.mean(np.abs(timing))) if timing else None,
            "tolerance_steps": tolerance_steps}


def evaluate_gates(metrics, forces, coverage=True):
    state, mae = metrics.get("state3_accuracy"), metrics.get("offset_mae_mm")
    event = (metrics.get("event") or {}).get("recall")
    deg, acc = metrics.get("direction_median_deg"), metrics.get("direction_8way_accuracy")
    probe = [s["raw_max_N"] for k, s in forces.items() if k in ACTIVE - {"push"}]
    push = forces.get("push", {}).get("raw_max_N")
    gates = {"coverage": bool(coverage), "state3": state is not None and state >= GATES["state3_accuracy"],
             "offset": mae is not None and mae <= GATES["offset_mae_mm"],
             "event": event is not None and event >= GATES["event_recall"],
             "direction": (deg is not None and deg <= 30) or (acc is not None and acc >= 0.7),
             "probe_force": bool(probe) and max(probe) <= GATES["probe_force_N"],
             "push_force": push is not None and push <= GATES["push_force_N"]}
    gates["all"] = all(gates.values())
    return gates


def evaluate(probes, model, epochs=60, length=32, event_stride=2, tolerance_steps=12, events=True, test_probes=None):
    """State/direction/offset use pre-push sequences; external tests never enter fitting."""
    n_train = len(probes) if test_probes is not None else 0
    if test_probes is not None:
        if not probes or not test_probes:
            raise ValueError("Train and test probes must be nonempty")
        if {p["group"] for p in probes} & {p["group"] for p in test_probes}:
            raise ValueError("Train/test grasp files overlap")
        probes = list(probes) + list(test_probes)
    groups = np.array([p["group"] for p in probes])
    folds = [(np.arange(n_train), np.arange(n_train, len(probes)))] if n_train else logo_splits(groups)
    X = np.stack([fixed_sequence(p["x"][p["phases"] != "push"], length) for p in probes])
    y = np.array([p["state"] for p in probes])
    y3 = np.minimum(y, 2)  # aligned, tilted, offset (partial or off-hole)
    pred, pred3 = np.full(len(probes), -1), np.full(len(probes), -1)
    mag = np.full(len(probes), np.nan)
    dp = np.full((len(probes), 2), np.nan)
    direction = np.isin(y, (2, 3))
    offset = np.stack([p["offset"] for p in probes])
    norms = np.linalg.norm(offset, axis=1, keepdims=True)
    target = -offset / np.maximum(norms, 1e-9)
    ex, eys, eg, ep, ei = [], {k: [] for k in EVENT_DEPTH_M}, [], [], []
    for pi, p in enumerate(probes if events else []):
        # Event windows can outnumber probes by thousands: retain per-pad marker
        # mean/std plus depth/F/T/motion (64 channels), rather than duplicating 252 markers.
        markers = p["x"][:, :252].reshape(-1, 2, 63, 2)
        event_x = np.concatenate([markers.mean(2).reshape(-1, 4), markers.std(2).reshape(-1, 4),
                                  p["x"][:, 252:]], axis=1)
        for i in range(0, len(p["x"]), event_stride):
            ex.append(fixed_sequence(event_x[max(0, i - length + 1):i + 1], length))
            # Detect entry onset within a trailing 100 ms interval, not the inserted plateau.
            for k, ey in eys.items():
                delta = p["steps"][i] - p["events"][k] if p["events"][k] is not None else -1
                ey.append(int(0 <= delta <= tolerance_steps))
            eg.append(p["group"])
            ep.append(pi)
            ei.append(i)
    EX, EG, EP, EI = (np.stack(ex), np.array(eg), np.array(ep), np.array(ei)) if events else (None,) * 4
    EY = {k: np.array(v) for k, v in eys.items()}
    e_pred = {k: np.zeros(len(EG), dtype=int) for k in EY} if events else {}
    fold_report = []
    for tr, te in folds:
        pred[te] = fit_predict(model, X[tr], y[tr], X[te], True, epochs)
        pred3[te] = fit_predict(model, X[tr], y3[tr], X[te], True, epochs)
        dtr, dte = tr[direction[tr]], te[direction[te]]
        if len(dtr) and len(dte):
            dp[dte] = fit_predict(model, X[dtr], target[dtr], X[dte], False, epochs)
            mag[dte] = np.ravel(fit_predict(model, X[dtr], norms[dtr], X[dte], False, epochs))
        held = groups[te[0]]
        etr, ete = ((np.where(EP < n_train)[0], np.where(EP >= n_train)[0]) if n_train else
                    (np.where(EG != held)[0], np.where(EG == held)[0])) if events else ([], [])
        for k in EY if events else []:
            e_pred[k][ete] = fit_predict(model, EX[etr], EY[k][etr], EX[ete], True, epochs)
        fold_report.append({"held_out_grasp": held if not n_train else None,
                            "train_probes": len(tr), "test_probes": len(te)})
    if n_train:
        if events:
            sel = EP >= n_train
            EY = {k: v[sel] for k, v in EY.items()}
            e_pred = {k: v[sel] for k, v in e_pred.items()}
            EP, EI = EP[sel] - n_train, EI[sel]
        probes = probes[n_train:]
        y, y3, pred, pred3 = (a[n_train:] for a in (y, y3, pred, pred3))
        mag, dp, direction, norms, target = (a[n_train:] for a in (mag, dp, direction, norms, target))
    ok = direction & np.isfinite(dp).all(1)
    angle = np.arctan2(target[ok, 1], target[ok, 0])
    guessed = np.arctan2(dp[ok, 1], dp[ok, 0])
    err = np.abs(np.rad2deg(np.angle(np.exp(1j * (guessed - angle)))))
    bins = lambda a: (np.floor((a + np.pi / 8) / (np.pi / 4)).astype(int) % 8)
    gap = np.abs(mag - norms[:, 0])[direction & np.isfinite(mag)]
    return {"state3_accuracy": float(accuracy_score(y3, pred3)),
            "state3_confusion": confusion_matrix(y3, pred3, labels=range(3)).tolist(),
            "offset_mae_mm": float(gap.mean()) if len(gap) else None,
            "offset_estimate_median_mm": {s: float(np.median(mag[(y == i) & np.isfinite(mag)]))
                                          if np.any((y == i) & np.isfinite(mag)) else None for i, s in ((2, STATES[2]), (3, STATES[3]))},
            "state_accuracy": float(accuracy_score(y, pred)),
            "state_confusion": confusion_matrix(y, pred, labels=range(4)).tolist(),
            "state_accuracy_by_class": {s: float(np.mean(pred[y == i] == i)) if np.any(y == i) else None
                                        for i, s in enumerate(STATES)},
            "direction_median_deg": float(np.median(err)) if len(err) else None,
            "direction_8way_accuracy": float(np.mean(bins(angle) == bins(guessed))) if len(err) else None,
            "direction_n": int(ok.sum()),
            "event": event_metrics(probes, EY["seat"], e_pred["seat"], EP, EI, tolerance_steps, "seat") if events else None,
            "event_edge": event_metrics(probes, EY["edge"], e_pred["edge"], EP, EI, tolerance_steps, "edge") if events else None,
            "folds": fold_report}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--test-data", type=Path, help="train on all --data grasps, evaluate only this directory")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--models", nargs="+", choices=("ridge", "gbm", "mlp", "cnn"), default=["ridge", "gbm", "mlp", "cnn"])
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--sequence-length", type=int, default=32)
    ap.add_argument("--event-stride", type=int, default=2)
    ap.add_argument("--event-tolerance-steps", type=int, default=12)
    ap.add_argument("--onset", type=Path, help="g2b_onset.py report: gate the seat event on its onset detector")
    ap.add_argument("--onset-method", default="rule|proprio")
    ap.add_argument("--no-window-events", action="store_true", help="skip the slow per-step event classifier")
    a = ap.parse_args()
    if a.sequence_length < 2 or a.event_stride < 1 or a.epochs < 1 or a.event_tolerance_steps < 0:
        ap.error("length >= 2, stride/epochs >= 1 and tolerance >= 0 required")
    probes, raw = load(a.data)
    if not probes:
        ap.error("No valid G2b probes with tactile sequences")
    training = None
    if a.test_data:
        if a.onset:
            ap.error("--test-data cannot reuse a cached --onset report")
        training = probes
        probes, raw = load(a.test_data)
        if not probes:
            ap.error("No valid test probes")
    else:
        logo_splits([p["group"] for p in probes])
    forces = force_stats(raw)
    audit = withdrawal_audit(raw)
    coverage = (set(p["state"] for p in probes) == set(range(4))
                and any(p["events"]["seat"] is not None for p in probes)
                and any(p["events"]["seat"] is None for p in probes)
                and all(p["outcome"] != "cap" for p in probes)
                and len(probes) == len(raw)
                and all(s.get("collection_complete", False) for s in raw))
    report = {"gates": GATES, "n_grasps": len(set(p["group"] for p in probes)),
              "n_probes": len(probes), "n_raw_probes": len(raw), "state_order": STATES,
              "n_entry_events": {k: sum(p["events"][k] is not None for p in probes) for k in EVENT_DEPTH_M},
              "n_invalid_placements": sum(not s["valid_placement"] for s in raw),
              "n_incomplete_probes": sum(not s.get("collection_complete", False) for s in raw),
              "force_by_phase": forces, "withdrawal_audit": audit, "coverage_complete": coverage, "cv": {},
              "evaluation": "external_test" if a.test_data else "logo", "train_data": str(a.data),
              "test_data": str(a.test_data) if a.test_data else None,
              "n_train_grasps": len({p["group"] for p in training}) if training is not None else None,
              "n_train_probes": len(training) if training is not None else None,
              "settings": {"sequence_length": a.sequence_length, "event_stride": a.event_stride,
                           "event_tolerance_steps": a.event_tolerance_steps, "epochs": a.epochs}}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    onset = None
    if a.onset:
        onset = json.loads(a.onset.read_text())["results"]["seat"][a.onset_method][f"tol{a.event_tolerance_steps}"]
        report["seat_onset"] = {"source": str(a.onset), "method": a.onset_method, **onset}
    for model in a.models:
        m = evaluate(training if training is not None else probes, model, a.epochs, a.sequence_length, a.event_stride, a.event_tolerance_steps,
                     events=not a.no_window_events, test_probes=probes if training is not None else None)
        if onset is not None:  # the seat gate is model independent: one onset detector for every state model
            m["event_window"], m["event"] = m["event"], onset
        m["gate_pass"] = evaluate_gates(m, forces, coverage)
        report["cv"][model] = m
        a.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        print(model, json.dumps({k: v for k, v in m.items() if k not in ("folds", "state_confusion", "state3_confusion")}), flush=True)
    print("force_by_phase", json.dumps(forces), flush=True)
    print("withdrawal", json.dumps(audit["summary"]), "flagged", json.dumps(
        [{k: e[k] for k in ("seed", "grasp_rot", "state", "flags", "recovery_max_N")} for e in audit["flagged"]]), flush=True)


if __name__ == "__main__":
    main()
