"""Inline SVG charts (no JavaScript, no CDN). Colours come from CSS classes defined in pages.CSS."""
from __future__ import annotations

import math
from html import escape
from typing import Iterable, List, Optional, Sequence, Tuple


def nice_ticks(lo: float, hi: float, n: int = 5) -> List[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return [lo]
    raw = (hi - lo) / max(n, 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.ceil(lo / step) * step
    out = []
    v = start
    while v <= hi + 1e-9 * step:
        out.append(round(v, 10))
        v += step
    return out


def _fmt(v: float) -> str:
    if abs(v) >= 100 or v == int(v):
        return f"{v:.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}"
    return f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) >= 0.01 else f"{v:.3f}"


class Frame:
    def __init__(self, width, height, x_range, y_range, pad=(46, 14, 18, 34)):
        self.w, self.h = width, height
        self.l, self.r, self.t, self.b = pad
        self.x0, self.x1 = x_range
        self.y0, self.y1 = y_range
        if self.x1 <= self.x0:
            self.x1 = self.x0 + 1
        if self.y1 <= self.y0:
            self.y1 = self.y0 + 1

    def x(self, v):
        return self.l + (v - self.x0) / (self.x1 - self.x0) * (self.w - self.l - self.r)

    def y(self, v):
        return self.h - self.b - (v - self.y0) / (self.y1 - self.y0) * (self.h - self.t - self.b)

    def clamp_y(self, v):
        return min(max(v, self.y0), self.y1)


def _range(vals: Iterable[float], include: Sequence[float] = (), pad: float = 0.05) -> Tuple[float, float]:
    v = [x for x in vals if x is not None and math.isfinite(x)] + list(include)
    if not v:
        return 0.0, 1.0
    lo, hi = min(v), max(v)
    if hi - lo < 1e-9:
        lo, hi = lo - 0.5, hi + 0.5
    span = hi - lo
    return lo - pad * span, hi + pad * span


def axes(f: Frame, x_label: str, y_label: str) -> List[str]:
    out = [f'<rect class="plot" x="{f.l}" y="{f.t}" width="{f.w - f.l - f.r}" height="{f.h - f.t - f.b}"/>']
    for v in nice_ticks(f.x0, f.x1, 8):
        X = f.x(v)
        out.append(f'<line class="grid" x1="{X:.1f}" y1="{f.t}" x2="{X:.1f}" y2="{f.h - f.b}"/>'
                   f'<text class="tick" x="{X:.1f}" y="{f.h - f.b + 13}" text-anchor="middle">{_fmt(v)}</text>')
    for v in nice_ticks(f.y0, f.y1, 4):
        Y = f.y(v)
        out.append(f'<line class="grid" x1="{f.l}" y1="{Y:.1f}" x2="{f.w - f.r}" y2="{Y:.1f}"/>'
                   f'<text class="tick" x="{f.l - 5}" y="{Y + 3.5:.1f}" text-anchor="end">{_fmt(v)}</text>')
    out.append(f'<text class="axl" x="{(f.l + f.w - f.r) / 2:.0f}" y="{f.h - 3}" text-anchor="middle">{escape(x_label)}</text>')
    out.append(f'<text class="axl" x="10" y="{f.t + (f.h - f.t - f.b) / 2:.0f}" text-anchor="middle" '
               f'transform="rotate(-90 10 {f.t + (f.h - f.t - f.b) / 2:.0f})">{escape(y_label)}</text>')
    return out


def line_chart(series: List[dict], *, width=820, height=230, x_label="", y_label="", hlines=(), vlines=(),
               bands=(), x_range=None, y_range=None, y_include=(), aria="chart", legend=True) -> str:
    """series: [{name, points:[[x,y],...], cls}] ; hlines/vlines: [(value, label, cls)] ; bands: [(x0,x1,label,cls)]."""
    xs = [p[0] for s in series for p in s.get("points") or []]
    ys = [p[1] for s in series for p in s.get("points") or []]
    if x_range is None:
        x_range = _range(xs + [v for v, *_ in vlines], pad=0.0)
    if y_range is None:
        y_range = _range(ys, include=list(y_include) + [v for v, *_ in hlines])
    f = Frame(width, height, x_range, y_range, pad=(46, 14, 30 if legend and series else 18, 34))
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(aria)}">']
    out += axes(f, x_label, y_label)
    for x0, x1, label, cls in bands:
        a, b = max(x0, f.x0), min(x1, f.x1)
        if b <= a:
            continue
        out.append(f'<rect class="band {cls}" x="{f.x(a):.1f}" y="{f.t}" width="{f.x(b) - f.x(a):.1f}" '
                   f'height="{f.h - f.t - f.b}"><title>{escape(label)}</title></rect>')
        if f.x(b) - f.x(a) > 34:
            out.append(f'<text class="bandl" x="{f.x(a) + 3:.1f}" y="{f.t + 10}">{escape(label)}</text>')
    for v, label, cls in hlines:
        if not (f.y0 <= v <= f.y1):
            continue
        Y = f.y(v)
        out.append(f'<line class="ref {cls}" x1="{f.l}" y1="{Y:.1f}" x2="{f.w - f.r}" y2="{Y:.1f}"/>'
                   f'<text class="refl {cls}" x="{f.w - f.r - 3}" y="{Y - 3:.1f}" text-anchor="end">{escape(label)}</text>')
    for v, label, cls in vlines:
        if v is None or not (f.x0 <= v <= f.x1):
            continue
        X = f.x(v)
        out.append(f'<line class="ref {cls}" x1="{X:.1f}" y1="{f.t}" x2="{X:.1f}" y2="{f.h - f.b}"/>'
                   f'<text class="refl {cls}" x="{X + 3:.1f}" y="{f.t + 22}">{escape(label)}</text>')
    for s in series:
        pts = [p for p in s.get("points") or [] if f.x0 <= p[0] <= f.x1]
        if not pts:
            continue
        d = " ".join(f"{'M' if i == 0 else 'L'}{f.x(x):.1f},{f.y(f.clamp_y(y)):.1f}" for i, (x, y) in enumerate(pts))
        out.append(f'<path class="ln {s.get("cls", "s1")}" d="{d}"><title>{escape(s.get("name", ""))}</title></path>')
    if legend and series:
        lx = f.l + 6
        for s in series:
            out.append(f'<rect class="key {s.get("cls", "s1")}" x="{lx}" y="{f.t - 12}" width="12" height="3"/>'
                       f'<text class="legend" x="{lx + 16}" y="{f.t - 8}">{escape(s.get("name", ""))}</text>')
            lx += 30 + 9 * len(s.get("name", ""))
    out.append("</svg>")
    return "".join(out)


def scatter(groups: List[dict], *, width=820, height=300, x_label="", y_label="", hlines=(), vlines=(),
            lines=(), x_range=None, y_range=None, aria="scatter") -> str:
    """groups: [{name, cls, points:[(x, y, label)]}]; lines: [((x0,y0),(x1,y1),label,cls)]."""
    xs = [p[0] for g in groups for p in g["points"]]
    ys = [p[1] for g in groups for p in g["points"]]
    if x_range is None:
        x_range = _range(xs + [v for v, *_ in vlines] + [0])
    if y_range is None:
        y_range = _range(ys + [v for v, *_ in hlines] + [0])
    f = Frame(width, height, x_range, y_range)
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(aria)}">']
    out += axes(f, x_label, y_label)
    for (a, b), (c, d), label, cls in lines:
        out.append(f'<line class="ref {cls}" x1="{f.x(a):.1f}" y1="{f.y(f.clamp_y(b)):.1f}" '
                   f'x2="{f.x(c):.1f}" y2="{f.y(f.clamp_y(d)):.1f}"/>'
                   f'<text class="refl {cls}" x="{f.x(c) - 4:.1f}" y="{f.y(f.clamp_y(d)) + 12:.1f}" '
                   f'text-anchor="end">{escape(label)}</text>')
    for v, label, cls in hlines:
        Y = f.y(v)
        out.append(f'<line class="ref {cls}" x1="{f.l}" y1="{Y:.1f}" x2="{f.w - f.r}" y2="{Y:.1f}"/>'
                   f'<text class="refl {cls}" x="{f.w - f.r - 3}" y="{Y - 3:.1f}" text-anchor="end">{escape(label)}</text>')
    for v, label, cls in vlines:
        X = f.x(v)
        out.append(f'<line class="ref {cls}" x1="{X:.1f}" y1="{f.t}" x2="{X:.1f}" y2="{f.h - f.b}"/>'
                   f'<text class="refl {cls}" x="{X + 3:.1f}" y="{f.t + 26}">{escape(label)}</text>')
    lx = f.l + 6
    for g in groups:
        for x, y, label in g["points"]:
            out.append(f'<circle class="dot {g["cls"]}" cx="{f.x(x):.1f}" cy="{f.y(f.clamp_y(y)):.1f}" r="4">'
                       f'<title>{escape(str(label))}: {x:.2f} s, {y:.3f}°</title></circle>')
        out.append(f'<circle class="dot {g["cls"]}" cx="{lx + 4}" cy="{f.t + 8}" r="4"/>'
                   f'<text class="legend" x="{lx + 12}" y="{f.t + 12}">{escape(g["name"])}</text>')
        lx += 26 + 7 * len(g["name"])
    out.append("</svg>")
    return "".join(out)


def phase_lane(segments: List[list], lanes: Sequence[Tuple[str, str]], node_of, *, calls=(), width=820,
               marks=(), now_x: Optional[float] = None) -> str:
    """Rows = nodes (N0..N7), x = s since motion start; segments [phase, t0, t1]; calls drawn as ticks."""
    row_h = 17
    top = 6
    call_row = 22 if calls else 0
    height = top + row_h * len(lanes) + call_row + 30
    xs = [a for _, a, _ in segments] + [b for _, _, b in segments]
    if now_x is not None:
        xs.append(now_x)
    x0, x1 = (min(xs), max(xs)) if xs else (0.0, 1.0)
    f = Frame(width, height, (x0, x1), (0, 1), pad=(118, 12, top, 30))
    out = [f'<svg class="chart lane" viewBox="0 0 {width} {height}" role="img" aria-label="節點／階段時間軸">']
    row_of = {key: i for i, (key, _) in enumerate(lanes)}
    for i, (key, label) in enumerate(lanes):
        y = top + i * row_h
        out.append(f'<rect class="lanebg{" alt" if i % 2 else ""}" x="{f.l}" y="{y}" width="{width - f.l - f.r}" '
                   f'height="{row_h}"/><text class="lanel" x="{f.l - 6}" y="{y + 12}" text-anchor="end">'
                   f'{escape(key)} {escape(label)}</text>')
    for v in nice_ticks(x0, x1, 10):
        X = f.x(v)
        yb = top + row_h * len(lanes) + call_row
        out.append(f'<line class="grid" x1="{X:.1f}" y1="{top}" x2="{X:.1f}" y2="{yb}"/>'
                   f'<text class="tick" x="{X:.1f}" y="{yb + 12}" text-anchor="middle">{_fmt(v)}</text>')
    for name, a, b in segments:
        node = node_of(name)
        i = row_of.get(node)
        if i is None:
            continue
        y = top + i * row_h + 2
        w = max(f.x(b) - f.x(a), 1.5)
        out.append(f'<rect class="seg n{i}" x="{f.x(a):.1f}" y="{y}" width="{w:.1f}" height="{row_h - 4}" rx="2">'
                   f'<title>{escape(name)} {a:.2f}–{b:.2f} s</title></rect>')
    if calls:
        y = top + row_h * len(lanes) + 4
        out.append(f'<text class="lanel" x="{f.l - 6}" y="{y + 11}" text-anchor="end">呼叫</text>')
        for c in calls:
            if c.get("t0") is None:
                continue
            X = f.x(c["t0"])
            cls = "agent" if c.get("layer") == "L2" else ("rec" if c.get("layer") == "L1" else "skill")
            out.append(f'<path class="cm {cls}" d="M{X:.1f},{y + 14} l-4,-9 h8 z"><title>{c["n"]:02d} '
                       f'{escape(c["name"])} → {escape(str(c.get("termination")))} ({escape(c.get("source", ""))})'
                       f'</title></path>')
    for v, label, cls in marks:
        if v is None:
            continue
        X = f.x(v)
        out.append(f'<line class="ref {cls}" x1="{X:.1f}" y1="{top}" x2="{X:.1f}" y2="{top + row_h * len(lanes) + call_row}"/>'
                   f'<text class="refl {cls}" x="{X + 3:.1f}" y="{top + 10}">{escape(label)}</text>')
    if now_x is not None:
        X = f.x(now_x)
        out.append(f'<line class="ref now" x1="{X:.1f}" y1="{top}" x2="{X:.1f}" y2="{top + row_h * len(lanes)}"/>')
    out.append(f'<text class="axl" x="{(f.l + width) / 2:.0f}" y="{height - 4}" text-anchor="middle">'
               f'自動作開始起的模擬時間 (s)</text></svg>')
    return "".join(out)


def sparkline(points: List[Tuple[float, float]], width=260, height=46) -> str:
    if len(points) < 2:
        return ""
    f = Frame(width, height, _range([p[0] for p in points], pad=0), _range([p[1] for p in points]), pad=(2, 2, 2, 2))
    d = " ".join(f"{'M' if i == 0 else 'L'}{f.x(x):.1f},{f.y(y):.1f}" for i, (x, y) in enumerate(points))
    return f'<svg class="spark" viewBox="0 0 {width} {height}"><path class="ln s1" d="{d}"/></svg>'
