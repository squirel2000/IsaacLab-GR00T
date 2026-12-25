"""Fit the GF220 gel to marker pictures of the real finger: python -m hdmi_env.tools.fit_gel <folder> [--out result.json]

The folder holds presses.csv with one line per press:
    name,shape,radius_mm,force_n,u_mm,v_mm,file,rest
shape = ball or flat; force_n = force gauge; u, v = place of the press from the cable edge and the left gel edge; file = straightened 300 x 200
picture (png) or a .npy with the dot movement in px (10 x 7 x 2); rest = picture without contact, taken just before (not needed for .npy).
Good data: ball and flat, 3 or more forces each, one press near each corner, and one press with a known side force.

--demo makes such a folder with the simulated finger and a gel that differs from config/gf220.yaml, to try the tool without a robot.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from hdmi_env.sensors.gel import Gel
from hdmi_env.sensors.gel_fit import Press, fit, gap
from hdmi_env.sensors.gf220 import Gf220

DEMO_GEL = (0.17, 0.48, 2.6)  # shear modulus, Poisson's ratio, thickness
DEMO = [(s, r, f, u, v, 0.08 * f * np.cos(a), 0.08 * f * np.sin(a)) for a, (s, r, f, u, v) in enumerate(
    [("ball", 6.0, f, 14.9, 9.9) for f in (4.0, 8.0, 12.0)] + [("flat", 7.5, f, 14.9, 9.9) for f in (5.0, 10.0, 15.0)]
    + [("ball", 6.0, 8.0, u, v) for u, v in ((9.0, 6.5), (20.5, 13.0))])]


def demo(folder: Path):
    """Pictures of a gel that the fit does not know, each with a side force of 8 % that is not written down."""
    s = Gf220(seed=3)
    s.gel = Gel(s.size, DEMO_GEL[2], DEMO_GEL[0], DEMO_GEL[1])
    folder.mkdir(parents=True, exist_ok=True)
    save = lambda skin, name: Image.fromarray(s.straight(s.raw(skin)).cpu().numpy()).save(folder / name)
    save(s.press(torch.full(s.gel.shape, torch.inf), 0.0), "rest.png")
    with open(folder / "presses.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow("name shape radius_mm force_n u_mm v_mm file rest".split())
        for i, (shape, radius, force, u, v, su, sv) in enumerate(DEMO):
            p = Press(shape, radius, force, None, None)
            save(s.press(gap(s.gel, p, (u + 0.2, v - 0.3)), force, (su, sv)), f"{i}.png")  # and not exactly where it should be
            w.writerow([f"{shape} {force:.0f} N", shape, radius, force, u, v, f"{i}.png", "rest.png"])


def read(folder: Path, sensor) -> list[Press]:
    out, rest = [], {}
    look = lambda name, last=None: sensor.track(np.asarray(Image.open(folder / name).convert("RGB")), last)
    for r in csv.DictReader(open(folder / "presses.csv")):
        if r["file"].endswith(".npy"):
            shift = np.load(folder / r["file"], allow_pickle=False)
        else:
            if r["rest"] not in rest:
                rest[r["rest"]] = look(r["rest"])
            shift = look(r["file"]) - rest[r["rest"]]
        out.append(Press(r["shape"], float(r["radius_mm"]), float(r["force_n"]), shift, np.array([float(r["u_mm"]), float(r["v_mm"])]), r["name"]))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--demo", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    torch.set_num_threads(1)  # the presses already run side by side
    if a.demo:
        demo(a.folder)
    sensor = Gf220()
    presses = read(a.folder, sensor)
    r = dict(fitted=fit(sensor, presses), presses=[dict(name=q.name, **q.found) for q in presses])
    r["without_side_force"] = fit(sensor, presses, side=False)
    if a.demo:
        r["true"] = dict(zip(("shear_modulus", "poisson", "thickness"), DEMO_GEL))
    text = json.dumps(r, indent=1, ensure_ascii=False)
    print(text)
    if a.out:
        a.out.write_text(text)


if __name__ == "__main__":
    main()
