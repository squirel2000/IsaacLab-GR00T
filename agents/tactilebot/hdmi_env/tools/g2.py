"""Run gate G2 (GF220 finger pictures) and write <part>.json. Exit code 0 only when every check passes.

The parts are independent: run shapes, markers, still, real and hold at the same time, then cell alone, because it measures time.
"""
import argparse
import json
import os
import time
from pathlib import Path

import newton
import numpy as np
import torch
import warp as wp
from PIL import Image
from scipy.spatial.transform import Rotation

from hdmi_env.assets.connector import OVERMOLD, housing
from hdmi_env.config.load import load
from hdmi_env.sensors.fingers import OUTWARD, Fingers
from hdmi_env.sensors.gel import CELL
from hdmi_env.sensors.gf220 import Gf220
from hdmi_env.sensors.touch import Body

PX = load("gf220")["straight_scale"]  # mm per pixel of the straightened picture


def mesh(m) -> Body:
    return Body(m.vertices, m.indices, DEVICE)


def shapes() -> dict:
    """Things with a known place, in mm; they lie on the gel with their lowest point at z = 0."""
    lift = lambda m, z: Body(np.asarray(m.vertices) + (0, 0, z), m.indices, DEVICE)
    return {"球 半徑 6 mm": (lift(newton.Mesh.create_sphere(6.0, num_latitudes=128, num_longitudes=128), 6.0), 5.0),
            "球 半徑 10 mm": (lift(newton.Mesh.create_sphere(10.0, num_latitudes=128, num_longitudes=128), 10.0), 10.0),
            "平頭圓柱 直徑 8 mm": (lift(newton.Mesh.create_cylinder(4.0, 5.0, up_axis=newton.Axis.Z, segments=128), 5.0), 10.0),
            "長條 12 × 3 mm 斜放": (lift(newton.Mesh.create_box(6.0, 1.5, 3.0), 3.0), 8.0)}


def lying(u, v, turn=0.0) -> np.ndarray:
    t = np.eye(4)
    t[:3, :3], t[:2, 3] = Rotation.from_euler("z", turn, degrees=True).as_matrix(), (u, v)
    return t


def empty(s: Gf220):
    return s.press(torch.full(s.gel.shape, torch.inf), 0.0)


def save(folder: Path, name: str, picture):
    Image.fromarray(picture.cpu().numpy()).save(folder / f"{name}.png")


# ---------------------------------------------------------------- parts
def run_shapes(a) -> dict:
    """Place and depth of an imprint, read from the picture alone."""
    s, rows = Gf220(DEVICE), []
    rest = s.straight(s.raw(empty(s)))
    save(a.out, "rest_raw", s.raw(empty(s)))
    save(a.out, "rest", rest)
    for i, (name, (body, force)) in enumerate(shapes().items()):
        for u in (8.0, 11.5, 14.9, 18.0, 21.0):  # the bar stays inside the picture
            for v in (6.0, 9.9, 14.0):
                skin = s.press(body.gap(lying(u, v, 30.0 if "斜" in name else 0.0), s), force)
                raw = s.raw(skin)
                picture = s.straight(raw)
                at, depth = s.imprint(s.relief(picture, rest))
                rows.append(dict(shape=name, force=force, u=u, v=v, seen_u=at[0], seen_v=at[1], error_mm=float(np.hypot(*(at - (u, v)))),
                                 depth_seen_mm=depth, depth_true_mm=float(skin.height.max())))
                if (u, v) == (14.9, 9.9):
                    save(a.out, f"shape{i}", picture)
                    save(a.out, f"shape{i}_raw", raw)
    worst = max(r["error_mm"] for r in rows)
    return dict(checks={"imprint within 0.5 mm of the known place": worst <= 0.5}, worst_mm=worst,
                median_mm=float(np.median([r["error_mm"] for r in rows])), rows=rows)


def run_markers(a) -> dict:
    """The dots move the way the body pushes: single finger in 16 directions, then the held plug on both fingers."""
    s, rows = Gf220(DEVICE), []
    body, _ = shapes()["球 半徑 10 mm"]
    track = lambda s, skin: s.track(s.straight(s.raw(skin)))
    gap = body.gap(lying(14.9, 9.9), s)
    still = track(s, s.press(gap, 15.0))
    for deg in np.arange(0, 360, 22.5):
        want, now = np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))]), still
        for force in (1.0, 2.0, 3.0, 4.0, 5.0):  # follow the dots from picture to picture, as at 30 pictures per second
            now = s.track(s.straight(s.raw(s.press(gap, 15.0, force * want))), now)
        moved = np.nanmean(now - still, (0, 1))
        rows.append(dict(direction=float(deg), px=float(np.hypot(*moved)),
                         off_deg=float(np.degrees(np.arccos(np.clip(moved @ want / np.linalg.norm(moved), -1, 1))))))
    f, plug, half, pose, plugs = Fingers(DEVICE), Body(*housing(), DEVICE), OVERMOLD[1] / 2, np.eye(4), []
    pose[2, 3] = load("robot")["plug_z"] * 1e3
    def both(force, twist=0.0):
        push = [np.asarray(force) / 2 + (0, -n * 20.0, 0) for n in OUTWARD]
        return f.read(plug, pose, (-half, half), push, (twist / 2,) * 2)
    old = [q.track(t.straight) for q, t in zip(f.sensors, both((0, 0, 0)))]
    for name, force, twist in (("往指尖", (0, 0, 10), 0), ("往手腕", (0, 0, -10), 0), ("往 +x", (10, 0, 0), 0), ("往 -x", (-10, 0, 0), 0), ("繞 y 正轉", (0, 0, 0), 200.0)):
        for i, (q, t) in enumerate(zip(f.sensors, both(force, twist))):
            d = q.track(t.straight) - old[i]
            axes = f.frames[i][:3, :2]  # u and v of this gel in the gripper frame
            at, move = q.rest_uv @ axes.T, d @ axes.T
            if twist:
                r = at - at[3:].reshape(-1, 3).mean(0)
                good = float(np.nanmean(np.cross(r, move)[3:, :, 1])) > 0
            else:
                good = float(np.nanmean(move, (0, 1)) @ force) / np.linalg.norm(np.nanmean(move, (0, 1))) / 10 > 0.98
            plugs.append(dict(load=name, finger=i + 1, right=bool(good), px=float(np.nanmean(np.linalg.norm(d[3:], axis=-1)))))
    return dict(checks={"dot movement within 5 deg of the push": max(r["off_deg"] for r in rows) <= 5.0,
                        "both fingers move the right way with the plug": all(r["right"] for r in plugs)}, rows=rows, plug=plugs)


def run_still(a) -> dict:
    """Pictures without contact, before and after a contact."""
    s = Gf220(DEVICE)
    frames = torch.stack([s.straight(s.raw(empty(s))) for _ in range(60)])
    body, force = shapes()["球 半徑 6 mm"]
    s.raw(s.press(body.gap(lying(14.9, 9.9), s), force))
    after = s.straight(s.raw(empty(s)))
    jitter = np.stack([s.track(f) - s.track(frames[0]) for f in frames[1:]])
    relief = [float(np.abs(s.relief(f, frames[0])).max()) for f in (*frames[1:20], after)]
    x = frames.float()
    r = dict(grey_noise=float(x.std(0).mean()), mean_change=float((x.mean((1, 2, 3)) - x.mean()).abs().max()), dots_lost=int(np.isnan(jitter).any((0, 3)).sum()),
             dot_jitter_px=float(np.nanstd(jitter)), dot_worst_px=float(np.nanmax(np.abs(jitter))), false_relief_mm=max(relief))
    return dict(checks={"no dot lost and none moves more than 0.2 px": r["dots_lost"] == 0 and r["dot_worst_px"] <= 0.2,
                        "false imprint <= 0.05 mm": r["false_relief_mm"] <= 0.05}, **r)


def run_real(a) -> dict:
    """The numbers of the real finger that the reports give, next to the model. No pass or fail: some were used for fitting."""
    s = Gf220(DEVICE)
    rest = s.track(s.straight(s.raw(empty(s))))
    mean_px = lambda skin: float(np.nanmean(np.linalg.norm(s.track(s.straight(s.raw(skin))) - rest, axis=-1)))
    ball, flat = shapes()["球 半徑 10 mm"][0], Body(*(lambda m: (np.asarray(m.vertices) + (0, 0, 5.0), m.indices))(
        newton.Mesh.create_cylinder(7.5, 5.0, up_axis=newton.Axis.Z, segments=128)), DEVICE)
    press = lambda b, f: s.press(b.gap(lying(14.9, 9.9), s), f)
    forces = [2.5, 5.0, 10.0, 15.0, 20.0]
    slope = {n: float(np.polyfit(forces, [mean_px(press(b, f)) for f in forces], 1)[0]) for n, b in (("ball", ball), ("flat", flat))}
    whole = s.press(torch.zeros(s.gel.shape), 8.7).height
    big = press(ball, 20.1)
    radius = float(np.sqrt((big.pressure > 0).sum().item() * CELL**2 / np.pi))
    return dict(checks={}, px_per_n=slope, px_per_n_real=0.15, px_per_n_spread=0.15,
                sphere_px=mean_px(big), sphere_px_real=3.52, sphere_radius=radius, sphere_radius_real=[3.4, 4.1],
                gel_on_gel=float(whole.max()), gel_on_gel_real=[0.015, 0.017])


def run_hold(a) -> dict:
    """The held plug on two soft gels: pull, wait, release, slip; pictures come from the simulated state."""
    from hdmi_env.physics.gel_grip import GelGrip
    from hdmi_env.tools.report_g2 import film

    c, half = load("connector"), OVERMOLD[1] / 2
    f, plug = Fingers(DEVICE), Body(*housing(), DEVICE)
    s, z0 = f.sensors[0], load("robot")["plug_z"] * 1e3
    middle = f.sensors[0].c["tip_edge"] - s.c["size"][0] / 2
    start = np.eye(4)
    start[2, 3] = z0
    gap = plug.gap(np.linalg.inv(f.frame(0, -half)) @ start, s)
    springs = s.gel.springs(s.gel.touch(gap, 20.0), gap)
    w, t, l = (x / 2e3 for x in OVERMOLD)
    centre = (z0 - 0.3 - OVERMOLD[2] / 2 - middle) * 1e-3
    new = lambda copies=1: GelGrip(f'type="box" size="{w} {t} {l}"', t, springs, at=(0.0, centre), copies=copies, device=DEVICE)
    pull = c["insert_peak"] * c["connector_state"]
    g, frames, log = new(), [], []

    def look(push):
        pose = g.body() @ start
        pose[:3, 3] = g.body()[:3, 3] * 1e3 + (0, 0, middle) + start[:3, 3] - (0, 0, centre * 1e3 + middle)
        fingers = [g.finger(i) for i in range(2)]
        t = f.read(plug, pose, [q["surface"] * 1e3 for q in fingers], [q["force"] for q in fingers], [q["twist"] * 1e3 for q in fingers])
        at = torch.as_tensor(s.rest_uv, dtype=torch.float32, device=DEVICE)
        log.append(dict(t=g.time, push=push, under_dots=float(s._at(t[0].skin.du[None], at)[0][3:].mean()), z=float(g.body()[2, 3] * 1e3), gel=float(fingers[0]["moved"][2] * 1e3), force=[q["force"].tolist() for q in fingers]))
        frames.append([x.straight.cpu().numpy() for x in t] + [t[0].raw.cpu().numpy()])

    g.run(20.0, seconds=0.2)
    look(0.0)
    for part in np.r_[np.arange(1, 13), np.full(4, 12), np.arange(11, -1, -1), np.zeros(3)] / 12:
        g.run(20.0, (0, 0, -part * pull), seconds=0.05)  # the socket pushes the plug back into the hand
        look(part * pull)
    loaded, back = max(x["z"] for x in log) - min(x["z"] for x in log), log[-1]["z"] - log[0]["z"]
    film(frames, log, a.out / "touch.gif")
    for i, k in ((0, "grip"), (14, "pushed")):
        for j, name in enumerate(("finger1", "finger2")):
            Image.fromarray(frames[i][j]).save(a.out / f"{k}_{name}.png")
        Image.fromarray(frames[i][2]).save(a.out / f"{k}_raw.png")
    d = [s.track(torch.as_tensor(frames[i][0])) for i in (0, 14)]
    dots = float(-np.nanmean((d[1] - d[0])[3:, :, 0]) * PX)
    true = log[0]["under_dots"] - log[14]["under_dots"]
    g = new()
    g.run(20.0, (0, 0, -pull), seconds=0.5)
    z = g.body()[2, 3]
    g.run(20.0, (0, 0, -pull), seconds=10.0, ramp=False)
    creep = float((g.body()[2, 3] - z) * 1e3)
    g = new(256)  # a wrong solver step is rare: look for one in 256 copies, 1 s each
    g.run(20.0, (0, 0, -pull), seconds=0.3)
    g.run(20.0, (0, 0, -pull), seconds=0.1, ramp=False)
    before = g.places()
    g.run(20.0, (0, 0, -pull), seconds=1.0, ramp=False)
    jump = float(np.abs(g.places() - before).max() * 1e3)
    limit = {}
    for part in (0.9, 1.1):  # around the friction limit of 2 x 20 N x 1.0
        g = new()
        g.run(20.0, (0, 0, -part * 40.0), seconds=0.5)
        g.run(20.0, (0, 0, -part * 40.0), seconds=0.3, ramp=False)
        limit[part] = bool(abs(g.body()[2, 3] * 1e3 - centre * 1e3) > 2.0)
    return dict(checks={"creep <= 0.05 mm in 10 s": abs(creep) <= 0.05, "none of 256 copies jumps more than 0.01 mm": jump <= 0.01, "slides only above the friction limit": limit == {0.9: False, 1.1: True},
                        "returns after release within 0.05 mm": abs(back) <= 0.05, "dots show the movement of the gel below them within 0.05 mm": abs(dots - true) <= 0.05},
                springs=springs, pull=pull, moved_mm=loaded, left_mm=back, creep_mm_10s=creep, worst_copy_mm=jump, dots_mm=dots, dots_true_mm=true, gel_mm=log[0]["gel"] - log[14]["gel"], log=log)


def run_cell(a) -> dict:
    """Both fingers inside the Isaac Lab work cell: place of the gels, pictures and time."""
    from hdmi_env.env.cell import open_cell

    with open_cell(a) as cell:
        side, half = cell.r["side"], cell.r["plug_half_thickness"]
        cell.place(cell.angles_at(0.0), half)
        cell.step(5)
        base = np.linalg.inv(cell.body_pose(f"{side}_gripper_base"))
        gaps, c = [], cell.fingers.sensors[0].c
        for i, y in enumerate(cell.gels()):
            t = cell.fingers.frame(i, y)
            middle = (t @ np.array([c["size"][0] / 2, c["size"][1] / 2, 0, 1]))[:3]
            real = base @ cell.body_pose(f"{side}_gripper_gel{i + 1}")
            gaps.append(dict(place_mm=float(np.linalg.norm(middle - real[:3, 3] * 1e3)), facing=float(t[:3, 2] @ real[:3, 0])))  # x of the gel body points out of the finger
        open_hand = cell.touch(grip=0.0)
        for i, t in enumerate(cell.touch(load=(0, 0, 20.0))):
            save(a.out, f"cell_finger{i + 1}", t.straight)
            save(a.out, f"cell_finger{i + 1}_raw", t.raw)
        took = []
        for _ in range(30):
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            cell.touch(load=(0, 0, 20.0))
            torch.cuda.synchronize()
            took.append((time.perf_counter() - t0) * 1e3)
        ms = float(np.median(took))
        rgb, _ = cell.image(f"{side}_wrist", warm=8)
        Image.fromarray(rgb).save(a.out / "cell_wrist.png")
    return dict(checks={"gels sit where the robot model has them, within 0.1 mm": max(g["place_mm"] for g in gaps) <= 0.1 and min(g["facing"] for g in gaps) > 0.9999,
                        "no pressure with an open hand": all(float(t.skin.pressure.max()) == 0 for t in open_hand),
                        "both fingers faster than 30 pictures per second": ms <= 33.3}, gels=gaps, both_fingers_ms=ms)


PARTS = dict(shapes=run_shapes, markers=run_markers, still=run_still, real=run_real, hold=run_hold, cell=run_cell)


def main() -> int:
    global DEVICE
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--part", choices=PARTS, required=True)
    p.add_argument("--out", type=Path, required=True)
    part = p.parse_known_args()[0].part
    if part == "cell":
        os.environ.setdefault("NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED", "1")
        from isaaclab.app import add_launcher_args

        add_launcher_args(p)
    a = p.parse_args()
    wp.config.quiet = True
    DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    r = PARTS[part](a)
    r = dict(passed=all(r["checks"].values()), seconds=round(time.time() - t0, 1), **r)
    (a.out / f"{part}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
    for k, ok in r["checks"].items():
        print("PASS" if ok else "FAIL", k, flush=True)
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
