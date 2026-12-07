"""G2 offline tactile legibility: cross-validated regressions on rim presses.

Reads press_*.npy written by ``hdmi_lab.py press`` and reports
* offset direction: median angular error [deg] (ridge on cos/sin)
* grasp angle: mean absolute error [deg] (ridge, label = measured in-hand angle)
* contact: accuracy of contact vs no-contact (logistic; rim-contact peaks = 1; no-contact = the in-air
  frame 3 mm above the rim ("air") and, when recorded, the near-edge frame ~1 mm above it ("near"))
for three feature sets: tactile only (marker + press depth), force/torque only, both.

    python g2_analyze.py <press_dir> [--out g2_report.json]
"""

import argparse
import glob
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def marker_disp(m):
    """Per-marker displacement, ordered by reference position.

    ``marker_motion`` is (2, N, 2) = (reference, current) x markers x px, but the marker order is
    permuted between frames, so sort by the reference position to align features across samples.
    """
    m = np.asarray(m)
    order = np.lexsort((np.round(m[0, :, 0], 1), np.round(m[0, :, 1], 1)))
    return (m[1] - m[0])[order].reshape(-1)


def feats(frame, kind):
    parts = []
    for side in ("left", "right"):
        f = frame[side]
        if kind in ("tactile", "both"):
            parts += [marker_disp(f["marker"]), np.asarray(f["press_depth_ds"]).reshape(-1),
                      [f["press_depth_max"], f["press_depth_sum"]]]
        if kind in ("ft", "both"):
            parts += [f["force"], f["torque"]]
    return np.concatenate([np.asarray(p, dtype=np.float64).reshape(-1) for p in parts])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("press_dir", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--contact-gap-mm", type=float, default=0.3)
    a = ap.parse_args()
    samples, groups = [], []
    for gi, p in enumerate(sorted(glob.glob(str(a.press_dir / "**" / "press_*.npy"), recursive=True))):
        s = list(np.load(p, allow_pickle=True))
        samples += s
        groups += [gi] * len(s)
    groups = np.array(groups)
    has_near = all("near" in s for s in samples)
    contact = np.array([s["gap_at_peak_mm"] < a.contact_gap_mm and not s["plug_inserted"] for s in samples])
    phi = np.deg2rad([s["dir_deg"] for s in samples])
    ang = np.array([s["grasp_angle_meas_deg"] for s in samples])
    n_groups = len(set(groups))
    cv = GroupKFold(n_splits=min(5, n_groups))
    report = {"n_samples": len(samples), "n_grasps": n_groups, "n_rim_contact": int(contact.sum()),
              "grasp_angle_range": [float(ang.min()), float(ang.max())]}
    if has_near:
        report["n_near_no_contact"] = int(sum(s["near_gap_mm"] > a.contact_gap_mm for s in samples))
        report["near_gap_mm_median"] = float(np.median([s["near_gap_mm"] for s in samples]))
    for kind in ("tactile", "ft", "both"):
        Xp = np.stack([feats(s["peak"], kind) for s in samples])
        Xpre = np.stack([feats(s["pre"], kind) for s in samples])
        r = {}
        # direction (rim-contact presses only); delta from the pre-press frame isolates the contact
        idx = np.where(contact)[0]
        Xd = Xp[idx] - Xpre[idx]
        Y = np.stack([np.cos(phi[idx]), np.sin(phi[idx])], 1)
        model = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 4, 25)))
        pred = cross_val_predict(model, Xd, Y, cv=GroupKFold(n_splits=min(5, len(set(groups[idx])))), groups=groups[idx])
        err = np.rad2deg(np.abs(np.angle(np.exp(1j * (np.arctan2(pred[:, 1], pred[:, 0]) - phi[idx])))))
        r["dir_median_err_deg"] = float(np.median(err))
        r["dir_mean_err_deg"] = float(err.mean())
        r["dir_median_err_by_offset"] = {str(o): float(np.median(err[np.array([samples[i]["offset_mm"] for i in idx]) == o]))
                                         for o in sorted(set(samples[i]["offset_mm"] for i in idx))}
        # grasp angle from the pre-press (in-air) frame and from the peak frame; grouped by grasp
        for name, X in (("pre", Xpre), ("peak", Xp)):
            model = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 4, 25)))
            pa = cross_val_predict(model, X, ang, cv=cv, groups=groups)
            r[f"grasp_angle_mae_deg_{name}"] = float(np.mean(np.abs(pa - ang)))
        # contact vs no contact: negatives = in-air frames, and near-edge frames if recorded
        negs = {"air": Xpre}
        if has_near:
            near_ok = np.array([s["near_gap_mm"] > a.contact_gap_mm for s in samples])
            negs["near"] = np.stack([feats(s["near"], kind) for s in samples])[near_ok]
            gneg_near = groups[near_ok]
        for name, Xn in negs.items():
            gn = groups if name == "air" else gneg_near
            Xc = np.concatenate([Xn, Xp[idx]])
            yc = np.concatenate([np.zeros(len(Xn)), np.ones(len(idx))])
            gc = np.concatenate([gn, groups[idx]])
            model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000, C=0.1))
            pc = cross_val_predict(model, Xc, yc, cv=cv, groups=gc)
            r[f"contact_acc_{name}"] = float((pc == yc).mean())
        r["contact_acc"] = r["contact_acc_near"] if has_near else r["contact_acc_air"]
        report[kind] = r
    print(json.dumps(report, indent=1))
    if a.out:
        json.dump(report, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
