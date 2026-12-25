"""Turn the output of tools/g3.py into a film (cycle.mp4), one result page (report.png) and the numbers of the report (summary.json)."""
import argparse
import json
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

from hdmi_env.config.load import load
from hdmi_env.tools.report import font

BACK, CARD, INK, SOFT, GRID = "#000000", "#141414", "#f2f2f2", "#a6a6a6", "#333333"
COLOUR = dict(position="#338ced", admittance="#d28e05", impedance="#00a888")
MODE = dict(position="位置", admittance="導納", impedance="阻抗")
LABEL = dict(approach="接近", probe="碰觸試探", stuck="卡住", withdraw="退回", correct="修正", retry="再試", insert="插入", seated="到底", unplug="拔出", away="離開")
START = dict(normal="正常", finger_on_socket="手指先碰到插座", on_face="停在外殼面上", caught_inside="插到一半卡住", tilted_grasp="手中歪掉", upside_down="轉了 180°", grip_slip="拔出時打滑")


def plot(d, box, series, xs, ys, dashed=(), title="", note="", now=None):
    """series = [(x, y, colour)], xs = (low, high, step), ys the same; dashed = [(y, text)]."""
    x0, y0, x1, y1 = box
    px, py = (lambda v: x0 + (v - xs[0]) / (xs[1] - xs[0]) * (x1 - x0)), (lambda v: y1 - (v - ys[0]) / (ys[1] - ys[0]) * (y1 - y0))
    d.text((x0, y0 - 66), title, font=font(24), fill=INK)
    d.text((x0, y0 - 34), note, font=font(17), fill=SOFT)
    for v in np.arange(ys[0], ys[1] + 1e-9, ys[2]):
        d.line((x0, py(v), x1, py(v)), fill="#777777" if v == 0 else GRID)
        d.text((x0 - 10, py(v)), f"{v:g}", font=font(16), fill=SOFT, anchor="rm")
    for v in np.arange(xs[0], xs[1] + 1e-9, xs[2]):
        d.text((px(v), y1 + 8), f"{v:g}", font=font(16), fill=SOFT, anchor="mt")
    for v, text in dashed:
        for x in range(int(x0), int(x1), 10):
            d.line((x, py(v), x + 5, py(v)), fill=SOFT)
        d.text((x0 + 8, py(v) - 3), text, font=font(16), fill=SOFT, anchor="lb")
    for x, y, colour in series:
        d.line([(px(a), min(max(py(b), y0), y1)) for a, b in zip(x, y) if a >= xs[0]], fill=colour, width=3, joint="curve")
    if now is not None:
        d.line((px(now), y0, px(now), y1), fill=INK, width=1)


def film(folder: Path) -> int:
    """All sensors at the same moments, 25 pictures per second: real time."""
    p, r = np.load(folder / "pictures.npz"), np.load(folder / "record.npz")
    pictures = {k: p[k] for k in ("head", "left_wrist", "gel1", "gel2")}
    t, began = r["t"] - r["began"], float(r["began"])
    names, times = r["labels"], r["times"]
    size, end = (1280, 720), float(t[-1])
    out = imageio_ffmpeg.write_frames(str(folder / "cycle.mp4"), size, fps=25, codec="libx264", quality=None, output_params=["-crf", "24", "-preset", "medium"])
    out.send(None)
    base = Image.new("RGB", size, BACK)
    d = ImageDraw.Draw(base)
    for x, y, text in ((20, 12, "頭部相機"), (560, 12, "手腕相機"), (1100, 12, "GF220 手指 1"), (1100, 322, "GF220 手指 2")):
        d.text((x, y), text, font=font(18), fill=SOFT)
    box, load_in = (70, 520, 1040, 680), r["plug_force"][:, 2]
    plot(d, box, [(t[::5], r["wrench"][::5, 2], "#8a8a8a"), (t[::5], load_in[::5], COLOUR["admittance"])], (0, end, 1), (-20, 40, 20),
         title="軸向力（N）", note="黃：真值；灰：由關節力矩推估，含實機誤差。橫軸是秒")
    for i, now in enumerate(times):
        im = base.copy()
        im.paste(Image.fromarray(pictures["head"][i]).resize((520, 390), Image.LANCZOS), (20, 40))
        im.paste(Image.fromarray(pictures["left_wrist"][i]).resize((520, 390), Image.LANCZOS), (560, 40))
        for k, y in (("gel1", 40), ("gel2", 350)):
            im.paste(Image.fromarray(pictures[k][i]).resize((160, 240), Image.LANCZOS), (1100, y))
        k, d = min(int(np.searchsorted(t, now)), len(t) - 1), ImageDraw.Draw(im)
        x = box[0] + now / end * (box[2] - box[0])
        d.line((x, box[1], x, box[3]), fill=INK)
        name = LABEL[str(names[min(int(now / 0.02), len(names) - 1)])]
        d.text((1080, 612), name, font=font(30), fill=INK)
        d.text((1080, 654), f"深度 {max(r['depth'][k], 0):.1f} mm　推力 {load_in[k]:.0f} N", font=font(17), fill=SOFT)
        out.send(np.asarray(im).tobytes())
    out.close()
    return len(times)


def summary(folder: Path) -> dict:
    """Curves thinned for the web page, and the numbers of all parts."""
    r = {p.stem: json.loads(p.read_text()) for p in folder.glob("*.json") if p.stem != "summary"}
    curves = {}
    for m in MODE:
        t = np.load(folder / f"{m}_0.5.npz")
        now, inside = t["t"] - t["t"][0], np.isin(t["phase"], ("touch", "search", "insert", "hold", "unplug"))
        keep = np.flatnonzero(inside)[::10]
        going_in = keep[now[keep] <= now[np.argmax(t["depth"])]]
        side = np.hypot(*t["plug_force"][:, :2].T)
        curves[m] = dict(t=now[keep].round(3).tolist(), depth=t["depth"][keep].round(3).tolist(), push=t["push"][keep].round(2).tolist(), side=side[keep].round(2).tolist(),
                         felt=t["wrench"][keep, 2].round(2).tolist(), going_in=len(going_in), x=(1e3 * (t["tcp"][keep, 0] - t["goal"][keep, 0])).round(3).tolist())
    s = dict(checks={p: x["checks"] for p, x in r.items()}, rows={m: r[m]["rows"] for m in MODE}, curves=curves, curve=r["curve"], starts=r["starts"]["rows"] + r["edge"]["rows"],
             false_seat=r["edge"]["false_seat"], again=r["edge"]["again"], retry=r["retry"], record={k: v for k, v in r["record"].items() if k != "checks"})
    (folder / "summary.json").write_text(json.dumps(s, ensure_ascii=False))
    return s


def page(folder: Path, s: dict):
    passed = all(ok for part in s["checks"].values() for ok in part.values())
    im = Image.new("RGB", (1800, 1640), BACK)
    d = ImageDraw.Draw(im)
    d.text((60, 36), "G3：手臂與插座接觸、三種控制模式" + ("　全部通過" if passed else "　有項目未通過"), font=font(38), fill=INK if passed else "#e66767")
    for i, m in enumerate(MODE):
        d.rectangle((60 + i * 130, 108, 84 + i * 130, 114), fill=COLOUR[m])
        d.text((94 + i * 130, 111), MODE[m], font=font(20), fill=INK, anchor="lm")
    c = s["curves"]
    part = lambda m, k: c[m][k][:c[m]["going_in"]]
    plot(d, (100, 220, 860, 560), [(part(m, "depth"), part(m, "push"), COLOUR[m]) for m in MODE], (0, 7, 1), (0, 50, 10), [(44.8, "G0 硬手 44.8"), (28.9, "設定值 28.9")],
         "推力對深度，插座側偏 0.5 mm", "縱軸 N，橫軸 mm")
    plot(d, (980, 220, 1740, 560), [(part(m, "depth"), part(m, "side"), COLOUR[m]) for m in MODE], (0, 7, 1), (0, 12, 4), (), "側向力對深度，同一次", "縱軸 N，橫軸 mm")
    head = ("模式", "側偏", "結果", "插入峰值", "最大推力", "拔出峰值", "最大側向力", "最大傾斜", "Fx 誤差", "Fz 誤差")
    at = (60, 170, 270, 470, 640, 810, 980, 1160, 1330, 1500)
    d.text((60, 640), "三種模式的一次完整插拔（力 N，角度°；誤差是停在插座內時的均方根）", font=font(26), fill=INK)
    word = lambda x: "完成" if x["result"] == "done" else {"not_found": "沒找到孔", "stopped": "力超限停止"}.get(x["result"], x["result"])
    num = lambda v: "—" if v is None else f"{v:.2f}"
    rows = [head] + [(MODE[m], f"{x['socket_error'][0]:g} mm", word(x) + ("" if x["grade"]["inserted"] else "，推力未消"[: 5 if x["result"] == "done" else 0]), f"{x['insert_peak']:.1f}", f"{x['grade']['max_push']:.1f}",
                      f"{x['unplug_peak']:.1f}", f"{x['side_force']:.1f}", f"{x['tilt']:.2f}", num(x["error_x"]), num(x["error_z"])) for m in MODE for x in s["rows"][m]]
    for i, row in enumerate(rows):
        y = 690 + i * 38
        for x, text in zip(at, row):
            d.text((x, y), text, font=font(20), fill=SOFT if i == 0 else INK)
        d.line((60, y + 31, 1740, y + 31), fill=GRID)
    y0 = 1090
    d.text((60, y0), "六種失敗起點（同一個 seed 重複兩次，差異為 0）", font=font(26), fill=INK)
    for i, row in enumerate([("起點", "判定", "深度 mm", "推力 N", "傾斜°")] + [(START[x["start"]], "正確" if x["found"] == x["start"] else f"判成 {x['found']}", f"{x['depth']:.2f}", f"{x['push']:.1f}", f"{x['tilt']:.1f}")
                                                                          for x in s["starts"] if x["seed"] == 0]):
        y = y0 + 50 + i * 38
        for x, text in zip((60, 280, 400, 520, 640), row):
            d.text((x, y), text, font=font(20), fill=SOFT if i == 0 else INK)
        d.line((60, y + 31, 740, y + 31), fill=GRID)
    curve, full = s["curve"], load("connector")["insertion_depth"]
    want = (np.array(curve["curve"]["force_shape_depth"]) * full, np.array(curve["curve"]["force_shape_ratio"]) * curve["curve"]["insert_peak"])
    plot(d, (900, y0 + 100, 1740, y0 + 400), [(*want, "#8a8a8a"), (curve["depth"], curve["force"], COLOUR["admittance"])], (0, 7, 1), (0, 30, 10), (),
         "匯入公開曲線（PIPE）後，手臂推出來的力", f"灰：匯入值；黃：模擬。最大差 {100 * curve['error']:.1f} %（門檻 10 %）")
    im.save(folder / "report.png")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--film", action="store_true", help="also make the film")
    a = p.parse_args()
    page(a.folder, summary(a.folder))
    if a.film:
        print(film(a.folder), "pictures in the film")


if __name__ == "__main__":
    main()
