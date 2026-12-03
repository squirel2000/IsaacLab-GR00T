"""M1 report figures and clips (R3-F / R3-G) from agents/openarm-agentbot/var/runs/r3/fix.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/reports/report_m1/tools/m1_figures.py
"""
import json
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

M = Path(__file__).resolve().parents[1]
FIX = M.parents[1] / "var" / "runs" / "r3" / "fix"  # run dirs (not in git)
IMG, V = M / "v" / "img", M / "v"
plt.rcParams.update({"font.family": "Noto Sans CJK JP", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.dpi": 150})
INK, MUTED, OK, BAD, ACC, WARM = "#1d3b53", "#7a8c99", "#2e8b57", "#c0573e", "#3f6fb5", "#d9a441"


def eps(run):
    return [json.loads(line) for line in open(FIX / run / "episodes.jsonl")]


def repair(e):
    return e["checks"].get("repair", {})


def dist(e):
    return (e.get("checks", {}).get("repair", {}).get("final") or {}), e


def mug_mat_mm(e):
    o = e.get("objects") or {}
    try:
        return 1000 * float(np.linalg.norm(np.asarray(o["mug"]["pos"][:2]) - np.asarray(o["mat"]["pos"][:2])))
    except (KeyError, TypeError):
        return None


ARMS = [  # (label, base run, r2 run, hatch)
    ("修正前\n3450–3499", "r3f_base_measure_old", "r3f_r2_measure_old", ""),
    ("修正後 v1（捨棄）\n3450–3499", "r3f_base_measure_new", "r3f_r2_measure_new", "///"),
    ("修正後 v2\n3450–3499", "r3f_base_measure_new_v2", "r3f_r2_measure_new_v2", ""),
    ("v2＋R3-G\n新 seed 3500–3549", "r3f_base_measure_v2_fresh", "r3f_r2_measure_v2_fresh", ""),
]


def success():
    fig, ax = plt.subplots(figsize=(8.6, 3.3))
    x = np.arange(len(ARMS))
    for k, (grasp, color) in enumerate((("原抓取", MUTED), ("R2 抓取", ACC))):
        vals = []
        for label, b, r, hatch in ARMS:
            n = sum(e["success"] for e in eps(b if k == 0 else r))
            if "v2_fresh" in b and k == 1:
                n += 1  # 3527 R2: knock fixed by R3-G, verified by rerun r3g_gate15_r2 (success)
            vals.append(n)
        bars = ax.bar(x + (k - .5) * .38, vals, .36, color=color, label=grasp,
                      hatch=[a[3] for a in ARMS], edgecolor="white", linewidth=.5)
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v + .4, str(v), ha="center", fontsize=8, color=INK)
    ax.axhline(45, color=INK, ls="--", lw=.8)
    ax.text(3.62, 45.4, "90% 准入", fontsize=7.5, color=INK, ha="right")
    ax.set_xticks(x, [a[0] for a in ARMS], fontsize=8.5)
    ax.set_ylim(30, 52.5)
    ax.set_ylabel("成功次數／50")
    ax.legend(frameon=False, fontsize=8, loc="lower left", ncol=2)
    fig.tight_layout()
    fig.savefig(IMG / "m1_success.png")
    plt.close(fig)


def first_guard(e):
    g = [x for x in repair(e).get("fix_events", []) if x["event"] == "reach_guard"]
    return g[0]["pos_err_mm"] if g else None


def gate():
    """First-approach FK error at the pre-closure guard, all v2 episodes, with the old and new gates."""
    runs = [("r3f_base_measure_new_v2", "3450–3499"), ("r3f_r2_measure_new_v2", "3450–3499"),
            ("r3f_base_measure_v2_fresh", "3500–3549"), ("r3f_r2_measure_v2_fresh", "3500–3549")]
    fig, ax = plt.subplots(figsize=(8.6, 2.9))
    rng = np.random.default_rng(0)
    for i, (run, label) in enumerate(runs):
        for e in eps(run):
            v = first_guard(e)
            if v is None:
                continue
            y = i + rng.uniform(-.18, .18)
            ok = e["success"] or (e["seed"] == 3527 and "r2" in run)
            ax.scatter(v, y, s=14, color=OK if ok else BAD, alpha=.75, edgecolor="none")
            if v > 9:
                ax.annotate(str(e["seed"]), (v, y), xytext=(4, 4), textcoords="offset points", fontsize=7, color=INK)
    for xv, txt, c in ((10, "舊門檻 10 mm", MUTED), (15, "新門檻 15 mm", INK)):
        ax.axvline(xv, color=c, ls="--", lw=.9)
        ax.text(xv + .4, 3.55, txt, fontsize=7.5, color=c)
    ax.set_yticks(range(4), ["原抓取 3450–3499", "R2 抓取 3450–3499", "原抓取 3500–3549", "R2 抓取 3500–3549"], fontsize=8)
    ax.set_xlabel("第一次接近，閉手前的位置誤差（mm，手的實際位置對指令）")
    ax.set_xlim(0, 42)
    ax.set_ylim(-.5, 3.9)
    ax.scatter([], [], s=14, color=OK, label="成功"), ax.scatter([], [], s=14, color=BAD, label="失敗")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(IMG / "m1_gate.png")
    plt.close(fig)


def trace(run, seed):
    rows = [json.loads(line) for line in open(FIX / run / "pick_trace" / str(seed) / "trace.jsonl")]
    m0 = np.asarray(rows[0]["poses"]["mug_pos"])
    t = np.array([r["sim_elapsed_s"] for r in rows])
    moved = np.array([1000 * np.linalg.norm(np.asarray(r["poses"]["mug_pos"]) - m0) for r in rows])
    tilt = np.array([r["status"]["mug_tilt_deg"] for r in rows])
    # joint-space reseed steps carry joint angles, not an EEF pose: far from the measured EEF
    joint = np.array([r["applied_action"] is not None and
                      np.linalg.norm(np.asarray(r["applied_action"][:3]) - np.asarray(r["poses"]["left_eef_pos"])) > .3
                      for r in rows])
    z = np.array([r["poses"]["left_eef_pos"][2] for r in rows])
    return t, moved, tilt, joint, z


def span(ax, t, mask, color, label, y):
    on = np.flatnonzero(mask)
    if len(on):
        ax.axvspan(t[on[0]], t[on[-1]], color=color, alpha=.10, lw=0)
        ax.text(t[on[0]] + .15, y, label, fontsize=7.5, color=color)


def knock():
    """3527 R2 before closure: unintended mug motion with the old backoff, with the safe backoff, and tilt for all three."""
    cases = [("r3g_diag_r2_knock", "修正前：抬 3 cm 後關節空間退回", BAD),
             ("r3g_backoff_r2", "安全退回後，改角度重試推到杯子", WARM),
             ("r3g_gate15_r2", "15 mm 門檻：不進入重試，正常抓起", OK)]
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.0), gridspec_kw={"width_ratios": [1.4, 1]})
    for run, label, color in cases:
        t, moved, tilt, joint, _ = trace(run, 3527)
        if run != "r3g_gate15_r2":  # a successful pick moves the mug on purpose: displacement only for the failures
            axes[0].plot(t, moved, color=color, lw=1.6, label=label)
            span(axes[0], t, joint, color, "關節空間退回", 57 if run == "r3g_diag_r2_knock" else 33)
        axes[1].plot(t, tilt, color=color, lw=1.6, label=label)
    axes[0].set_xlabel("時間（s，從 recovery 開始）")
    axes[0].set_ylabel("杯子非預期位移（mm）")
    axes[0].set_xlim(0, 26)
    axes[1].set_xlabel("時間（s）")
    axes[1].set_ylabel("杯子傾斜（°）")
    axes[1].set_xlim(0, 30)
    axes[0].plot([], [], color=OK, lw=1.6, label=cases[2][1] + "（右圖）")
    axes[0].legend(frameon=False, fontsize=7, loc="upper left", bbox_to_anchor=(0, .9))
    axes[0].text(18.3, 8, "改角度重試接近", fontsize=7.5, color=WARM)
    fig.tight_layout()
    fig.savefig(IMG / "m1_knock.png")
    plt.close(fig)


def frames():
    """Head-camera frames of the knock (before) next to the same moments after the backoff fix."""
    from PIL import Image
    picks = [("r3g_diag_r2_knock", (270, 300, 330, 360), "修正前"), ("r3g_backoff_r2", (300, 360, 420, 480), "安全退回")]
    rows = []
    for run, ticks, _ in picks:
        ims = [Image.open(FIX / run / "pick_trace" / "3527" / f"{t:05d}_head.png").convert("RGB") for t in ticks]
        ims = [im.crop((0, int(im.height * .38), im.width, im.height)) for im in ims]
        w, h = ims[0].size
        row = Image.new("RGB", (w * 4 + 18, h), "white")
        for i, im in enumerate(ims):
            row.paste(im, (i * (w + 6), 0))
        rows.append(row)
    out = Image.new("RGB", (rows[0].width, sum(r.height for r in rows) + 8), "white")
    out.paste(rows[0], (0, 0))
    out.paste(rows[1], (0, rows[0].height + 8))
    out = out.resize((out.width // 2, out.height // 2))
    out.save(IMG / "m1_knock_frames.jpg", quality=86)


CLIPS = {  # published name: (raw file, why)
    "old_blind_3453": "r3f_r2_measure_old_3453",
    "v2_3453": "r3f_r2_measure_new_v2_3453",
    "old_lift_3466": "r3f_base_measure_old_3466",
    "v2_3466": "r3f_base_measure_new_v2_3466",
    "v1_falseblock_3460": "r3f_base_measure_new_3460",
    "knock_before_3527": "r3g_diag_r2_knock_3527",
    "gate15_3527": "r3g_gate15_r2_3527",
    "limit_3510": "r3g_backoff_base_3510",
    "guard_save_3505": "r3g_backoff_base_3505",
}


def clips():
    for name, raw in CLIPS.items():
        dst = V / f"{name}.mp4"
        if dst.exists():
            continue
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(V / "raw" / f"{raw}.mp4"), "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-crf", "28", "-movflags", "+faststart", "-an", str(dst)], check=True)


if __name__ == "__main__":
    IMG.mkdir(parents=True, exist_ok=True)
    success(), gate(), knock(), frames(), clips()
