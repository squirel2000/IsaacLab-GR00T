"""Dashboard mp4 for one recorded HDMI lab episode (``hdmi_lab.py ... --video-every N``).

Layout follows the deck's insert_HDMI page-4 video: head / wrist camera on top, left / right
tactile marker images with a phase + live-value panel, and time curves with a cursor at the bottom.

    python render_video.py <video_*.npy> <out.mp4> --title "..." [--fps 12]
"""

import argparse
import io
import json
import subprocess

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
W = 960
PHASE_ZH = {
    "move_above_estimate": "① 移到槽位估計上方 12 mm（盲推，不看相機和觸覺）",
    "proprio_correct": "② 用手臂關節讀數修正夾爪中心位置",
    "descend_10mm": "③ 下降 10 mm 到槽口上方",
    "blind_push_9mm": "④ 筆直下推 9 mm（不修正）",
    "lift": "抬起 8 mm",
}


def phase_zh(p: str) -> str:
    if p.startswith("to_rim"):
        _, _, d, _, o = p.split()
        return f"移到槽口邊緣：方向 {d}°，偏移 {o} mm"
    if p.startswith("press"):
        _, _, d, _, o = p.split()
        return f"按壓槽口邊緣：方向 {d}°，偏移 {o} mm"
    return PHASE_ZH.get(p, p or "準備")


def dec(buf, size):
    return cv2.resize(cv2.imdecode(np.asarray(buf, np.uint8), 1), size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames")
    ap.add_argument("out")
    ap.add_argument("--title", default="insert_HDMI")
    ap.add_argument("--fps", type=float, default=12)
    ap.add_argument("--dt", type=float, default=1 / 120, help="control step [s]")
    a = ap.parse_args()
    fr = list(np.load(a.frames, allow_pickle=True))
    T = len(fr)
    t = np.array([f["step"] - fr[0]["step"] for f in fr]) * a.dt
    phases = [f["phase"] for f in fr]
    # signals: filtered (0.2 s) tared attachment-spring force, world frame, both gels summed
    F = np.stack([f["Ff_left"] + f["Ff_right"] for f in fr])
    Fl = np.stack([np.linalg.norm(f["Ff_left"]) for f in fr])
    Fr = np.stack([np.linalg.norm(f["Ff_right"]) for f in fr])
    height = np.array([(f["plug_min_z"] - f["slot_top_z"]) * 1000 for f in fr])
    # plug in the gripper: displacement along the gripper axis relative to the first frame
    from scipy.spatial.transform import Rotation as R
    q = lambda x: R.from_quat(np.asarray(x)[..., [4, 5, 6, 3]])
    pr = np.stack([f["prism"] for f in fr])
    gc = np.stack([f["gc"] for f in fr])
    p_in = q(gc).inv().apply(pr[:, :3] - gc[:, :3])
    slip = np.linalg.norm(p_in - p_in[0], axis=1) * 1000

    # segments of constant phase
    segs = []
    for i, p in enumerate(phases):
        if not segs or segs[-1][0] != p:
            segs.append([p, i, i])
        segs[-1][2] = i

    plt.rcParams["font.family"] = ["Noto Sans CJK JP"]
    fig, ax = plt.subplots(figsize=(9.6, 2.2), dpi=100)
    cols = ["#e8eef7", "#fbeee0", "#e6f4ea", "#f3e8f7", "#fdf6d8", "#eeeeee"]
    for k, s in enumerate(segs):
        ax.axvspan(t[s[1]], t[s[2]] + 1e-3, color=cols[k % len(cols)], lw=0)
    ax.plot(t, F[:, 2], color="#3b8b5a", lw=1.6, label="合力 F_z (N)")
    ax.plot(t, np.linalg.norm(F[:, :2], axis=1), color="#d1495b", lw=1.4, label="合力 側向 |F_xy| (N)")
    ax2 = ax.twinx()
    ax2.plot(t, height, color="#2c6fbb", lw=1.4, ls="--", label="插頭底離槽口 (mm)")
    ax2.plot(t, slip, color="#7a3fa0", lw=1.4, ls=":", label="插頭在手中位移 (mm)")
    ax.set_xlim(t[0], t[-1])
    ax.set_xlabel("時間 (s)", fontsize=8)
    ax.set_ylabel("N", fontsize=8)
    ax2.set_ylabel("mm", fontsize=8)
    ax.tick_params(labelsize=7)
    ax2.tick_params(labelsize=7)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=4, framealpha=0.85, prop={"family": "Noto Sans CJK JP", "size": 7})
    fig.tight_layout(pad=0.3)
    fig.canvas.draw()
    bb = ax.get_position()
    XL, XR = bb.x0 * W, bb.x1 * W
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    plot_bg = cv2.resize(cv2.imdecode(np.frombuffer(buf.getvalue(), np.uint8), 1), (W, 220))

    font_big = ImageFont.truetype(FONT, 22)
    font = ImageFont.truetype(FONT, 17)
    font_s = ImageFont.truetype(FONT, 14)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x770",
                          "-r", str(a.fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "28",
                          "-preset", "slow", "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    seg_of = np.zeros(T, int)
    for k, s in enumerate(segs):
        seg_of[s[1]: s[2] + 1] = k
    keys = []
    for i, f in enumerate(fr):
        canvas = np.full((770, W, 3), 250, np.uint8)
        canvas[40:310, :480] = dec(f["cam_head"], (480, 270))
        canvas[40:310, 480:] = dec(f["cam_wrist"], (480, 270))
        canvas[310:550, :320] = dec(f["tac_left"], (320, 240))
        canvas[310:550, 320:640] = dec(f["tac_right"], (320, 240))
        pl = plot_bg.copy()
        x = int(XL + (XR - XL) * (t[i] - t[0]) / max(t[-1] - t[0], 1e-6))
        cv2.line(pl, (x, 5), (x, 190), (0, 0, 0), 2)
        canvas[550:770] = pl
        img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(img)
        d.text((10, 6), f"{a.title}   t = {t[i]:.2f} s", font=font_big, fill=(20, 20, 20))
        for (x0, y0, s) in [(6, 44, "頭部相機"), (486, 44, "手腕相機"), (6, 314, "左指觸覺"), (326, 314, "右指觸覺")]:
            d.rectangle([x0 - 2, y0 - 1, x0 + 74, y0 + 21], fill=(0, 0, 0))
            d.text((x0 + 2, y0), s, font=font_s, fill=(255, 255, 255))
        d.text((652, 318), "目前階段", font=font_s, fill=(90, 90, 90))
        words, line, lines = phase_zh(phases[i]), "", []
        for ch in words:
            line += ch
            if d.textlength(line, font=font) > 290:
                lines.append(line[:-1])
                line = ch
        lines.append(line)
        for j, ln in enumerate(lines):
            d.text((652, 340 + j * 24), ln, font=font, fill=(150, 40, 20))
        yy = 340 + len(lines) * 24 + 10
        for lab, val, c in [("合力 F_z", f"{F[i, 2]:+.1f} N", (59, 139, 90)),
                            ("合力 側向", f"{np.linalg.norm(F[i, :2]):.1f} N", (209, 73, 91)),
                            ("左／右指 |F|", f"{Fl[i]:.1f} / {Fr[i]:.1f} N", (60, 60, 60)),
                            ("插頭底離槽口", f"{height[i]:+.1f} mm", (44, 111, 187)),
                            ("插頭在手中位移", f"{slip[i]:.1f} mm", (122, 63, 160))]:
            d.text((652, yy), lab, font=font_s, fill=(90, 90, 90))
            d.text((790, yy), val, font=font, fill=c)
            yy += 25
        arr = np.array(img)
        p.stdin.write(arr.tobytes())
        if i == segs[seg_of[i]][2]:  # last frame of each phase -> keyframe
            keys.append((i, arr))
    p.stdin.close()
    p.wait()
    tiles = [cv2.resize(k[1], (480, 385)) for k in keys][:12]
    while len(tiles) % 3:
        tiles.append(np.full_like(tiles[0], 250))
    rows = [np.concatenate(tiles[j:j + 3], axis=1) for j in range(0, len(tiles), 3)]
    Image.fromarray(np.concatenate(rows, axis=0)).save(a.out.replace(".mp4", "_keys.jpg"), quality=82)
    summ = {"frames": T, "duration_s": float(t[-1]), "phases": [[s[0], float(t[s[1]]), float(t[s[2]])] for s in segs],
            "Fz_min_N": float(F[:, 2].min()), "Fz_max_N": float(F[:, 2].max()),
            "Fxy_max_N": float(np.linalg.norm(F[:, :2], axis=1).max()),
            "height_end_mm": float(height[-1]), "slip_max_mm": float(slip.max())}
    json.dump(summ, open(a.out.replace(".mp4", ".json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(summ, ensure_ascii=False))


if __name__ == "__main__":
    main()
