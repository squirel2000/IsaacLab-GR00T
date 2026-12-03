"""M1-5 figures (full pipeline, deployable VLA stops) from agents/openarm-agentbot/var/runs/m1_5/data.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/reports/report_m1/tools/m15_figures.py
"""
import json
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

from m1_figures import ACC, BAD, IMG, INK, MUTED, V, WARM, plt

RUNS = Path(__file__).resolve().parents[3] / "var" / "runs"  # run dirs (not in git)
DATA = RUNS / "m1_5" / "data"
GAP = .0445


def eps(arm):
    return [json.loads(line) for line in open(DATA / f"{arm}.episodes.jsonl")]


def outcomes():
    """Per arm: direct successes, successes after a library recovery, failures by cause."""
    arms = [
        ("m15_gt", "A · 種子 0–49 · VLA 停止讀真值"),
        ("m15_dep", "B · 種子 0–49 · 可部署停止"),
        ("m15_fresh", "C · 新種子 4100–4149 · 可部署口徑"),
    ]
    truth_recovery = {("m15_fresh", 4109)}
    cause = {
        4109: ("真值觸發復原", WARM),
        4111: ("接近時碰倒杯子", BAD),
        4127: ("運動學極限", MUTED),
    }
    fig, ax = plt.subplots(figsize=(8.6, 2.6))
    seen = set()
    for i, (arm, label) in enumerate(arms):
        e = eps(arm)
        successful = [x for x in e if x["success"] and (arm, x["seed"]) not in truth_recovery]
        direct = sum(not x["checks"].get("repair") for x in successful)
        saved = len(successful) - direct
        ax.barh(i, direct, color=INK, height=.55, label=None if "d" in seen else "完整流程一次成功")
        ax.barh(i, saved, left=direct, color=ACC, height=.55, label=None if "s" in seen else "復原技能救回")
        seen |= {"d", "s"}
        ax.text(50.3, i, f"{len(successful)}／{len(e)}", va="center", fontsize=8.5, color=INK)
        left = direct + saved
        for x in e:
            if x["success"] and (arm, x["seed"]) not in truth_recovery:
                continue
            name, color = cause[x["seed"]]
            ax.barh(i, 1, left=left, color=color, height=.55, label=None if name in seen else name)
            seen.add(name)
            left += 1
    ax.axvline(46 / 48 * 50, color=INK, ls="--", lw=.8)
    ax.text(47.9, -.5, " P4.1 46／48", fontsize=7.5, color=INK)
    ax.set_yticks(range(3), [a[1] for a in arms], fontsize=8)
    ax.set_xlim(35, 53)
    ax.set_ylim(2.5, -.8)
    ax.set_xlabel("成功次數／50", fontsize=8.5)
    fig.legend(*ax.get_legend_handles_labels(), frameon=False, fontsize=7,
               loc="lower center", ncol=3)
    fig.tight_layout(rect=(0, .18, 1, 1))
    fig.savefig(IMG / "m15_outcomes.png", bbox_inches="tight")
    plt.close(fig)


def signals():
    """Left: one A-arm seed, thumb gap and hand rise over both VLA segments with the GT stop marked.
    Right: mug height (diagnostic truth) when the deployable pick stop fired, B and C."""
    rows = defaultdict(list)
    for line in open(DATA / "m15_gt.signals.jsonl"):
        r = json.loads(line)
        rows[(r["seed"], r["segment"])].append(r)
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(10.4, 3.0), gridspec_kw={"width_ratios": [1.6, 1]})
    seed = 5
    pick, place = rows[(seed, "pick")], rows[(seed, "place")]
    nan = float("nan")
    t = list(range(len(pick))) + [len(pick) + 4] + [len(pick) + 10 + r["step"] for r in place]
    gap = [r["gap"] for r in pick] + [nan] + [r["gap"] for r in place]
    ax.plot(t, gap, color=INK, lw=1.2, label="拇指 指令−實際（rad）")
    ax.axhline(GAP, color=INK, ls=":", lw=.8)
    ax.text(0, GAP + .004, "門檻 0.0445", fontsize=7, color=INK)
    z0 = next(r["eef_z"] for k, r in enumerate(pick) if k >= 2 and all(p["gap"] >= GAP for p in pick[k - 2:k + 1]))
    cx = ax.twinx()
    cx.plot(t, [(r["eef_z"] - z0) * 1000 for r in pick] + [nan] + [(r["eef_z"] - z0) * 1000 for r in place], color=ACC,
            lw=1.1, label="手相對閉合時的高度（mm）")
    cx.plot(t, [r["gt_mug_dz"] * 1000 for r in pick] + [nan] + [r["gt_mug_dz"] * 1000 for r in place], color=WARM, lw=1,
            ls="--", label="杯子離桌（真值，只供對照）")
    cx.axhline(20, color=ACC, ls=":", lw=.8)
    cx.text(2, 20.5, "手升 20 mm → 交棒", fontsize=7, color=ACC)
    cx.set_ylabel("mm", fontsize=8)
    ax.axvline(len(pick) - 1, color=MUTED, lw=.8)
    top = max(g for g in gap if g == g) * 1.1
    ax.text(len(pick) - 1, top, " 真值：已抬起", fontsize=7, color=MUTED)
    ax.axvline(t[-1], color=MUTED, lw=.8)
    ax.text(t[-1], top, "真值：已放好 ", fontsize=7, color=MUTED, ha="right")
    ax.set_xlabel(f"VLA 步數（A 組 seed {seed}；抓杯段 → 技能搬運 → 放杯段）", fontsize=8.5)
    ax.set_ylim(-.005, max(g for g in gap if g == g) * 1.15)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = cx.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=7, loc="upper left", bbox_to_anchor=(0, -.2), ncol=3)
    for i, (arm, label) in enumerate((("m15_dep", "B"), ("m15_fresh", "C"))):
        dz = [x["diag_gt"]["mug_dz_m"] * 1000 for e in eps(arm) for x in e["checks"].get("segments", [])
              if x.get("vla") == "pick" and x.get("event") == "lifted"]
        bx.hist(dz, bins=range(0, 42, 2), color=(INK, ACC)[i], alpha=.65, label=f"{label} 組（{len(dz)} 次）")
    bx.set_xlabel("交棒當下杯子離桌（mm，真值）", fontsize=8.5)
    bx.set_ylabel("次數", fontsize=8)
    bx.legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(IMG / "m15_signals.png", bbox_inches="tight")
    plt.close(fig)


def clips():
    raw = V / "raw"
    raw.mkdir(exist_ok=True)
    for name, src in (("m15_35_refuse", "m15_dep/videos/35.mp4"),
                      ("m15_4111_drop", "m15_fresh/videos/4111.mp4"),
                      ("m15_4127_limit", "m15_fresh/videos/4127.mp4")):
        dst = V / f"{name}.mp4"
        if dst.exists():
            continue
        tmp = raw / f"{name}_raw.mp4"
        shutil.copy(RUNS / "m1_5" / src, tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "28", "-movflags", "+faststart", "-an", str(dst)], check=True)


if __name__ == "__main__":
    outcomes(), signals(), clips()
