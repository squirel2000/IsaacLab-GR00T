"""Turn the output of tools/g2.py into one result page (report.png). film() draws the animation of the hold part."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from hdmi_env.tools.report import BLUE, GRID, INK, ORANGE, RED, SOFT, font


def film(frames, log, out: Path):
    """Both straightened pictures, the raw one, and the pushing force over time."""
    pages, top = [], max(x["push"] for x in log)
    for i, (one, two, raw) in enumerate(frames):
        im = Image.new("RGB", (1000, 470), "white")
        d = ImageDraw.Draw(im)
        for x, name, p in ((30, "手指 1（拉直）", one), (250, "手指 2（拉直）", two)):
            im.paste(Image.fromarray(p), (x, 70))
            d.text((x, 40), name, font=font(18), fill=INK)
        im.paste(Image.fromarray(raw).resize((480, 360), Image.LANCZOS), (490, 70))
        d.text((490, 40), "手指 1 的原始畫面", font=font(18), fill=INK)
        d.text((30, 12), f"插座把插頭往手內推 {log[i]['push']:.1f} N　膠面被帶動 {log[0]['gel'] - log[i]['gel']:.2f} mm", font=font(18), fill=SOFT)
        d.rectangle((30, 400, 450, 414), fill=GRID)
        d.rectangle((30, 400, 30 + 420 * log[i]["push"] / top, 414), fill=BLUE)
        pages.append(im.quantize(128))
    pages[0].save(out, save_all=True, append_images=pages[1:], duration=110, loop=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    r = {n: json.loads((a.folder / f"{n}.json").read_text()) for n in ("shapes", "markers", "still", "real", "hold", "cell")}
    passed = all(x["passed"] for x in r.values())
    im = Image.new("RGB", (1800, 1800), "white")
    d, pic = ImageDraw.Draw(im), lambda n: Image.open(a.folder / f"{n}.png")
    d.text((60, 36), "G2：GF220 指尖觸覺影像" + ("　全部通過" if passed else "　有項目未通過"), font=font(38), fill=INK if passed else RED)
    # pictures of known shapes
    d.text((60, 104), "已知形狀壓在膠面上（SDK 拉直後的畫面，上方是線材側）", font=font(26), fill=INK)
    names = list(dict.fromkeys(x["shape"] for x in r["shapes"]["rows"]))
    for i, (n, title) in enumerate([("rest", "沒有接觸")] + [(f"shape{k}", s) for k, s in enumerate(names)]):
        x = 60 + i * 218
        im.paste(pic(n), (x, 180))
        d.text((x, 148), title.replace("長條 12 × 3 mm 斜放", "長條 12×3 mm"), font=font(19), fill=INK)
        if i:
            rows = [q for q in r["shapes"]["rows"] if q["shape"] == names[i - 1]]
            d.text((x, 488), f"{rows[0]['force']:g} N　誤差最大 {max(q['error_mm'] for q in rows):.2f} mm", font=font(16), fill=SOFT)
    # map of position errors
    x0, y0, k = 1200, 180, 16
    d.text((x0, 104), "壓痕位置：真值與從畫面讀到的", font=font(26), fill=INK)
    d.text((x0, 146), "圓圈半徑是門檻 0.5 mm；點是讀到的位置", font=font(17), fill=SOFT)
    d.rectangle((x0, y0, x0 + 29.8 * k, y0 + 19.8 * k), outline="#c2c2c2")
    for q in r["shapes"]["rows"]:
        c = (x0 + q["u"] * k, y0 + q["v"] * k)
        d.ellipse((c[0] - k / 2, c[1] - k / 2, c[0] + k / 2, c[1] + k / 2), outline=GRID, width=2)
        s = (x0 + q["seen_u"] * k, y0 + q["seen_v"] * k)
        d.ellipse((s[0] - 2.5, s[1] - 2.5, s[0] + 2.5, s[1] + 2.5), fill=(BLUE, ORANGE, "#1a9c6b", "#8a5cd6")[names.index(q["shape"])])
    d.text((x0, y0 + 19.8 * k + 8), "左邊是線材側，右邊是指尖；藍、橘、綠、紫依左圖四種形狀的順序", font=font(16), fill=SOFT)
    # the held plug
    d.text((60, 560), f"夾住插頭（每指 20 N），插座用 {r['hold']['pull']:.1f} N 往手內推", font=font(26), fill=INK)
    for i, (n, title) in enumerate((("grip_finger1", "手指 1 夾住"), ("pushed_finger1", "手指 1 受推"), ("grip_finger2", "手指 2 夾住"), ("pushed_finger2", "手指 2 受推"))):
        im.paste(pic(n), (60 + i * 218, 640))
        d.text((60 + i * 218, 606), title, font=font(19), fill=INK)
    im.paste(pic("pushed_raw").resize((400, 300), Image.LANCZOS), (940, 640))
    d.text((940, 606), "手指 1 受推，原始畫面", font=font(19), fill=INK)
    im.paste(pic("cell_wrist").resize((400, 300), Image.LANCZOS), (1360, 640))
    d.text((1360, 606), "同一個場景的手腕相機", font=font(19), fill=INK)
    # direction of the dots
    x0, y0, w, h = 110, 1110, 640, 240
    rows, top = r["markers"]["rows"], 6.0
    d.text((60, 1000), "標記點移動方向與施力方向的差", font=font(26), fill=INK)
    d.text((60, 1042), "橫軸是施力方向（0° 往指尖，90° 往側邊），縱軸是角度差（度），門檻 5°", font=font(17), fill=SOFT)
    for e in (0, 2, 4, 5):
        y = y0 + h - e / top * h
        d.line((x0, y, x0 + w, y), fill=RED if e == 5 else GRID)
        d.text((x0 - 10, y), str(e), font=font(16), fill=SOFT, anchor="rm")
    for q in rows:
        x, y = x0 + 14 + q["direction"] / 360 * w, y0 + h - min(q["off_deg"], top) / top * h
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=BLUE)
    for g in (0, 90, 180, 270):
        d.text((x0 + 14 + g / 360 * w, y0 + h + 8), f"{g}°", font=font(16), fill=SOFT, anchor="mt")
    # numbers
    s, real, hold = r["still"], r["real"], r["hold"]
    rows = [("壓痕位置誤差（最大／中位）", f"{r['shapes']['worst_mm']:.2f}／{r['shapes']['median_mm']:.2f} mm", "≤ 0.5 mm"),
            ("標記點方向誤差（最大）", f"{max(q['off_deg'] for q in r['markers']['rows']):.1f}°", "≤ 5°"),
            ("沒有接觸：標記點跳動（最大）", f"{s['dot_worst_px']:.2f} px", "≤ 0.2 px"),
            ("沒有接觸：假壓痕（最大）", f"{s['false_relief_mm']:.3f} mm", "≤ 0.05 mm"),
            ("夾住 10 秒的爬移", f"{abs(hold['creep_mm_10s']):.4f} mm", "≤ 0.05 mm"),
            ("256 份同時夾 1 秒，最大跳動", f"{hold['worst_copy_mm']:.4f} mm", "≤ 0.01 mm"),
            ("放鬆後沒有回來的量", f"{abs(hold['left_mm']):.4f} mm", "≤ 0.05 mm"),
            ("標記點被帶動（畫面／真值）", f"{hold['dots_mm']:.2f}／{hold['dots_true_mm']:.2f} mm", "差 ≤ 0.05 mm"),
            ("兩指畫面計算時間", f"{r['cell']['both_fingers_ms']:.0f} ms", "≤ 33 ms")]
    d.text((860, 1000), "驗收數字", font=font(26), fill=INK)
    for i, row in enumerate(rows):
        y = 1042 + i * 40
        for x, text, anchor, colour in ((860, row[0], "la", SOFT), (1490, row[1], "ra", INK), (1740, row[2], "ra", SOFT)):
            d.text((x, y), text, font=font(20), fill=colour, anchor=anchor)
        d.line((860, y + 32, 1740, y + 32), fill=GRID)
    # against the real finger
    d.text((60, 1440), "與實機報告的數字比較（不列入驗收）", font=font(26), fill=INK)
    pair = lambda x: f"{x[0]:g}–{x[1]:g}"
    rows = [("量測項目", "實機", "模型", "說明"),
            ("標記點平均位移，球面", "0.15 px/N（±15 %）", f"{real['px_per_n']['ball']:.3f} px/N", "用來校正膠的軟硬"),
            ("標記點平均位移，直徑 15 mm 平面", "0.15 px/N（±15 %）", f"{real['px_per_n']['flat']:.3f} px/N", "模型偏低"),
            ("球面 20.1 N 的平均位移", f"{real['sphere_px_real']} px", f"{real['sphere_px']:.2f} px", "球半徑沒有紀錄，模型假設 10 mm"),
            ("球面 20.1 N 的接觸半徑", f"{pair(real['sphere_radius_real'])} mm", f"{real['sphere_radius']:.1f} mm", "同上；球較小時會變小"),
            ("兩指膠面互壓 8.7 N 的深度", f"{pair(real['gel_on_gel_real'])} mm", f"{real['gel_on_gel']:.3f} mm", "實機值是 SDK 深度，單位沒有文件；差約兩倍")]
    for i, row in enumerate(rows):
        y = 1490 + i * 40
        for x, text in zip((60, 480, 760, 960), row):
            d.text((x, y), text, font=font(20), fill=SOFT if i == 0 else INK)
        d.line((60, y + 32, 1740, y + 32), fill=GRID)
    d.text((60, 1740), "光線與顏色由報告內的縮圖擬合，只能說外觀相似；左右是否鏡像還沒有在實機上確認。", font=font(20), fill=INK)
    im.save(a.folder / "report.png")


if __name__ == "__main__":
    main()
