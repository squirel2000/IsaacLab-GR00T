"""Desk, floor, wall and robot column: what the cameras see around the socket. Positions in base coordinates on the floor, m."""
from pathlib import Path

from hdmi_env.assets.draw import Drawing


def room(r: dict, library: Path, path: Path):
    cloth = lambda n: dict(diffuse=library / f"{n}_diff.jpg", rough=library / f"{n}_rough.jpg", normal=library / f"{n}_normal.jpg")
    f = Drawing(path, {"oak": cloth("oak"), "floor": cloth("floor"), "wall": ((0.72, 0.76, 0.76), 0.0, 0.9), "steel": ((0.05, 0.05, 0.055), 0.6, 0.45),
                       "white": ((0.85, 0.85, 0.83), 0.0, 0.5), "column": ((0.16, 0.17, 0.19), 0.3, 0.5)}, 1.0)
    (w, d, t), (x, y), top = r["table_size"], r["table_centre"], r["table_top"]
    f.box("tabletop", "oak", (w, d, t), (x, y, top - t / 2), tile=1.83)
    for i, (sx, sy) in enumerate(((-1, -1), (-1, 1), (1, -1), (1, 1))):
        f.box(f"leg{i}", "steel", (0.05, 0.05, top - t), (x + sx * (w / 2 - 0.06), y + sy * (d / 2 - 0.06), (top - t) / 2))
    f.box("floor", "floor", (8, 8, 0.02), (1, 0, -0.01), tile=1.7)
    f.box("wall", "wall", (0.1, 8, 2.8), (1.75, 0, 1.4))
    f.box("skirting", "white", (0.02, 8, 0.09), (1.69, 0, 0.045))
    f.box("column", "column", (0.16, 0.16, r["base_height"] - 0.1), (-0.02, 0, (r["base_height"] - 0.1) / 2))
    f.box("foot", "column", (0.5, 0.6, 0.04), (-0.1, 0, 0.02))
    f.save()
