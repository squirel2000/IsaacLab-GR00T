"""Does the weight label show up in the collected tactile data? (CPU only, reads the demo hdf5 files.)

For every kept demo of ovt_weight_classify, take the grasp-hold phase (atom 4, after the gripper closed) and the
lift-hold phase (atom 6, block lifted and static) and compare heavy vs light on:
  - marker shear change (hold minus grasp) per fingertip sensor, x/y and magnitude
  - gel indentation change (hold minus grasp)
  - proprioception: finger opening and arm joint change (sag) between the two phases
Each feature gets heavy/light mean, Cohen's d and a rank AUC with a bootstrap 95% CI (AUC 0.5 = no information).
Usage: python ovt_signal_check.py [--task ovt_weight_classify] [--out path.md]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import h5py
import numpy as np

import paths

GRASP_ID, HOLD_ID = 4, 6   # atom ids of weight_classify: 3 close, 4 settle, 5 lift, 6 settle with the block raised


def phase_slice(ids: np.ndarray, atom_id: int) -> slice:
    idx = np.flatnonzero(ids == atom_id)
    if idx.size == 0:
        raise ValueError(f"atom id {atom_id} not present")
    return slice(int(idx[0]), int(idx[-1]) + 1)


def episode_features(h5_path: Path) -> dict[str, float]:
    with h5py.File(h5_path) as f:
        ids = f["atom/id"][:]
        g, h = phase_slice(ids, GRASP_ID), phase_slice(ids, HOLD_ID)
        out: dict[str, float] = {}
        for side in ("left", "right"):
            t = f[f"tactile/{side}_tactile"]
            disp = t["marker"][:][:, 1] - t["marker"][:][:, 0]        # (T, 64, 2): current minus rest markers (px)
            d_g, d_h = disp[g].mean((0, 1)), disp[h].mean((0, 1))
            shear = d_h - d_g
            out[f"{side}_shear_dx"], out[f"{side}_shear_dy"] = float(shear[0]), float(shear[1])
            out[f"{side}_shear_mag"] = float(np.linalg.norm(shear))
            ind = 34.0 - t["depth"][:]                                # 34 = no contact; larger = deeper indentation
            out[f"{side}_indent_change"] = float(ind[h].mean() - ind[g].mean())
        joint = f["embodiment/joint"][:]
        out["finger_open_hold"] = float(joint[h, 7].mean())
        for j in range(7):
            out[f"arm_joint{j + 1}_sag"] = float(joint[h, j].mean() - joint[g, j].mean())
    return out


def auc(pos: np.ndarray, neg: np.ndarray) -> float:
    """P(pos > neg) with ties counted half (Mann-Whitney)."""
    cmp = pos[:, None] - neg[None, :]
    return float(((cmp > 0).sum() + 0.5 * (cmp == 0).sum()) / (pos.size * neg.size))


def bootstrap_auc_ci(pos: np.ndarray, neg: np.ndarray, n: int = 1000, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    vals = [auc(rng.choice(pos, pos.size), rng.choice(neg, neg.size)) for _ in range(n)]
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def cohen_d(a: np.ndarray, b: np.ndarray) -> float:
    pooled = np.sqrt(((a.size - 1) * a.var(ddof=1) + (b.size - 1) * b.var(ddof=1)) / (a.size + b.size - 2))
    return float((a.mean() - b.mean()) / pooled) if pooled > 0 else 0.0


def compare(features: dict[int, dict[str, float]], labels: dict[int, str]) -> list[dict]:
    heavy = [s for s in features if labels.get(s) == "heavy"]
    light = [s for s in features if labels.get(s) == "light"]
    rows = []
    for name in sorted(next(iter(features.values()))):
        h = np.array([features[s][name] for s in heavy])
        l = np.array([features[s][name] for s in light])
        lo, hi = bootstrap_auc_ci(h, l)
        rows.append({"feature": name, "heavy_mean": float(h.mean()), "heavy_sd": float(h.std(ddof=1)),
                     "light_mean": float(l.mean()), "light_sd": float(l.std(ddof=1)),
                     "d": cohen_d(h, l), "auc": auc(h, l), "auc_lo": lo, "auc_hi": hi,
                     "n_heavy": len(heavy), "n_light": len(light)})
    return rows


def render(rows: list[dict], task: str) -> str:
    n_h, n_l = rows[0]["n_heavy"], rows[0]["n_light"]
    out = [f"# {task}：重量訊號是否出現在收集資料中", "",
           f"資料：{n_h + n_l} 筆示範（heavy {n_h}／light {n_l}）。比較「夾緊後靜止（atom {GRASP_ID}）」與"
           f"「舉起後靜止（atom {HOLD_ID}）」兩段的差。AUC 0.5 代表單一特徵無法分辨 heavy／light，"
           "區間為 bootstrap 95%；|d| 為 Cohen's d。", "",
           "| 特徵 | heavy 平均±sd | light 平均±sd | d | AUC (95% CI) |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -abs(r["auc"] - 0.5)):
        sig = "" if r["auc_lo"] <= 0.5 <= r["auc_hi"] else " **"
        out.append(f"| {r['feature']} | {r['heavy_mean']:.4f}±{r['heavy_sd']:.4f} | "
                   f"{r['light_mean']:.4f}±{r['light_sd']:.4f} | {r['d']:+.2f} | "
                   f"{r['auc']:.2f} ({r['auc_lo']:.2f}–{r['auc_hi']:.2f}){sig} |")
    out += ["", "標 ** 的特徵：AUC 區間不含 0.5。"]
    return "\n".join(out)


def load(task: str, uroot: Path) -> tuple[dict, dict]:
    data = uroot / "data" / task / "demo"
    meta = json.loads((data / "metadata.json").read_text())
    field = "weight_label"
    feats, labels = {}, {}
    for p in sorted((data / "hdf5").glob("*.hdf5"), key=lambda p: int(p.stem)):
        seed = int(p.stem)
        if str(seed) in meta and field in meta[str(seed)]:
            feats[seed] = episode_features(p)
            labels[seed] = meta[str(seed)][field]
    return feats, labels


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="ovt_weight_classify")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    feats, labels = load(args.task, paths.resolve("univtac45"))
    text = render(compare(feats, labels), args.task)
    out = args.out or paths.repo_root() / "var/reports" / f"{args.task}_signal_check.md"
    if out.exists():
        raise SystemExit(f"{out} already exists; pass another --out")
    out.write_text(text + "\n")
    print(out)


if __name__ == "__main__":
    main()
