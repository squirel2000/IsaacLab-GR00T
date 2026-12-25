"""Turn the output of tools/g1.py into one result page (report.png)."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from hdmi_env.tools.report import BLUE, GRID, INK, ORANGE, RED, SOFT, font

STAGES = {"approach": "孔上方 100 mm", "hover": "孔上方 40 mm", "at the mouth": "到孔口", "half in": "插入一半", "seated": "插到底"}


def reading_error(d: ImageDraw.ImageDraw, loads, x0, y0, w=640, h=330):
    """Reading minus known force, against the known force."""
    px, py = lambda f: x0 + (f + 45) / 90 * w, lambda e: y0 + h / 2 - e / 4 * h / 2
    d.text((x0, y0 - 78), "六維力讀值的誤差", font=font(26), fill=INK)
    d.text((x0, y0 - 42), "縱軸是讀值減實際外力（N），橫軸是實際外力（N）", font=font(18), fill=SOFT)
    for e in range(-4, 5, 2):
        d.line((x0, py(e), x0 + w, py(e)), fill="#c2c2c2" if e == 0 else GRID)
        d.text((x0 - 10, py(e)), str(e), font=font(16), fill=SOFT, anchor="rm")
    for f in range(-45, 46, 15):
        d.text((px(f), y0 + h + 8), str(f), font=font(16), fill=SOFT, anchor="mt")
    for i, (axis, colour, name) in enumerate((("Fx", BLUE, "前後 Fx"), ("Fz", ORANGE, "上下 Fz"))):
        k = "Fx Fy Fz".split().index(axis)
        for sign in "+-":
            r = loads[f"{axis}{sign}"][::4]
            for f, e in zip(r[:, k], r[:, 12 + k] - r[:, k]):
                d.ellipse((px(f) - 1.5, py(e) - 1.5, px(f) + 1.5, py(e) + 1.5), fill=colour)
        d.rectangle((x0 + i * 140, y0 + h + 44, x0 + 14 + i * 140, y0 + h + 58), fill=colour)
        d.text((x0 + 22 + i * 140, y0 + h + 51), name, font=font(18), fill=INK, anchor="lm")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    model, cam, force = (json.loads((a.folder / f"{n}.json").read_text()) for n in ("model", "cameras", "wrench"))
    im = Image.new("RGB", (1800, 1760), "white")
    d = ImageDraw.Draw(im)
    passed = all(x["passed"] for x in (model, cam, force))
    d.text((60, 36), "G1：手臂、夾爪、相機與六維力" + ("　全部通過" if passed else "　有項目未通過"), font=font(38), fill=INK if passed else RED)
    im.paste(Image.open(a.folder / "overview.png").resize((1000, 562)), (60, 110))
    rows = [("手腕相機校驗（位置／大小）", "{shift_px:.2f} px／{s:.2f} %".format(s=abs(b["scale_error"]) * 100, **b))
            for b in [model["boxes"][next(k for k in model["boxes"] if "wrist" in k)]]]
    head, pads = model["boxes"]["head"], [r[f] for r in cam["fingers"] for f in ("finger1", "finger2")]
    rows = [("頭部相機校驗（位置／大小）", f"{head['shift_px']:.2f} px／{abs(head['scale_error']) * 100:.2f} %")] + rows + [
        ("RGB 與深度重疊（頭部）", f"{head['rgb_depth_overlap'] * 100:.1f} %"),
        ("兩指感測面在手腕畫面內", "全行程" if all(x["in_frame"] for x in pads) else "未達成"),
        ("感測面到手腕相機", f"最近 {min(x['nearest_mm'] for x in pads):.0f} mm"),
        ("頭部深度雜訊（桌面）", f"{model['head_depth_noise_mm']:.1f} mm"),
        ("Fx 增益／誤差", f"{force['axes']['Fx']['gain']:.3f}／{force['axes']['Fx']['noisy_rms']:.2f} N"),
        ("Fz 增益／誤差", f"{force['axes']['Fz']['gain']:.3f}／{force['axes']['Fz']['noisy_rms']:.2f} N"),
        ("不加感測誤差時的力誤差", f"{max(force['axes'][n]['clean_rms'] for n in ('Fx', 'Fy', 'Fz')):.2f} N"),
        ("空中下降 40 mm 的假力", f"最大 {max(force['moving_max'][:3]):.2f} N"),
        ("三支相機算一次", f"{cam['three_cameras_ms']:.0f} ms")]
    for i, (name, value) in enumerate(rows):
        y = 118 + i * 51
        d.text((1110, y), name, font=font(21), fill=SOFT)
        d.text((1740, y), value, font=font(21), fill=INK, anchor="ra")
        d.line((1110, y + 38, 1740, y + 38), fill=GRID)
    wrist = next(k for k in cam["stages"]["hover"] if "wrist" in k)
    d.text((60, 716), "各階段看得到插座的比例", font=font(26), fill=INK)
    d.text((60, 752), "上排頭部相機（放大），下排手腕相機；百分比是孔口邊緣沒有被擋住的部分", font=font(18), fill=SOFT)
    for i, (stage, name) in enumerate(STAGES.items()):
        x = 60 + i * 340
        file = lambda c: Image.open(a.folder / f"{stage.replace(' ', '_')}_{c}.png")
        im.paste(file("head").crop((158, 186, 398, 366)).resize((320, 240), Image.LANCZOS), (x, 822))
        im.paste(file(wrist).resize((320, 240), Image.LANCZOS), (x, 1070))
        d.text((x, 788), name, font=font(20), fill=INK)
        d.text((x, 1318), "頭部 {:.0f} %　手腕 {:.0f} %".format(*(cam["stages"][stage][c]["opening_seen"] * 100 for c in ("head", wrist))), font=font(20), fill=INK)
    reading_error(d, np.load(a.folder / "loads.npz"), 110, 1450, h=210)
    lines = ["外力加在夾爪中心，每軸 ±45 N；力矩 ±3 N·m。",
             "雜訊、增益、遲滯、延遲都取自實機量測（位置跟隨模式）。",
             "Fy 與三個力矩沒有實機資料，只能參考。",
             f"夾爪中心每 1 N 移動 {force['axes']['Fx']['mm_per_n']:.3f} mm（前後）、{force['axes']['Fz']['mm_per_n']:.3f} mm（上下）；",
             "姿勢與實機量測時不同，不能直接相比。"]
    for i, line in enumerate(lines):
        d.text((860, 1450 + i * 40), line, font=font(20), fill=INK)
    im.save(a.folder / "report.png")


if __name__ == "__main__":
    main()
