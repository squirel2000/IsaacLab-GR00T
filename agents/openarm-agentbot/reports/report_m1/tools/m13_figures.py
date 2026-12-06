"""M1-3 figures (deployable verifiers) from agents/openarm-agentbot/var/runs/m1_3.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/reports/report_m1/tools/m13_figures.py
"""
import csv
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
from m1_figures import ACC, BAD, IMG, INK, MUTED, OK, V, plt

RUNS = Path(__file__).resolve().parents[3] / "var" / "runs"  # run dirs (not in git)
M13 = RUNS / "m1_3"
EVAL = M13 / "eval_b"


def rows(cohort):
    return [r for r in csv.DictReader(open(M13 / "analysis_a2" / "fit_rows.csv")) if r["cohort"] == cohort]


def num(r, k):
    try:
        return float(r[k])
    except (ValueError, TypeError):
        return None


def strip(ax, groups, xlabel, cut, cut_label, xlim=None):
    rng = np.random.default_rng(0)
    for y, (label, vals, color) in enumerate(groups):
        vals = [v for v in vals if v is not None]
        ax.scatter(vals, y + rng.uniform(-.15, .15, len(vals)), s=12, color=color, alpha=.7, edgecolor="none")
    ax.axvline(cut, color=INK, ls="--", lw=.9)
    ax.text(cut, len(groups) - .45, f" {cut_label}", fontsize=7.5, color=INK)
    ax.set_yticks(range(len(groups)), [g[0] for g in groups], fontsize=8)
    ax.set_ylim(-.6, len(groups) - .2)
    ax.set_xlabel(xlabel, fontsize=8.5)
    if xlim:
        ax.set_xlim(*xlim)


def eval_upright():
    out = []
    for arm in ("m13b_dep_base", "m13b_dep_r2"):
        for line in open(EVAL / arm / "calls.jsonl"):
            r = json.loads(line)
            if r.get("fn") == "deploy_verifier" and r["result"]["stage"] == "G3-post":
                out.append((r["result"]["inputs"]["circle_fraction"], r["seed"], arm))
    return out


def calibration():
    """Three signals that replaced GT: thumb stall (holding), circle fraction (upright), mug-mat distance (placed)."""
    fig, axes = plt.subplots(1, 3, figsize=(10.4, 2.9))
    h = rows("G1-postlift/holding")
    strip(axes[0], [("沒抓到", [num(r, "gap_L_thumb_cmc_pitch_rad") for r in h if r["gt_label"] == "False"], BAD),
                    ("抓著", [num(r, "gap_L_thumb_cmc_pitch_rad") for r in h if r["gt_label"] == "True"], OK)],
          "拇指關節離目標的落差（rad）", .0445, "0.0445")
    axes[0].set_title("是否抓著（本體感覺）", fontsize=9.5)
    u = rows("G3-post/upright")
    ev = eval_upright()
    strip(axes[1], [("倒下（校準）", [num(r, "mug_circle_inlier_fraction") for r in u if r["gt_label"] == "False"], BAD),
                    ("直立（校準）", [num(r, "mug_circle_inlier_fraction") for r in u if r["gt_label"] == "True"], OK),
                    ("直立（評估 3550–3599）", [v for v, *_ in ev], ACC)],
          "杯子點落在圓周附近的比例", .60, "0.60", (.3, 1.))
    worst = min(ev)
    axes[1].annotate(f"{worst[1]}：手擋住杯緣", (worst[0], 2), xytext=(worst[0] + .03, 1.45), fontsize=7, color=INK,
                     arrowprops=dict(arrowstyle="-", color=INK, lw=.6))
    axes[1].set_title("是否直立（感知）", fontsize=9.5)
    p = rows("G2G5-shared/placed")
    strip(axes[2], [("沒放好", [1000 * num(r, "mug_mat_xy_m") for r in p if r["gt_label"] == "False"], BAD),
                    ("放好", [1000 * num(r, "mug_mat_xy_m") for r in p if r["gt_label"] == "True"], OK)],
          "杯子到杯墊（重設時位置）的距離（mm）", 12, "12 重放 / 13.5 可倒", (0, 40))
    axes[2].axvline(13.5, color=INK, ls=":", lw=.9)
    axes[2].set_title("是否放好（感知）", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(IMG / "m13_signals.png")
    plt.close(fig)


def eps(arm):
    return {e["seed"]: e for e in map(json.loads, open(EVAL / arm / "episodes.jsonl"))}


def success():
    fig, ax = plt.subplots(figsize=(6.4, 2.8))
    labels = ["原抓取", "R2 抓取"]
    for k, (name, color) in enumerate((("模擬真值判斷（GTV）", MUTED), ("感知／本體感覺判斷（DEP）", ACC))):
        vals = []
        for g in ("base", "r2"):
            e = eps(f"m13b_{'gtv' if k == 0 else 'dep'}_{g}")
            n = sum(x["success"] for x in e.values())
            if k == 1 and g == "r2":
                n += 1  # 3598: verifier error fixed (extra look), GUI rerun m13b_dep_r2_fix3598 succeeded
            vals.append(n)
        bars = ax.bar(np.arange(2) + (k - .5) * .36, vals, .34, color=color, label=name)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + .3, str(v), ha="center", fontsize=8, color=INK)
    ax.axhline(45, color=INK, ls="--", lw=.8)
    ax.text(1.58, 45.3, "90% 准入", fontsize=7.5, color=INK, ha="right")
    ax.set_xticks(range(2), labels)
    ax.set_ylim(35, 52)
    ax.set_ylabel("成功次數／50")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left")
    fig.tight_layout()
    fig.savefig(IMG / "m13_success.png")
    plt.close(fig)


def clips():
    raw = V / "raw"
    for name, src in (("m13_3598_before", "m13b_dep_r2/videos/3598.mp4"),
                      ("m13_3598_after", "m13b_dep_r2_fix3598/videos/3598.mp4"),
                      ("m13_3569_limit", "m13b_dep_base/videos/3569.mp4")):
        dst = V / f"{name}.mp4"
        if dst.exists():
            continue
        tmp = raw / f"{name}_raw.mp4"
        shutil.copy(M13 / src, tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "28", "-movflags", "+faststart", "-an", str(dst)], check=True)


if __name__ == "__main__":
    calibration(), success(), clips()
