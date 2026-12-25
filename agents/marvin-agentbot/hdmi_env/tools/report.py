"""Turn the output of tools/g0.py into one result page (report.png) and one cross-section animation (insert.gif)."""
import argparse
import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont
from scipy.spatial import ConvexHull

from hdmi_env.config.load import load
from hdmi_env.physics.geometry import PLUG, SOCKET, WALL, profile, socket_walls

INK, SOFT, GRID, BLUE, ORANGE, RED = "#191919", "#666666", "#e7e7e7", "#257de0", "#f47230", "#dc3c3d"
FONT, FACE = subprocess.run(["fc-match", "-f", "%{file}|%{index}", "Noto Sans CJK TC"], capture_output=True,
                            text=True, check=True).stdout.split("|")


def font(size: int):
    return ImageFont.truetype(FONT, size, index=int(FACE))


def curve(d: ImageDraw.ImageDraw, traces: dict, c: dict, x0=90, y0=120, w=760, h=520):
    lo, hi, deep = -30, 60, 2 * math.ceil(c["insertion_depth"] / 2)
    px = lambda depth: x0 + depth / deep * w
    py = lambda force: y0 + (hi - force) / (hi - lo) * h
    d.text((x0, y0 - 80), "手的軸向力對插入深度", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "正值是往內推，負值是往外拉（N）；橫軸是深度（mm）", font=font(17), fill=SOFT)
    for f in range(lo, hi + 1, 10):
        d.line((x0, py(f), x0 + w, py(f)), fill=GRID if f else "#c2c2c2", width=1)
        d.text((x0 - 12, py(f)), str(f), font=font(16), fill=SOFT, anchor="rm")
    for z in range(0, deep + 1, 2):
        d.text((px(z), y0 + h + 10), str(z), font=font(16), fill=SOFT, anchor="mt")
    for force, name in ((c["insert_peak"] * c["connector_state"], "插入設定值"), (-c["unplug_peak"] * c["connector_state"], "拔出設定值")):
        for x in range(x0, x0 + w, 10):
            d.line((x, py(force), x + 6, py(force)), fill=SOFT, width=1)
        up = force > 0
        d.text((x0 + w, py(force) + (-4 if up else 26)), f"{name} {abs(force):.1f}", font=font(16), fill=SOFT,
               anchor="rb" if up else "rt")
    for i, (case, color, name) in enumerate((("aligned", BLUE, "對準"), ("offset_0.5", ORANGE, "側偏 0.5 mm"))):
        for phase in ("insert", "unplug"):
            pts = [(px(s["depth"]), py(-s["push"])) for s in traces[case] if s["phase"] == phase and s["depth"] >= 0]
            d.line(pts, fill=color, width=3, joint="curve")
        d.line((x0 + i * 130, y0 + h + 58, x0 + 26 + i * 130, y0 + h + 58), fill=color, width=4)
        d.text((x0 + 34 + i * 130, y0 + h + 58), name, font=font(17), fill=INK, anchor="lm")


def slip_table(d: ImageDraw.ImageDraw, rows: list, x0=930, y0=120):
    pulls = sorted({r["pull_n"] for r in rows})
    d.text((x0, y0 - 80), "插頭會不會在夾爪中滑移", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "欄是插入力，列是摩擦係數與每指夾持力", font=font(17), fill=SOFT)
    for i, p in enumerate(pulls):
        d.text((x0 + 200 + i * 90, y0), f"{p:g} N", font=font(18), fill=INK, anchor="mt")
    for j, key in enumerate(sorted({(r["friction"], r["grip_n"]) for r in rows})):
        y = y0 + 44 + j * 58
        d.line((x0, y - 12, x0 + 530, y - 12), fill=GRID)
        d.text((x0, y), f"μ {key[0]:.1f}，{key[1]:g} N", font=font(18), fill=INK)
        for i, p in enumerate(pulls):
            r = next(r for r in rows if (r["friction"], r["grip_n"], r["pull_n"]) == (*key, p))
            d.text((x0 + 200 + i * 90, y), "× 滑" if r["slipped"] else "○ 夾住", font=font(18),
                   fill=RED if r["slipped"] else INK, anchor="mt")


def front(d: ImageDraw.ImageDraw, im: Image.Image, c: dict, x0=90, y0=870, k=36):
    """End view of the plug in the socket, the right way up and upside down; red = plug and socket overlap."""
    d.text((x0, y0 - 80), "插頭與插座的截面", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "依 HDMI 規格 1.3 圖 4-1、4-2；藍是插頭外殼，灰是插座，紅是兩者重疊", font=font(17), fill=SOFT)
    w, h = c["socket_opening_w"] + 2 * WALL, c["socket_opening_h"] + 2 * WALL
    size = (round(w * k), round(h * k))
    for i, (s, name) in enumerate(((1, "正確方向：上下左右各留 0.05 mm，斜角處稍寬"), (-1, "上下顛倒：斜角擋住，插不進去"))):
        to = lambda pts, s: [((w / 2 + s * x) * k, (h / 2 - s * y) * k) for x, y in pts]
        hole, plug = Image.new("L", size, 0), Image.new("L", size, 0)
        ImageDraw.Draw(hole).polygon(to(profile(c, SOCKET), 1), fill=255)
        ImageDraw.Draw(plug).polygon(to(profile(c, PLUG), s), fill=255)
        tile = Image.new("RGB", size, "#b4b4b4")
        tile.paste("white", mask=hole)
        tile.paste(BLUE, mask=plug)
        tile.paste(RED, mask=ImageChops.subtract(plug, hole))
        x = x0 + i * (size[0] + 40)
        im.paste(tile, (x, y0))
        d.text((x, y0 + size[1] + 10), name, font=font(18), fill=INK)


def section(trace: list, c: dict, out: Path, step=3):
    """Side view of the offset insertion, with the lip of the socket enlarged ten times on the right."""
    walls = []
    for w in socket_walls(c):
        if w.name.startswith("side"):
            q = [(p[0], p[2]) for p in w.points]
            walls.append([q[i] for i in ConvexHull(q).vertices])
    half, tall = c["plug_shell_w"] / 2, c["insertion_depth"] / 2
    frames = []
    for s in trace[::step]:
        im = Image.new("RGB", (900, 460), "white")
        d = ImageDraw.Draw(im)
        x, z = s["lateral"], -s["depth"]
        plug = [(x - half, z), (x + half, z), (x + half, z + 2 * tall), (x - half, z + 2 * tall)]
        views = (((30, 60, 560, 440), 26, (0, -3.5)), ((600, 60, 880, 440), 200, (7.2, -0.4)))
        for box, k, (cx, cz) in views:
            tile = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "#f9f9f9")
            t = ImageDraw.Draw(tile)
            to = lambda pts: [(tile.width / 2 + (a - cx) * k, tile.height / 2 - (b - cz) * k) for a, b in pts]
            t.polygon(to(plug), fill=BLUE)
            for w in walls:
                t.polygon(to(w), fill="#9c9c9c")
            im.paste(tile, box[:2])
        phase = {"insert": "插入", "hold": "放鬆", "unplug": "拔出"}[s["phase"]]
        d.text((30, 20), f"{phase}　深度 {s['depth']:.2f} mm　側偏 {s['lateral']:.2f} mm　手的力 {-s['push']:.1f} N",
               font=font(20), fill=INK)
        d.text((600, 20), "孔口放大", font=font(20), fill=SOFT)
        frames.append(im.quantize(32))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=60, loop=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path, help="output folder of tools/g0.py")
    run = p.parse_args().run
    c, r, t = load("connector"), json.loads((run / "result.json").read_text()), json.loads((run / "traces.json").read_text())
    im = Image.new("RGB", (1500, 1240), "white")
    d = ImageDraw.Draw(im)
    curve(d, t, c)
    slip_table(d, r["slip_map"])
    front(d, im, c)
    im.save(run / "report.png")
    section(t["offset_0.5"], c, run / "insert.gif")


if __name__ == "__main__":
    main()
