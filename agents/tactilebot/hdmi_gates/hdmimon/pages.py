"""Server-side HTML for the Live / Records / Compare / Episode pages (inline SVG, no external assets)."""
from __future__ import annotations

import json
import time
from html import escape
from typing import Dict, List, Optional
from urllib.parse import quote

from . import __version__
from .data import (CONTACT_TARGET_S, CREEP_DEG_S, FORCE_CAPS_N, LANES, NODES, R13_LIMIT_DEG, phase_node)
from .svg import line_chart, phase_lane, scatter, sparkline

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mut:#667085;--line:#d9dee7;--grid:#eceff4;
--acc:#2563eb;--ok:#15803d;--bad:#c2410c;--warn:#a16207;--s1:#2563eb;--s2:#c2410c;--s3:#7c3aed;--s4:#0f766e;
--band:#eef2ff;--band2:#f0fdf4;--agent:#c2410c;--skill:#2563eb;--rec:#a16207}
@media (prefers-color-scheme: dark){:root{--bg:#0f1218;--card:#171b23;--ink:#e6e9ef;--mut:#98a2b3;--line:#2b3240;
--grid:#222835;--acc:#60a5fa;--ok:#4ade80;--bad:#fb923c;--warn:#facc15;--s1:#60a5fa;--s2:#fb923c;--s3:#c4b5fd;
--s4:#2dd4bf;--band:#1c2333;--band2:#16261d;--agent:#fb923c;--skill:#60a5fa;--rec:#facc15}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.45 system-ui,-apple-system,"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif}
header{display:flex;gap:18px;align-items:center;padding:10px 16px;background:var(--card);border-bottom:1px solid var(--line);
position:sticky;top:0;z-index:2;flex-wrap:wrap}header b{font-size:15px}header nav a{margin-right:14px;color:var(--mut);text-decoration:none}
header nav a.on{color:var(--acc);font-weight:600}main{max-width:1180px;margin:0 auto;padding:14px 16px 40px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:12px 0}
h1{font-size:18px;margin:6px 0}h2{font-size:15px;margin:0 0 8px}h3{font-size:13px;margin:10px 0 4px;color:var(--mut)}
.mut{color:var(--mut)}.small{font-size:12px}.chip{display:inline-block;padding:1px 8px;border-radius:10px;border:1px solid var(--line);
font-size:12px;margin:0 4px 4px 0}.chip.ok{color:var(--ok);border-color:var(--ok)}.chip.bad{color:var(--bad);border-color:var(--bad)}
.chip.run{color:var(--acc);border-color:var(--acc)}.chip.skill{color:var(--skill);border-color:var(--skill)}
.chip.agent{color:var(--agent);border-color:var(--agent)}.chip.rec{color:var(--rec);border-color:var(--rec)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
.tile{border:1px solid var(--line);border-radius:8px;padding:8px 10px}.tile .v{font-size:20px;font-weight:600}
.tile .k{font-size:12px;color:var(--mut)}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{padding:4px 6px;border-bottom:1px solid var(--line);text-align:left;
white-space:nowrap}table.wrap td,table.wrap th{white-space:normal}th{color:var(--mut);font-weight:600;position:sticky;top:0;background:var(--card)}td.num,th.num{text-align:right}
.scroll{overflow-x:auto}a{color:var(--acc)}
.nodes{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}.node{border:1px solid var(--line);border-radius:8px;padding:4px 8px;min-width:86px}
.node b{display:block;font-size:12px}.node span{font-size:11px;color:var(--mut)}.node.done{border-color:var(--ok)}
.node.cur{border-color:var(--acc);box-shadow:0 0 0 2px var(--acc) inset}.node.na{opacity:.55;border-style:dashed}
.ladder{display:flex;gap:6px;flex-wrap:wrap}.ladder div{border:1px solid var(--line);border-radius:8px;padding:6px 10px;min-width:150px}
.ladder .on{border-color:var(--acc);box-shadow:0 0 0 2px var(--acc) inset}.ladder .used{border-color:var(--ok)}
svg.chart{width:100%;height:auto;display:block}svg .plot{fill:none;stroke:var(--line)}svg .grid{stroke:var(--grid)}
svg .tick,svg .legend,svg .lanel,svg .bandl{fill:var(--mut);font-size:10px}svg .axl{fill:var(--mut);font-size:11px}
svg .ln{fill:none;stroke-width:1.4}svg .ln.s1{stroke:var(--s1)}svg .ln.s2{stroke:var(--s2)}svg .ln.s3{stroke:var(--s3)}
svg .ln.s4{stroke:var(--s4)}svg .ln.dash{stroke:var(--mut);stroke-dasharray:4 3}
svg .key.s1{fill:var(--s1)}svg .key.s2{fill:var(--s2)}svg .key.s3{fill:var(--s3)}svg .key.s4{fill:var(--s4)}svg .key.dash{fill:var(--mut)}
svg .ref{stroke:var(--mut);stroke-dasharray:5 3}svg .refl{fill:var(--mut);font-size:10px}
svg .ref.lim{stroke:var(--bad)}svg .refl.lim{fill:var(--bad)}svg .ref.cap5{stroke:var(--warn)}svg .refl.cap5{fill:var(--warn)}
svg .ref.ct{stroke:var(--acc);stroke-dasharray:none}svg .refl.ct{fill:var(--acc)}svg .ref.now{stroke:var(--acc);stroke-width:2;stroke-dasharray:none}
svg .band{fill:var(--band)}svg .band.b2{fill:var(--band2)}svg .lanebg{fill:var(--bg)}svg .lanebg.alt{fill:var(--card)}
svg .seg{fill:var(--s1)}svg .seg.n0{fill:var(--mut)}svg .seg.n4,svg .seg.n5{fill:var(--s3)}svg .seg.n6{fill:var(--s4)}
svg .seg.n7{fill:var(--s2)}svg .cm.skill{fill:var(--skill)}svg .cm.agent{fill:var(--agent)}svg .cm.rec{fill:var(--rec)}
svg .dot.s1{fill:var(--s1)}svg .dot.s2{fill:var(--s2)}svg.spark{width:260px;height:46px}
form.inline{display:flex;gap:10px;align-items:center;flex-wrap:wrap}select,input{font:inherit;padding:3px 6px;background:var(--card);
color:var(--ink);border:1px solid var(--line);border-radius:6px}button{font:inherit;padding:3px 12px;border-radius:6px;border:1px solid var(--acc);
background:var(--acc);color:#fff}.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:820px){.two{grid-template-columns:1fr}}
pre.ev{white-space:pre-wrap;font-size:11.5px;background:var(--bg);padding:8px;border-radius:6px;max-height:220px;overflow:auto}
"""


def fmt(v, nd=2, unit="") -> str:
    if v is None:
        return '<span class="mut">n/a</span>'
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (int, float)):
        return f"{v:.{nd}f}{unit}"
    return escape(str(v))


def link_ep(ep_id: str, text: Optional[str] = None) -> str:
    return f'<a href="/episode?id={quote(ep_id, safe="")}">{escape(text or ep_id)}</a>'


def page(title: str, active: str, body: str, refresh: Optional[int] = None, footer: str = "") -> str:
    nav = "".join(f'<a class="{"on" if active == k else ""}" href="/{k}">{label}</a>'
                  for k, label in (("live", "Live 即時"), ("records", "Records 紀錄"), ("compare", "Compare 比較")))
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    return (f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">{meta}<title>{escape(title)}</title>'
            f'<style>{CSS}</style></head><body><header><b>hdmimon · HDMI ForceHarness monitor</b><nav>{nav}</nav>'
            f'<span class="mut small">唯讀 · fhmon 版式 · v{__version__}</span></header><main>{body}'
            f'<p class="mut small">{footer}</p></main></body></html>')


# --------------------------------------------------------------------------- episode panels
def _status_chip(s: dict) -> str:
    st = s.get("status")
    cls = {"finished": "ok", "running": "run", "error": "bad", "failed": "bad"}.get(st, "")
    return f'<span class="chip {cls}">{escape(str(st))}</span>'


def tiles(s: dict) -> str:
    def tile(k, v, good: Optional[bool] = None, sub=""):
        cls = "" if good is None else ("ok" if good else "bad")
        return f'<div class="tile"><div class="k">{k}</div><div class="v {cls}">{v}</div><div class="k">{sub}</div></div>'

    r13 = s.get("r13_deg")
    src = {"diagnostic": "diagnostic.npz（socket 接觸）", "rotation_proxy": "rotation.npz 代理（偏大）"}.get(
        s.get("r13_source"), "無資料")
    rim, hole = s.get("rim_peak_n"), s.get("in_hole_peak_n")
    return '<div class="tiles">' + "".join([
        tile("真值插到底", fmt(s.get("truth_seated")), s.get("truth_seated"), f"深度 {fmt(s.get('truth_depth_mm'), 3)} mm"),
        tile("孔口峰值 (≤3 N)", fmt(rim, 2, " N"), None if rim is None else rim <= FORCE_CAPS_N[0]),
        tile("孔內峰值 (≤5 N)", fmt(hole, 2, " N"), None if hole is None else hole <= FORCE_CAPS_N[1]),
        tile(f"接觸時間 (≤{CONTACT_TARGET_S:.0f} s)", fmt(s.get("contact_s"), 2, " s"),
             None if s.get("contact_s") is None else s["contact_s"] <= CONTACT_TARGET_S, "首次接觸 → unload 結束"),
        tile(f"R13 自身轉動 (<{R13_LIMIT_DEG}°)", ("≈" if s.get("r13_source") == "rotation_proxy" and r13 is not None else "")
             + fmt(r13, 3, "°"), None if r13 is None else r13 < R13_LIMIT_DEG, src),
        tile("unload / withdraw", f'{fmt(s.get("unload_result"))} / {fmt(s.get("withdraw_result"))}', None,
             f'outcome {escape(str(s.get("outcome")))}'),
    ]) + "</div>"


def node_chips(visited: List[str], current: Optional[str] = None) -> str:
    out = ['<div class="nodes">']
    for key, label in NODES:
        if key == "N2":
            cls, note = "na", "未量測（無 check_inhand）"
        elif key == current:
            cls, note = "cur", "進行中"
        elif key in visited:
            cls, note = "done", "✓ 經過"
        else:
            cls, note = "", "—"
        out.append(f'<div class="node {cls}"><b>{key} {label}</b><span>{note}</span></div>')
    out.append("</div>")
    return "".join(out)


def panel_nodes(s: dict, current: Optional[str] = None, now_x: Optional[float] = None) -> str:
    segs = s.get("segments") or []
    marks = []
    if s.get("t_first_contact") is not None:
        marks.append((s["t_first_contact"], "首次接觸" + ("(代理)" if s.get("r13_source") == "rotation_proxy" else ""), "ct"))
    lane = phase_lane(segs, LANES, phase_node, calls=s.get("calls") or [], marks=marks, now_x=now_x) if segs else \
        '<p class="mut">沒有階段資料（motion.json / diagnostic.npz 尚未寫出）。</p>'
    return (f'<div class="card"><h2>(a) 節點／階段列 · N0–N7</h2>{node_chips(s.get("nodes_visited") or [], current)}'
            f'{lane}<p class="mut small">對應：observation_*／observe_hold → N0（視覺）；align_above／approach／'
            f'pre_descent_hold → N1；vertical_entry → N3；insert → N4/N5；unload → N6；withdraw → N7。'
            f'呼叫列三角形：藍 = code skill (L0)，橘 = agent (L2)。呼叫時段由階段推得（≈）。</p></div>')


def _params(p) -> str:
    if not p:
        return ""
    txt = ", ".join(f"{k}={(round(v, 3) if isinstance(v, float) else v)}" for k, v in list(p.items())[:6])
    return escape(txt[:120])


def panel_calls(s: dict) -> str:
    calls = s.get("calls") or []
    if not calls:
        return ('<div class="card"><h2>(b) 每個呼叫的來源</h2><p class="mut">沒有呼叫紀錄（vision.json 或 runner JSONL）。'
                '</p></div>')
    rows = []
    for c in calls:
        tag = {"L0": ("skill", "code skill · L0"), "L1": ("rec", "recovery · L1"), "L2": ("agent", "agent · L2")}[
            c.get("layer", "L0")]
        retry = ' <span class="chip">內建重試</span>' if c.get("retry") else ""
        t = "" if c.get("t0") is None else f"≈{c['t0']:.1f}–{c['t1']:.1f}"
        rows.append(f'<tr><td>{c["n"]:02d}</td><td><span class="chip {tag[0]}">{tag[1]}</span>{retry}</td>'
                    f'<td>{escape(c.get("node", "?"))}</td><td><b>{escape(c["name"])}</b></td><td>{_params(c.get("params"))}</td>'
                    f'<td>{escape(str(c.get("termination")))}</td><td class="num">{fmt(c.get("duration_s"), 2)}</td>'
                    f'<td class="num">{t}</td></tr>')
    srcs = "vision.json（固定程式 = code skill）" + (
        f"；runner JSONL：{escape(', '.join(s.get('runner_logs') or []))}" if s.get("runner_logs") else
        "；無 runner JSONL（本 episode 沒有 agent 呼叫）")
    return (f'<div class="card"><h2>(b) 每個呼叫的來源：code skill (L0) 或 agent (L2)</h2><div class="scroll"><table>'
            f'<tr><th>#</th><th>來源</th><th>節點</th><th>原語</th><th>參數</th><th>結束</th><th class="num">時長 s</th>'
            f'<th class="num">時段 s</th></tr>{"".join(rows)}</table></div><p class="mut small">資料：{srcs}</p></div>')


def panel_ladder(s: dict) -> str:
    esc = s.get("escalation") or {"counts": {}, "current": None}
    cnt = esc.get("counts") or {}
    cur = esc.get("current")

    def box(key, title, note):
        cls = "on" if key == cur else ("used" if cnt.get(key) else "")
        return f'<div class="{cls}"><b>{key}</b> {title}<br><span class="mut small">{note}</span></div>'

    return ('<div class="card"><h2>(c) 升級層</h2><div class="ladder">'
            + box("L0", "code skill", f"{cnt.get('L0', 0)} 次呼叫，內建重試 {esc.get('retries', 0)} 次")
            + box("L1", "已准入 recovery", f"{cnt.get('L1', 0)} 次（recovery 庫尚未建立）")
            + box("L2", "ForceHarness agent", f"{cnt.get('L2', 0)} 次（runner JSONL）")
            + '<div><b>L3</b> 離線<br><span class="mut small">人工／離線分析</span></div></div>'
            + f'<p class="mut small">目前層：<b>{escape(str(cur))}</b>。L0 = 0 token，失敗才升級。</p></div>')


def panel_rotation(s: dict) -> str:
    ser = s.get("series") or {}
    rot = ser.get("rotation") or []
    out = ['<div class="card"><h2>(d) 觸覺／手中轉動 · R13 與力</h2>']
    if not rot:
        out.append('<p class="mut">沒有手中轉動資料（無 rotation.npz／diagnostic.npz，或沒有接觸）。</p>')
    elif ser.get("air"):
        out.append('<h3>空中對照（無接觸）：自動作開始起的手中轉動</h3>')
        t_end = rot[-1][0]
        out.append(line_chart([dict(name="手中轉動 (空中)", points=rot, cls="s1"),
                               dict(name=f"蠕變 {CREEP_DEG_S}°/s", points=[[0, 0], [t_end, CREEP_DEG_S * t_end]],
                                    cls="dash")],
                              x_label="自動作開始 (s)", y_label="轉動 (°)", hlines=[(R13_LIMIT_DEG, f"{R13_LIMIT_DEG}°", "lim")],
                              aria="空中手中轉動"))
    else:
        t_end = rot[-1][0]
        ct = s.get("contact_s")
        tu = ser.get("t_unload_end")
        creep = [[0, 0], [t_end, CREEP_DEG_S * t_end]]
        vl = [(0.0, "首次接觸", "ct"), (CONTACT_TARGET_S, f"目標 ≤{CONTACT_TARGET_S:.0f} s", "lim")]
        if tu is not None:
            vl.append((tu, f"unload 結束：接觸 {tu:.1f} s", "ct"))
        proxy = s.get("r13_source") == "rotation_proxy"
        out.append(f'<h3>plug-in-hand 自身 SO(3) 變化（參考 = 首次接觸前一 tick{"，代理" if proxy else ""}）</h3>')
        out.append(line_chart([dict(name="自身轉動", points=rot, cls="s1"),
                               dict(name=f"模擬抓取蠕變 ≈{CREEP_DEG_S}°/s", points=creep, cls="dash")],
                              x_label="自首次接觸起的時間 (s)", y_label="轉動 (°)",
                              hlines=[(R13_LIMIT_DEG, f"R13 {R13_LIMIT_DEG}°", "lim")], vlines=vl, y_include=[0, R13_LIMIT_DEG],
                              aria="手中轉動對接觸時間"))
        r13 = s.get("r13_deg")
        out.append(f'<p class="small">R13 = <b>{fmt(r13, 3, "°")}</b>（{"代理，" if proxy else ""}'
                   f'unload 結束時），接觸時間 <b>{fmt(ct, 2, " s")}</b>，到 episode 結束 {fmt(s.get("rot_to_end_deg"), 3, "°")}。'
                   f'<span class="mut"> 模擬抓取不論有無接觸都會以約 {CREEP_DEG_S}°/s 蠕變（IPC 平滑摩擦，eps 1e-3），'
                   f'所以 0.2° 等於接觸時間 ≲ 11 s；這是引擎假象，不是真實限制。模擬門檻 11-25 放寬到 0.3°。</span></p>')
    ax, lat, mom = ser.get("axial"), ser.get("lateral"), ser.get("moment")
    if ax:
        caps = FORCE_CAPS_N
        hl = [(caps[0], "3 N 孔口上限", "lim"), (caps[1], "5 N 原語上限", "cap5"),
              (-caps[0], "−3 N", "lim"), (-caps[1], "−5 N", "cap5")]
        bands = [(a, b, p.replace("fh_", ""), "b2" if i % 2 else "")
                 for i, (p, a, b) in enumerate(ser.get("force_segments") or [])]
        out.append('<h3>力（已歸零 tared，控制座標 H，插頭尖端）</h3>')
        out.append(line_chart([dict(name="軸向 Fz", points=ax, cls="s1"), dict(name="側向 |Fxy|", points=lat, cls="s2")],
                              x_label="自首次接觸起的時間 (s)", y_label="N", hlines=hl, bands=bands,
                              vlines=[(0.0, "首次接觸", "ct")], y_include=[-1, caps[0]], aria="力曲線"))
        out.append(line_chart([dict(name="尖端力矩 |M|", points=mom, cls="s3")], height=160,
                              x_label="自首次接觸起的時間 (s)", y_label="N·mm", bands=bands,
                              vlines=[(0.0, "首次接觸", "ct")], aria="力矩曲線"))
        out.append(f'<p class="mut small">峰值：|Fz| {fmt(s.get("peak_axial_n"), 2, " N")}，|Fxy| '
                   f'{fmt(s.get("peak_lateral_n"), 2, " N")}，|M| {fmt(s.get("peak_moment_nmm"), 1, " N·mm")}。'
                   f'推入為正 Fz，拔出為負。</p>')
    elif rot:
        out.append('<p class="mut small">此 episode 沒有 diagnostic.npz，無力曲線。</p>')
    out.append("</div>")
    return "".join(out)


def episode_body(s: dict, current_node: Optional[str] = None, now_x: Optional[float] = None) -> str:
    notes = "".join(f'<p class="warn small">{escape(n)}</p>' for n in s.get("notes") or [])
    head = (f'<h1>{escape(s["batch"])} / {escape(s["condition"])} / {escape(s["attempt"])}</h1>'
            f'<div>{_status_chip(s)}<span class="chip">{escape(str(s.get("kind")))}</span>'
            f'<span class="chip">{escape(str(s.get("program")))}</span>'
            f'<span class="chip">oracle {escape(str(s.get("oracle")))}</span>'
            f'<span class="chip">模擬 {fmt(s.get("sim_s"), 1, " s")}</span>'
            f'<span class="chip">牆鐘 {fmt(s.get("runtime_s"), 0, " s")}</span>'
            f'<span class="chip">{escape(str((s.get("escalation") or {}).get("current")))}</span>'
            f'<a class="small" href="/api/fhmon?id={quote(s["id"], safe="")}">fhmon episode.json</a> · '
            f'<a class="small" href="/api/episode?id={quote(s["id"], safe="")}">summary JSON</a></div>{notes}')
    return (f'<div class="card">{head}{tiles(s)}</div>' + panel_nodes(s, current_node, now_x) + panel_calls(s)
            + panel_ladder(s) + panel_rotation(s))


# --------------------------------------------------------------------------- live
def live_body(state: dict, latest: Optional[dict], refresh: int) -> str:
    out = []
    running = state.get("running") or []
    if not running:
        out.append('<div class="card"><h2>執行中</h2><p class="mut">目前沒有執行中的 episode（chain.log 中沒有未結束的 launch，'
                   'or run.log 超過 10 分鐘未更新）。</p></div>')
    for r in running:
        run = r.get("run") or {}
        prog = r.get("progress") or []
        spark = sparkline([(p["elapsed_s"], p["step"]) for p in prog
                           if p.get("elapsed_s") is not None and p.get("step") is not None])
        last = prog[-1] if prog else {}
        ev = "\n".join(run.get("events") or [])
        node = run.get("node")
        out.append(
            f'<div class="card"><h2>執行中 · {escape(r["batch"])} / {escape(str(r["name"]))}'
            f'{" / attempt" + str(r["attempt"]) if r.get("attempt") else ""}</h2>'
            f'<div class="tiles"><div class="tile"><div class="k">模擬步</div><div class="v">{fmt(run.get("step"), 0)}</div>'
            f'<div class="k">run.log 最後一行</div></div>'
            f'<div class="tile"><div class="k">模擬時間（步 × 1/120 s）</div><div class="v">{fmt(run.get("sim_s"), 1, " s")}</div>'
            f'<div class="k">含抓取前設定</div></div>'
            f'<div class="tile"><div class="k">模擬器運行（牆鐘）</div><div class="v">{fmt(run.get("wall_running_s"), 0, " s")}</div>'
            f'<div class="k">chain 進度 {fmt(last.get("elapsed_s"), 0, " s")}</div></div>'
            f'<div class="tile"><div class="k">批次進度</div><div class="v">{r["launches_finished"]}/{r["launches"]}</div>'
            f'<div class="k">launch 完成／已啟動</div></div></div>'
            f'<h3>推估目前節點（由最新 [vision_entry] 事件）</h3>{node_chips([], node)}'
            f'<div class="two"><div><h3>模擬步 vs 牆鐘（chain.log progress）</h3>{spark}</div>'
            f'<div><h3>最近事件</h3><pre class="ev">{escape(ev) or "（尚無事件）"}</pre></div></div>'
            f'<p class="mut small">輸出：{escape(str(r.get("out")))} · 每 {refresh} s 自動更新'
            f'{" · " + link_ep(r["id"], "episode 頁") if r.get("id") else ""}</p></div>')
    if latest:
        out.append(f'<div class="card"><h2>最近完成：{link_ep(latest["id"])}</h2>'
                   f'<p class="mut small">完成後自動顯示其資料；新的 episode 完成時此區會換掉。</p></div>')
        out.append(episode_body(latest))
    recent = state.get("recent") or []
    if recent:
        rows = "".join(
            f'<tr><td>{escape(r["batch"])}</td><td>{link_ep(r["id"], r["name"]) if r.get("id") else escape(str(r["name"]))}</td>'
            f'<td>{escape(str((r.get("finished") or {}).get("rc")))}</td>'
            f'<td>{escape(str((r.get("checked") or {}).get("outcome") or ""))}</td>'
            f'<td>{time.strftime("%m-%d %H:%M", time.localtime(r["finished_t"])) if r.get("finished_t") else ""}</td></tr>'
            for r in recent)
        out.append(f'<div class="card"><h2>最近結束的 launch</h2><table><tr><th>batch</th><th>launch</th><th>rc</th>'
                   f'<th>outcome</th><th>時間</th></tr>{rows}</table></div>')
    return "".join(out)


# --------------------------------------------------------------------------- records
REC_COLS = (("batch", "batch"), ("condition", "condition"), ("kind", "類型"), ("status", "狀態"), ("outcome", "outcome"),
            ("truth_seated", "真值到底"), ("truth_depth_mm", "深度 mm"), ("rim_peak_n", "孔口峰 N"),
            ("in_hole_peak_n", "孔內峰 N"), ("contact_s", "接觸 s"), ("r13_deg", "R13 °"),
            ("unload_result", "unload"), ("withdraw_result", "withdraw"), ("layer", "層"))


def _cell(r: dict, key: str) -> str:
    v = r.get(key)
    if key == "condition":
        return f'<td>{link_ep(r["id"], r["condition"] + ("" if r["attempt"] == "attempt1" else " · " + r["attempt"]))}</td>'
    if key == "truth_seated":
        return f'<td class="{"ok" if v else ("bad" if v is False else "")}">{fmt(v)}</td>'
    if key == "rim_peak_n":
        return f'<td class="num {"bad" if v is not None and v > FORCE_CAPS_N[0] else ""}">{fmt(v, 2)}</td>'
    if key == "in_hole_peak_n":
        return f'<td class="num {"bad" if v is not None and v > FORCE_CAPS_N[1] else ""}">{fmt(v, 2)}</td>'
    if key == "contact_s":
        cls = "" if v is None else ("ok" if v <= CONTACT_TARGET_S else "bad")
        pre = "≈" if v is not None and r.get("r13_source") == "rotation_proxy" else ""
        return f'<td class="num {cls}">{pre}{fmt(v, 1)}</td>'
    if key == "r13_deg":
        cls = "" if v is None else ("ok" if v < R13_LIMIT_DEG else "bad")
        pre = "≈" if v is not None and r.get("r13_source") == "rotation_proxy" else ""
        return f'<td class="num {cls}">{pre}{fmt(v, 3)}</td>'
    if key == "truth_depth_mm":
        return f'<td class="num">{fmt(v, 2)}</td>'
    if key == "status":
        return f'<td>{_status_chip(r)}</td>'
    return f'<td>{fmt(v) if v is not None else ""}</td>'


def records_body(rows: List[dict], batches: List[str], sel_batch: str, controls: bool, q: str) -> str:
    opts = '<option value="">全部 batch</option>' + "".join(
        f'<option {"selected" if b == sel_batch else ""}>{escape(b)}</option>' for b in batches)
    form = (f'<form class="inline" method="get" action="/records"><select name="batch">{opts}</select>'
            f'<label><input type="checkbox" name="controls" value="1" {"checked" if controls else ""}> 含空中對照 replay</label>'
            f'<input name="q" placeholder="篩選 outcome / condition" value="{escape(q)}"><button>篩選</button></form>')
    head = "".join(f'<th class="{"num" if k in ("truth_depth_mm", "rim_peak_n", "in_hole_peak_n", "contact_s", "r13_deg") else ""}">'
                   f'{label}</th>' for k, label in REC_COLS)
    body = "".join("<tr>" + "".join(_cell(r, k) for k, _ in REC_COLS) + "</tr>" for r in rows)
    return (f'<div class="card"><h2>Records · {len(rows)} 個 episode</h2>{form}</div>'
            f'<div class="card scroll"><table><tr>{head}</tr>{body}</table>'
            f'<p class="mut small">R13 = plug-in-hand 自身 SO(3) 變化（首次 socket 接觸前一 tick → 最後 unload tick），門檻 &lt;{R13_LIMIT_DEG}°（模擬，11-25 由 0.2° 放寬）；'
            f'接觸時間 = (最後 unload tick − 首次接觸 tick) × dt，目標 ≤11 s。「≈」= 無 diagnostic.npz，用 rotation.npz '
            f'代理（自 vertical_entry 起點，偏大）。孔口峰 = peak_entry_n（≤3 N），孔內峰 = peak_in_hole_n（≤5 N）。</p></div>')


# --------------------------------------------------------------------------- compare
def compare_body(batches: List[str], a: str, b: str, sa: dict, sb: dict, ra: List[dict], rb: List[dict]) -> str:
    def opts(sel):
        return "".join(f'<option {"selected" if x == sel else ""}>{escape(x)}</option>' for x in batches)

    form = (f'<form class="inline" method="get" action="/compare">A <select name="a">{opts(a)}</select> '
            f'B <select name="b">{opts(b)}</select><button>比較</button></form>')

    def px(s):
        return "≈" if "rotation_proxy" in (s.get("r13_sources") or []) else ""

    def frac(n, d):
        return f"{n}/{d}" if d else "n/a"

    lines = [
        ("插入 episode（完成／執行中）", lambda s: f'{s["finished"]} / {s["running"]}'),
        ("真值插到底", lambda s: frac(s["seated"], s["finished"])),
        ("outcome", lambda s: escape(", ".join(f"{k} {v}" for k, v in sorted(s["outcomes"].items())))),
        ("孔口峰值 中位／最大 (≤3 N)", lambda s: f'{fmt(s["rim_median"])} / {fmt(s["rim_max"])} N · 超限 {s["rim_over_3"]}'),
        ("孔內峰值 中位／最大 (≤5 N)", lambda s: f'{fmt(s["hole_median"])} / {fmt(s["hole_max"])} N · 超限 {s["hole_over_5"]}'),
        ("接觸時間 中位 (≤11 s)", lambda s: f'{px(s)}{fmt(s["contact_median"], 1, " s")} · 達標 '
                                         f'{frac(s["contact_ok"], s["contact_n"])}'),
        (f"R13 中位／最大 (<{R13_LIMIT_DEG}°)", lambda s: f'{px(s)}{fmt(s["r13_median"], 3, "°")} / {px(s)}{fmt(s["r13_max"], 3, "°")}'
                                          f' · 達標 {frac(s["r13_ok"], s["r13_n"])}'),
        ("R13 資料來源", lambda s: escape(", ".join(s["r13_sources"]) or "n/a")
         + ("（≈ 代理：自 vertical_entry 起點，偏大）" if px(s) else "")),
        ("unload 成功 / withdraw clear", lambda s: f'{s["unload_ok"]} / {s["withdraw_clear"]}'),
        ("空中對照 replay", lambda s: str(s["controls"])),
    ]
    trs = "".join(f'<tr><th>{k}</th><td>{f(sa)}</td><td>{f(sb)}</td></tr>' for k, f in lines)
    summary = (f'<div class="card scroll"><h2>摘要</h2><table class="wrap"><tr><th></th><th>A · {escape(a)}</th><th>B · {escape(b)}</th></tr>'
               f'{trs}</table></div>')
    pts = []
    for name, rows, cls in ((a, ra, "s1"), (b, rb, "s2")):
        p = [(r["contact_s"], r["r13_deg"], r["condition"]) for r in rows
             if r.get("kind") == "insert" and r.get("contact_s") is not None and r.get("r13_deg") is not None]
        pts.append(dict(name=f"{name} ({len(p)})", cls=cls, points=p))
    xmax = max([p[0] for g in pts for p in g["points"]] + [CONTACT_TARGET_S * 1.5])
    chart = scatter(pts, x_label="接觸時間 (s)", y_label="R13 自身轉動 (°)",
                    hlines=[(R13_LIMIT_DEG, f"R13 {R13_LIMIT_DEG}°", "lim")], vlines=[(CONTACT_TARGET_S, "11 s", "lim")],
                    lines=[((0, 0), (xmax, CREEP_DEG_S * xmax), f"蠕變 {CREEP_DEG_S}°/s", "dash")],
                    x_range=(0, xmax * 1.05), aria="R13 對接觸時間")
    sc = (f'<div class="card"><h2>R13 vs 接觸時間</h2>{chart}<p class="mut small">虛線 = 模擬抓取蠕變 {CREEP_DEG_S}°/s × '
          f'接觸時間；落在線附近表示轉動主要來自蠕變。無 diagnostic.npz 的 batch 為代理值（偏大）。</p></div>')
    by_a = {r["condition"]: r for r in ra if r.get("kind") == "insert"}
    by_b = {r["condition"]: r for r in rb if r.get("kind") == "insert"}
    conds = sorted(set(by_a) | set(by_b))

    def cells(r):
        if not r:
            return '<td colspan="6" class="mut">—</td>'
        return (f'<td>{link_ep(r["id"], str(r.get("outcome") or r.get("status")))}</td>{_cell(r, "truth_seated")}{_cell(r, "rim_peak_n")}'
                f'{_cell(r, "in_hole_peak_n")}{_cell(r, "contact_s")}{_cell(r, "r13_deg")}')

    hdr = "<th>outcome</th><th>到底</th><th>孔口 N</th><th>孔內 N</th><th>接觸 s</th><th>R13 °</th>"
    rows = "".join(f'<tr><td>{escape(c)}</td>{cells(by_a.get(c))}{cells(by_b.get(c))}</tr>' for c in conds)
    table = (f'<div class="card scroll"><h2>逐條件並排</h2><table><tr><th></th><th colspan="6">A · {escape(a)}</th>'
             f'<th colspan="6">B · {escape(b)}</th></tr><tr><th>condition</th>{hdr}{hdr}</tr>{rows}</table></div>')
    return f'<div class="card"><h2>Compare</h2>{form}</div>' + summary + sc + table


def json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, default=str)
