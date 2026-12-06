"""M1-4 figures (mug_on_table recovery) from agents/openarm-agentbot/var/runs/m1_4.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/reports/report_m1/tools/m14_figures.py
"""
import json
import shutil
import re
import subprocess
from pathlib import Path

import numpy as np
from m1_figures import ACC, BAD, IMG, INK, MUTED, V, WARM, plt

RUNS = Path(__file__).resolve().parents[3] / "var" / "runs"  # run dirs (not in git)
DIAG = RUNS / "m1_4" / "diag"


def eps(arm):
    return [json.loads(line) for line in open(DIAG / arm / "episodes.jsonl")]


def mug_mat_mm(e):
    found = re.findall(r'mug_mat_xy_mm": ([0-9.]+)', json.dumps(e.get("checks", {})))
    return float(found[-1]) if found else None


def outcomes():
    """Success per arm, failures stacked by cause; right panel: final mug-mat distance of the successes."""
    arms = [("m14_base", "診斷 · 原抓取"), ("m14_r2", "診斷 · R2"), ("m14f_base", "新 seed · 原抓取"), ("m14f_r2", "新 seed · R2")]
    cause = {3685: ("運動學極限", MUTED), 3659: ("倒水階段（不在範圍）", WARM), 3678: ("原抓取範圍（杯子轉 40°）", BAD),
             3674: ("前臂擋住視線（已修正）", ACC)}
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(10.4, 3.0), gridspec_kw={"width_ratios": [1.25, 1]})
    seen = set()
    for i, (arm, label) in enumerate(arms):
        e = eps(arm)
        ok = sum(x["success"] for x in e)
        fixed = [x["seed"] for x in e if not x["success"] and x["seed"] == 3674]
        ax.barh(i, ok, color=INK, height=.55)
        ax.text(ok - .4, i, str(ok + len(fixed)) if fixed else str(ok), va="center", ha="right", color="white", fontsize=8)
        left = ok
        for x in e:
            if x["success"]:
                continue
            name, color = cause[x["seed"]]
            ax.barh(i, 1, left=left, color=color, height=.55, label=None if name in seen else name)
            seen.add(name)
            left += 1
        dist = [d for d in (mug_mat_mm(x) for x in e if x["success"]) if d is not None]
        bx.scatter(dist, i + np.random.default_rng(i).uniform(-.15, .15, len(dist)), s=10, color=INK, alpha=.6, edgecolor="none")
    ax.axvline(45, color=INK, ls="--", lw=.8)
    ax.text(45, -.45, " 90% 准入", fontsize=7.5, color=INK)
    ax.set_yticks(range(4), [a[1] for a in arms], fontsize=8)
    ax.set_xlim(40, 50.5)
    ax.set_ylim(3.5, -.7)
    ax.set_xlabel("成功次數／50（白字含 3674 修正後重跑）", fontsize=8.5)
    ax.legend(frameon=False, fontsize=7, loc="lower left", bbox_to_anchor=(0, -.55), ncol=2)
    bx.axvline(16, color=INK, ls=":", lw=.9)
    bx.text(16, -.55, " 模擬器「已放好」16 mm", fontsize=7, color=INK)
    bx.set_yticks(range(4), ["", "", "", ""])
    bx.set_ylim(3.5, -.7)
    bx.set_xlim(0, 18)
    bx.set_xlabel("成功 episode 最後杯子到杯墊的距離（mm）", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(IMG / "m14_outcomes.png", bbox_inches="tight")
    plt.close(fig)


def clips():
    raw = V / "raw"
    raw.mkdir(exist_ok=True)
    for name, src in (("m14_3674_before", "m14f_r2/videos/3674.mp4"),
                      ("m14_3674_after", "m14final_fix3674_r2/videos/3674.mp4"),
                      ("m14_3678_base", "m14v6_fix3678_base/videos/3678.mp4"),
                      ("m14_3685_limit", "m14f_base/videos/3685.mp4")):
        dst = V / f"{name}.mp4"
        if dst.exists():
            continue
        tmp = raw / f"{name}_raw.mp4"
        shutil.copy(RUNS / "m1_4" / src, tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "28", "-movflags", "+faststart", "-an", str(dst)], check=True)


if __name__ == "__main__":
    outcomes(), clips()
