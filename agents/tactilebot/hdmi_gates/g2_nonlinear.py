"""G2 with nonlinear models on the recorded rim presses (no new simulation).

Same three gates and grasp-grouped CV as g2_analyze.py, for ridge (baseline) vs gradient boosting,
an MLP and a small CNN, per press depth (g2 = 1.5 mm past the rim, g2s = stop at the rim) and cross-depth
(train on one depth, test on the other).

Features use only sensor observations stored by ``tactile_frame`` (marker_motion, press-depth map,
attachment-spring force/torque). Labels (press direction, measured in-hand angle, gap) come from privileged
poses and never enter the features.

    python g2_nonlinear.py --out var/hdmi_gates/g2_nonlinear.json [--fast]
"""

import argparse
import glob
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.model_selection import GroupKFold
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates"
DATASETS = {"1.5mm": ROOT / "g2/press", "shallow": ROOT / "g2s/press"}
GATES = {"dir": 30.0, "angle": 2.0, "contact": 0.90}
torch.set_num_threads(8)


# ---------------------------------------------------------------- data
def marker_grid(m):
    """(2, 63, 2) reference/current -> (7, 9, 2) displacement on the marker grid (rows y, cols x).

    marker_motion permutes the marker order between frames, so sort by reference position.
    """
    m = np.asarray(m)
    order = np.lexsort((np.round(m[0, :, 0], 1), np.round(m[0, :, 1], 1)))
    return (m[1] - m[0])[order].reshape(7, 9, 2)


def frame_arrays(fr):
    """Per frame: marker grid (4, 7, 9), press-depth map (2, 30, 40), F/T (12,)."""
    mk = np.concatenate([marker_grid(fr[s]["marker"]).transpose(2, 0, 1) for s in ("left", "right")])
    pd = np.stack([np.asarray(fr[s]["press_depth_ds"], np.float32) for s in ("left", "right")])
    ft = np.concatenate([np.concatenate([fr[s]["force"], fr[s]["torque"]]) for s in ("left", "right")])
    return mk.astype(np.float32), pd.astype(np.float32), ft.astype(np.float32)


def load(path: Path):
    rows = []
    for gi, p in enumerate(sorted(glob.glob(str(path / "**" / "press_*.npy"), recursive=True))):
        s = list(np.load(p, allow_pickle=True))
        ang = np.array([x["grasp_angle_meas_deg"] for x in s])
        ang_pre = np.array([x["grasp_angle_pre_deg"] for x in s])
        if "inhand_rotvec_deg" not in s[0]:
            # old runs: the label's sign came from the dominant rotation axis and flips near 0 deg
            # (only the 0 deg grasps); use the magnitude with the grasp's majority sign
            sg = np.sign(np.median(ang)) or 1.0
            ang, ang_pre = np.abs(ang) * sg, np.abs(ang_pre) * sg
        for k, x in enumerate(s):
            r = {"group": gi, "dir": np.deg2rad(x["dir_deg"]), "offset": x["offset_mm"],
                 "angle": ang[k], "angle_pre": ang_pre[k], "rot_cmd": x["grasp_rot_cmd"],
                 "contact": x["gap_at_peak_mm"] < 0.6 and not x["plug_inserted"]}
            for fn in ("pre", "peak", "near"):
                if fn in x:
                    r[fn] = frame_arrays(x[fn])
            if "near" in x:
                r["near_ok"] = x["near_gap_mm"] > 0.6
            rows.append(r)
    return rows


def flat(arrs, kind):
    mk, pd, ft = arrs
    parts = []
    if kind in ("tactile", "both"):
        parts += [mk.reshape(-1), pd.reshape(-1), [pd[0].max(), pd[1].max(), pd[0].sum(), pd[1].sum()]]
    if kind in ("ft", "both"):
        parts += [ft]
    return np.concatenate([np.asarray(p, np.float32).reshape(-1) for p in parts])


# ---------------------------------------------------------------- models
class SmallCNN(nn.Module):
    """Marker grid (4x7x9) + press-depth map (2x30x40) + F/T (12) -> out."""

    def __init__(self, n_out, use_tac=True, use_ft=True):
        super().__init__()
        self.use_tac, self.use_ft = use_tac, use_ft
        h = 0
        if use_tac:
            self.mk = nn.Sequential(nn.Conv2d(4, 16, 3, padding=1), nn.ReLU(), nn.Conv2d(16, 16, 3, padding=1), nn.ReLU(),
                                    nn.AdaptiveAvgPool2d((2, 3)), nn.Flatten())
            self.pd = nn.Sequential(nn.Conv2d(2, 8, 5, stride=2, padding=2), nn.ReLU(), nn.Conv2d(8, 16, 3, stride=2, padding=1),
                                    nn.ReLU(), nn.AdaptiveAvgPool2d((2, 3)), nn.Flatten())
            h += 16 * 6 * 2
        if use_ft:
            self.ft = nn.Sequential(nn.Linear(12, 32), nn.ReLU())
            h += 32
        self.head = nn.Sequential(nn.Dropout(0.2), nn.Linear(h, 64), nn.ReLU(), nn.Linear(64, n_out))

    def forward(self, mk, pd, ft):
        z = []
        if self.use_tac:
            z += [self.mk(mk), self.pd(pd)]
        if self.use_ft:
            z += [self.ft(ft)]
        return self.head(torch.cat(z, 1))


def cnn_fit_predict(tr, te, y_tr, task, kind, epochs, seed=0):
    """tr/te: tuples of stacked (mk, pd, ft); task 'reg' (y n x k) or 'clf' (y n)."""
    torch.manual_seed(seed)
    # standardise each input block per channel (scalar over space) on the training split; per-pixel
    # stats blow up on pixels that are constant in training
    def chan_stats(a):
        ax = (0,) + tuple(range(2, a.ndim))
        return a.mean(ax, keepdims=True), a.std(ax, keepdims=True) + 1e-3
    stats = [chan_stats(a) for a in tr]
    norm = lambda arrs: [torch.tensor((a - m) / s) for a, (m, s) in zip(arrs, stats)]
    Xtr, Xte = norm(tr), norm(te)
    if task == "reg":
        ym, ys = y_tr.mean(0), y_tr.std(0) + 1e-6
        Y = torch.tensor((y_tr - ym) / ys, dtype=torch.float32)
        n_out, loss_fn = y_tr.shape[1], nn.MSELoss()
    else:
        Y = torch.tensor(y_tr, dtype=torch.float32)[:, None]
        n_out, loss_fn = 1, nn.BCEWithLogitsLoss()
    net = SmallCNN(n_out, use_tac=kind != "ft", use_ft=kind != "tactile")
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-3)
    n = len(Y)
    for ep in range(epochs):
        net.train()
        perm = torch.randperm(n)
        for b in range(0, n, 32):
            i = perm[b:b + 32]
            opt.zero_grad()
            loss = loss_fn(net(*[x[i] for x in Xtr]), Y[i])
            loss.backward()
            opt.step()
    net.eval()
    with torch.no_grad():
        out = net(*Xte).numpy()
    if task == "reg":
        return out * ys + ym
    return (out[:, 0] > 0).astype(float)


def sk_model(name, task):
    if task == "reg":
        return {"ridge": lambda: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 4, 25))),
                "gbm": lambda: HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                                             l2_regularization=1.0, random_state=0),
                "mlp": lambda: make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(128, 64), alpha=1e-2, max_iter=2000,
                                                                          early_stopping=True, random_state=0))}[name]()
    return {"ridge": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000, C=0.1)),
            "gbm": lambda: HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, random_state=0),
            "mlp": lambda: make_pipeline(StandardScaler(), MLPClassifier(hidden_layer_sizes=(128, 64), alpha=1e-2, max_iter=2000,
                                                                        early_stopping=True, random_state=0))}[name]()


def fit_predict(model, Xtr, ytr, Xte, task, kind, epochs):
    """Xtr/Xte: lists of per-sample frame tuples (or pairs for deltas, already combined)."""
    if model == "cnn":
        stack = lambda X: tuple(np.stack([x[j] for x in X]) for j in range(3))
        return cnn_fit_predict(stack(Xtr), stack(Xte), ytr, task, kind, epochs)
    A = np.stack([flat(x, kind) for x in Xtr])
    B = np.stack([flat(x, kind) for x in Xte])
    if task == "reg" and ytr.ndim == 2 and model != "ridge":
        return np.stack([sk_model(model, task).fit(A, ytr[:, j]).predict(B) for j in range(ytr.shape[1])], 1)
    return sk_model(model, task).fit(A, ytr).predict(B)


# ---------------------------------------------------------------- tasks
def delta(r):
    """Press response: peak - pre for every block."""
    return tuple(p - q for p, q in zip(r["peak"], r["pre"]))


def ang_err(pred, phi):
    return np.rad2deg(np.abs(np.angle(np.exp(1j * (np.arctan2(pred[:, 1], pred[:, 0]) - phi)))))


def task_sets(rows):
    """Per task: (inputs, labels, groups, kind of task)."""
    c = [r for r in rows if r["contact"]]
    out = {
        "dir": ([delta(r) for r in c], np.stack([[np.cos(r["dir"]), np.sin(r["dir"])] for r in c]),
                np.array([r["group"] for r in c]), "reg"),
        "angle_peak": ([r["peak"] for r in rows], np.array([[r["angle"]] for r in rows]),
                       np.array([r["group"] for r in rows]), "reg"),
        "angle_pre": ([r["pre"] for r in rows], np.array([[r["angle_pre"]] for r in rows]),
                      np.array([r["group"] for r in rows]), "reg"),
    }
    air = [r["pre"] for r in rows] + [r["peak"] for r in c]
    out["contact_air"] = (air, np.r_[np.zeros(len(rows)), np.ones(len(c))],
                          np.r_[[r["group"] for r in rows], [r["group"] for r in c]], "clf")
    if all("near" in r for r in rows):
        nr = [r for r in rows if r["near_ok"]]
        out["contact_near"] = ([r["near"] for r in nr] + [r["peak"] for r in c],
                               np.r_[np.zeros(len(nr)), np.ones(len(c))],
                               np.r_[[r["group"] for r in nr], [r["group"] for r in c]], "clf")
    return out


def score(task, pred, y, extra=None):
    if task == "dir":
        e = ang_err(pred, np.arctan2(y[:, 1], y[:, 0]))
        return {"median_err_deg": float(np.median(e)), "mean_err_deg": float(e.mean())}
    if task.startswith("angle"):
        return {"mae_deg": float(np.mean(np.abs(pred.reshape(-1) - y.reshape(-1))))}
    return {"acc": float((pred == y).mean())}


def run_cv(ts, model, kind, epochs, n_splits=5):
    res = {}
    for task, (X, y, g, tt) in ts.items():
        pred = np.zeros_like(y, dtype=float)
        for tr, te in GroupKFold(n_splits=min(n_splits, len(set(g)))).split(X, y, g):
            p = fit_predict(model, [X[i] for i in tr], y[tr], [X[i] for i in te], tt, kind, epochs)
            pred[te] = p.reshape(pred[te].shape)
        res[task] = score(task, pred, y)
    return res


def run_cross(ts_tr, ts_te, model, kind, epochs):
    res = {}
    for task in ts_tr:
        if task not in ts_te:
            continue
        X, y, _, tt = ts_tr[task]
        Xt, yt, _, _ = ts_te[task]
        p = fit_predict(model, X, y, Xt, tt, kind, epochs)
        res[task] = score(task, p.reshape(yt.shape), yt)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "g2_nonlinear.json")
    ap.add_argument("--epochs", type=int, default=150)
    ap.add_argument("--fast", action="store_true", help="ridge + cnn only, 40 epochs (debug)")
    a = ap.parse_args()
    data = {k: load(p) for k, p in DATASETS.items()}
    # pooled: both depths, grouped by grasp configuration (file order is the same (rot, dx) grid in both)
    data["pooled"] = data["1.5mm"] + data["shallow"]
    ts = {k: task_sets(v) for k, v in data.items()}
    for k, v in data.items():
        print(k, "presses", len(v), "contact", sum(r["contact"] for r in v), flush=True)
    models = ["ridge", "cnn"] if a.fast else ["ridge", "gbm", "mlp", "cnn"]
    epochs = 40 if a.fast else a.epochs
    report = {"gates": GATES, "cv": {}, "cross": {}}
    for depth in data:
        for model in models:
            for kind in ("tactile", "ft", "both"):
                for cvname, ns in (("k5", 5), ("logo", 15)):
                    t0 = time.time()
                    r = run_cv(ts[depth], model, kind, epochs, ns)
                    report["cv"][f"{depth}|{model}|{kind}|{cvname}"] = r
                    print(f"cv {depth:8s} {model:5s} {kind:7s} {cvname:4s} {time.time() - t0:5.0f}s " + json.dumps(r), flush=True)
                    json.dump(report, open(a.out, "w"), indent=1)
    for tr, te in (("1.5mm", "shallow"), ("shallow", "1.5mm")):
        for model in models:
            for kind in ("tactile", "ft", "both"):
                r = run_cross(ts[tr], ts[te], model, kind, epochs)
                report["cross"][f"{tr}->{te}|{model}|{kind}"] = r
                print(f"cross {tr}->{te} {model:5s} {kind:7s} " + json.dumps(r), flush=True)
                json.dump(report, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
