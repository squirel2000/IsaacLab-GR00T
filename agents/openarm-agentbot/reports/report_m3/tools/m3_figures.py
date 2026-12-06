"""M3 figures (G5 decision) and clips from agents/openarm-agentbot/var/runs/{m1_5,m3}/data.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/reports/report_m3/tools/m3_figures.py
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

M = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(M.parent / "report_m1" / "tools"))
from m1_figures import BAD, INK, MUTED, OK, WARM, plt  # noqa: E402

RUNS = M.parents[1] / "var" / "runs"  # run dirs (not in git)
IMG, V = M / "v" / "img", M / "v"


def eps(path):
    return [json.loads(line) for line in open(path)]


def gate_points(path):
    """(perceived distance at the pour gate, decision, seed) per deploy episode. decision: 'ok' accepted and the task
    succeeded without recovery, 'false' accepted but the task failed (false accept), 'refused' handed to recovery."""
    out = []
    for e in eps(path):
        gate = e["checks"].get("pour_gate")
        if not gate or gate["state"]["dist_mm"] is None:
            continue
        hybrid = (e.get("hybrid") or {}).get("reason", "")
        decision = "refused" if "refused" in gate else ("ok" if e["success"] and not hybrid else "false")
        out.append((gate["state"]["dist_mm"], decision, e["seed"]))
    return out


def g5():
    arms = [("M1-5 B（0–49）", RUNS / "m1_5/data/m15_dep.episodes.jsonl"),
            ("M1-5 C（4100–4149）", RUNS / "m1_5/data/m15_fresh.episodes.jsonl"),
            ("M3 新 seed（4150–4199）", RUNS / "m3/data/m3_fresh_g5v1.episodes.jsonl")]
    style = {"ok": dict(color=OK, marker="o", s=24, label="放行，任務成功"),
             "false": dict(color=BAD, marker="X", s=70, label="放行，但杯子沒放好（誤放行）"),
             "refused": dict(facecolor="none", edgecolor=INK, marker="o", s=34, label="拒絕 → 交給復原")}
    fig, ax = plt.subplots(figsize=(9.4, 3.1))
    seen = set()
    band = 0
    for i, (label, path) in enumerate(arms):
        for d, dec, seed in gate_points(path):
            st = dict(style[dec])
            lab = st.pop("label")
            ax.scatter(min(d, 39.5), i, zorder=3, alpha=.8, label=None if dec in seen else lab, **st)
            seen.add(dec)
            band += dec == "ok" and 12 < d <= 13.5
            if dec == "false":
                ax.annotate(f"{seed}：{d:.3f} mm", (d, i), (d - 9, i + .42), fontsize=7.5, color=BAD,
                            arrowprops={"arrowstyle": "-", "color": BAD, "lw": .7})
    for x, txt, col, y in ((12, "G5 v2：12", WARM, -.5), (13.5, "G5 v1：13.5", INK, -.78), (16, "模擬器：16", MUTED, -.5)):
        ax.axvline(x, color=col, ls=":" if x == 16 else "--", lw=.9)
        ax.text(x - .25 if x == 12 else x + .25, y, txt, fontsize=7.5, color=col, ha="right" if x == 12 else "left")
    ax.axvspan(12, 13.5, color=WARM, alpha=.13)
    ax.set_yticks(range(len(arms)), [a[0] for a in arms], fontsize=8)
    ax.set_ylim(2.6, -.95)
    ax.set_xlim(0, 40)
    ax.set_xlabel("倒水前感知量到的杯墊距離（mm，> 40 畫在右緣）", fontsize=8.5)
    ax.legend(frameon=False, fontsize=7.5, loc="lower right", bbox_to_anchor=(1, -.42), ncol=3)
    fig.tight_layout()
    fig.savefig(IMG / "m3_g5.png", bbox_inches="tight")
    plt.close(fig)
    print("accepted successes in the 12-13.5 band:", band)


def clips():
    for name, src in (("m3_3690_reject", "m3_inj_ontable_g5v2/videos/3690.mp4"),
                      ("m3_4166_refuse", "m3_fresh_g5v2/videos/4166.mp4"),
                      ("m3_4151_vla_drop", "m3_fresh_g5v2/videos/4151.mp4"),
                      ("m3_4183_limit", "m3_fresh_g5v1/videos/4183.mp4")):
        dst = V / f"{name}.mp4"
        if dst.exists():
            continue
        tmp = V / "raw" / f"{name}_raw.mp4"
        shutil.copy(RUNS / "m3" / src, tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "28", "-movflags", "+faststart", "-an", str(dst)], check=True)


if __name__ == "__main__":
    g5(), clips()
