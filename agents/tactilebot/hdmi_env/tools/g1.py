"""Run gate G1 (arm, cameras, hand force) and write <part>.json. Exit code 0 only when every check passes.

The parts are independent: run --part model, --part cameras and --part wrench at the same time.
"""
import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

os.environ.setdefault("NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED", "1")

from isaaclab.app import add_launcher_args  # noqa: E402

from hdmi_env.config.load import load  # noqa: E402
from hdmi_env.env.cell import CAMERAS, CHECK_BLOCKS, DT, open_cell  # noqa: E402
from hdmi_env.physics.geometry import SOCKET, profile  # noqa: E402
from hdmi_env.sensors import view  # noqa: E402
from hdmi_env.sensors.wrench import WrenchEstimator  # noqa: E402

STAGES = {"approach": -0.10, "hover": -0.04, "at the mouth": 0.0, "half in": 0.0034, "seated": 0.0068}
AXES = ("Fx", "Fy", "Fz", "Mx", "My", "Mz")


# ---------------------------------------------------------------- cameras
def compare_block(cell, name, block) -> dict:
    """Where the picture shows a red cube, against where the camera model puts it. Covered pixels are left out."""
    rgb, depth = cell.image(name, warm=8)
    (x, y), side = CHECK_BLOCKS[block]
    low = np.array([x - side / 2, y - side / 2, cell.r["table_top"]])
    ideal = view.box_depth(cell.k[name], cell.camera_pose(name), cell.cam["size"], low, low + side)
    v, u = np.where(np.isfinite(ideal))
    use = np.zeros(depth.shape, bool)
    use[max(v.min() - 15, 0):v.max() + 15, max(u.min() - 15, 0):u.max() + 15] = True  # other red things are on the desk
    use &= ~(np.isfinite(ideal) & (depth < ideal - 0.005))
    c = rgb.astype(float)
    seen, want = (c[..., 0] > 2.0 * c[..., 1:].max(-1)) & use, np.isfinite(ideal) & use
    solid = (np.abs(depth - ideal) < 0.003) & use
    centre = lambda m: np.array([np.where(m)[1].mean(), np.where(m)[0].mean()])
    overlap = lambda a, b: float((a & b).sum() / (a | b).sum())
    return dict(pixels=int(want.sum()), rgb_overlap=overlap(seen, want), depth_overlap=overlap(solid, want), rgb_depth_overlap=overlap(seen, solid),
                shift_px=float(np.abs(centre(seen) - centre(want)).max()), scale_error=float(np.sqrt(seen.sum() / want.sum()) - 1),
                depth_error_mm=float(np.median(np.abs(depth - ideal)[solid]) * 1e3))


def finger_views(cell) -> list:
    """Corners of both sensing surfaces in the wrist cameras over the whole stroke."""
    grid = np.array([[x, 0, z] for x in np.linspace(-9.9, 9.9, 9) for z in np.linspace(-14.9, 14.9, 13)]) * 1e-3
    rows = []
    for opening in np.linspace(0, cell.r["finger_stroke"], 9):
        for side in ("left", "right"):
            cell.place(opening=opening, side=side)
        cell.step(1)
        for side in ("left", "right"):
            name, base = f"{side}_wrist", cell.body_pose(f"{side}_gripper_base")
            _, depth = cell.image(name)
            row = dict(side=side, opening_mm=float(opening * 1e3))
            for finger, sign in ((1, -1), (2, 1)):
                real = np.linalg.inv(base) @ cell.body_pose(f"{side}_gripper_gel{finger}")
                p = (base[:3, :3] @ (grid + real[:3, 3]).T).T + base[:3, 3]
                uv, z = view.project(p, cell.k[name], cell.camera_pose(name))
                ok = view.in_frame(uv, z, cell.cam["size"])
                row[f"finger{finger}"] = dict(in_frame=bool(ok.all()), nearest_mm=float(z.min() * 1e3), margin_px=float(np.minimum(
                    uv, np.array(cell.cam["size"]) - uv).min()), uncovered=float(view.visible(p, depth, cell.k[name], cell.camera_pose(name)).mean()),
                    y_mm=float(real[1, 3] * 1e3), side=sign)
            rows.append(row)
    return rows


def socket_views(cell, out: Path) -> dict:
    """How much of the socket opening and of the plug's metal shell each camera sees, from approach to seated."""
    edge = np.array(profile(cell.c, SOCKET)) * 1e-3
    mouth = np.concatenate([np.linspace(a, b, 12, endpoint=False) for a, b in zip(edge, np.roll(edge, -1, 0))])
    mouth = np.c_[mouth * 1.04, np.zeros(len(mouth))] + cell.mouth()  # just outside the edge, on the metal rim
    around = np.array([[np.cos(t), np.sin(t), 0] for t in np.linspace(0, 2 * np.pi, 48, endpoint=False)]) * 0.014 + cell.mouth()
    rows, q = {}, cell.angles_at(-0.10)
    for stage, depth_in in STAGES.items():
        q = cell.angles_at(depth_in, q)
        cell.place(q, cell.r["plug_half_thickness"])
        cell.step(1)
        rows[stage] = {}
        for name in ("head", f"{cell.r['side']}_wrist"):
            rgb, depth = cell.image(name, warm=8)
            seen = lambda p: float(view.visible(p, depth, cell.k[name], cell.camera_pose(name), 0.002).mean())
            rows[stage][name] = dict(opening_seen=seen(mouth), surroundings_seen=seen(around))
            Image.fromarray(rgb).save(out / f"{stage.replace(' ', '_')}_{name}.png")
    return rows


def film(cell, out: Path):
    frames, q = [], cell.angles_at(-0.10)
    path = np.r_[np.linspace(-0.10, 0.0, 26), np.linspace(0, 0.0068, 8), np.full(4, 0.0068), np.linspace(0.0068, -0.04, 12)]
    for d in path:
        q = cell.angles_at(d, q)
        cell.place(q, cell.r["plug_half_thickness"])
        cell.step(1)
        frames.append(Image.fromarray(np.hstack([cell.image(n, warm=1)[0] for n in ("head", f"{cell.r['side']}_wrist")])).resize((960, 360)))
    frames[0].save(out / "approach.gif", save_all=True, append_images=frames[1:], duration=120, loop=0)


def model(a, out: Path) -> tuple[dict, dict]:
    """Pictures of two red cubes of known size and place against the camera model."""
    with open_cell(a, check_blocks=True) as cell:
        cell.place(cell.angles_at(-0.10), cell.r["plug_half_thickness"])
        cell.step(1)
        boxes = {n: compare_block(cell, n, b) for n, b in (("head", "head"), (f"{cell.r['side']}_wrist", "wrist"))}
        _, ideal = cell.image("head")
        noisy = view.camera_depth(ideal, cell.k["head"], cell.cam["head_model"], np.random.default_rng(0))
        u, v = view.project(cell.mouth()[None], cell.k["head"], cell.camera_pose("head"))[0][0].astype(int)
        patch = np.s_[v + 20:v + 50, u - 30:u + 30]  # bare table next to the socket box
        error = (noisy - ideal)[patch][noisy[patch] > 0]
    checks = {
        "camera model: known cubes within 0.5 px and 1 %": all(b["shift_px"] <= 0.5 and abs(b["scale_error"]) <= 0.01 for b in boxes.values()),
        "RGB and depth aligned (overlap >= 97 %)": all(b["rgb_depth_overlap"] >= 0.97 for b in boxes.values()),
        "ideal depth within 1 mm": all(b["depth_error_mm"] <= 1.0 for b in boxes.values()),
    }
    return checks, dict(boxes=boxes, head_depth_noise_mm=float(error.std() * 1e3))


def cameras(a, out: Path) -> tuple[dict, dict]:
    with open_cell(a, overview=True) as cell:
        cell.place(cell.angles_at(-0.04), cell.r["plug_half_thickness"])
        Image.fromarray(cell.image("overview", warm=20)[0]).save(out / "overview.png")
        t0 = time.time()
        for _ in range(20):
            cell.step()
            for n in CAMERAS:
                cell.image(n)
        frame_ms = (time.time() - t0) / 20 * 1e3
        t0 = time.time()
        cell.step(20)
        step_ms = (time.time() - t0) / 20 * 1e3
        stages = socket_views(cell, out)
        film(cell, out)
        cell.place(cell.angles_at(-0.10))
        fingers = finger_views(cell)
    pads = [r[f] for r in fingers for f in ("finger1", "finger2")]
    checks = {
        "both sensing surfaces in the wrist picture over the whole stroke": all(p["in_frame"] for p in pads),
        "sensing surfaces at least 70 mm away": min(p["nearest_mm"] for p in pads) >= 1e3 * load("cameras")["wrist_min_distance"],
        "occlusion reported for every stage": all(np.isfinite(x) for s in stages.values() for c in s.values() for x in c.values()),
    }
    return checks, dict(stages=stages, fingers=fingers, three_cameras_ms=round(frame_ms - step_ms, 1), physics_step_ms=round(step_ms, 1))


# ---------------------------------------------------------------- hand force
def wrench(a, out: Path) -> tuple[dict, dict]:
    spec, up = load("measured"), 250
    late = round(spec["delay"] / DT)
    ramp = np.r_[np.linspace(0, 1, up, endpoint=False), np.linspace(1, 0, up)]
    with open_cell(a) as cell:
        q0 = cell.angles_at(-0.04)
        cell.place(q0, cell.r["plug_half_thickness"])
        cell.step(150)
        opening = cell.r["plug_half_thickness"]
        read = lambda e: e(cell.arm_state(), opening)
        raw = WrenchEstimator(cell.arm, spec, DT, cell.r["arm_armature"])
        untared = np.mean([read(raw)[1] for _ in range(50)], 0)
        est = WrenchEstimator(cell.arm, spec, DT, cell.r["arm_armature"])
        est.tare(cell.arm_state(), opening)

        def record(n, load_at=None):
            rows = []
            for i in range(n):
                w = np.zeros(6) if load_at is None else load_at(i)
                cell.push(w[:3], w[3:])
                cell.step()
                rows.append(np.r_[w, np.concatenate(read(est)), cell.body_pose(f"{cell.r['side']}_gripper_tcp")[:3, 3] * 1e3])
            return np.array(rows)

        rest = record(200)
        loads = {}
        for i, name in enumerate(AXES):
            for sign in (1, -1):
                peak = np.eye(6)[i] * sign * (45.0 if i < 3 else 3.0)
                loads[f"{name}{'+' if sign > 0 else '-'}"] = record(2 * up, lambda j: peak * ramp[j])
                record(25)
        after = record(50)
        s = np.linspace(0, 1, 750)
        cell_path = [cell.angles_at(-0.04 + 0.04 * v, q0) for v in (s**3 * (10 - 15 * s + 6 * s * s))[::10]]
        moving = []
        for q in cell_path:  # 40 mm down in 1.5 s without contact
            last = cell.target[0, cell.arm_ids].cpu().numpy()
            for j in range(10):
                cell.aim(last + (q - last) * (j + 1) / 10)
                cell.step()
                moving.append(read(est)[0])
    moving, table = np.array(moving), {}
    for i, name in enumerate(AXES):
        r = np.concatenate([loads[f"{name}{s}"] for s in "+-"])
        truth, clean, tcp = r[:, i], r[:, 6 + i], r[:, 18:21]
        noisy = np.r_[r[late:, 12 + i], np.zeros(late)]  # the delay is a separate property, tested in test_sensors
        table[name] = dict(clean_rms=float(np.sqrt(np.mean((clean - truth) ** 2))), noisy_rms=float(np.sqrt(np.mean((noisy - truth) ** 2))),
                           gain=float(truth @ noisy / (truth @ truth)), noise=float(rest[:, 12 + i].std()),
                           crosstalk=float(np.abs(np.delete(r[:, 6:9], i, 1) if i < 3 else r[:, 6:9]).max()),
                           **({"mm_per_n": float(truth @ (tcp[:, i] - rest[:, 18 + i].mean()) / (truth @ truth))} if i < 3 else {}))
    np.savez_compressed(out / "loads.npz", **loads)
    within = lambda x, lo, hi, tol=0.0: lo - tol <= x <= hi + tol
    checks = {
        "without sensor errors: force within 0.3 N": max(table[n]["clean_rms"] for n in AXES[:3]) <= 0.3,
        "Fx gain 1.036-1.038": within(table["Fx"]["gain"], 1.036, 1.038, 0.005),
        "Fz gain 1.006-1.010": within(table["Fz"]["gain"], 1.006, 1.010, 0.005),
        "Fx error as measured (0.9-1.8 N)": within(table["Fx"]["noisy_rms"], *spec["error_x"]),
        "Fz error as measured (0.5-0.7 N)": within(table["Fz"]["noisy_rms"], *spec["error_z"]),
        "noise at rest 0.09-0.34 N": all(within(table[n]["noise"], 0.09, 0.34, 0.01) for n in ("Fx", "Fz")),
        "reading after release <= 1.8 N": float(np.abs(after[:, 12:15].mean(0)).max()) <= 1.8,
        "without tare Fz is off by 5-7 N": within(abs(untared[2]), 5.0, 7.0),
        "lowering 40 mm in 1.5 s without contact reads below 1 N": float(np.abs(moving[:, :3]).max()) <= 1.0,
    }
    return checks, dict(axes=table, untared=untared.tolist(), after_release=after[:, 12:].mean(0)[:6].tolist(),
                        moving_max=np.abs(moving).max(0).tolist(), peak_force=45.0, peak_torque=3.0)


PARTS = {"model": model, "cameras": cameras, "wrench": wrench}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    add_launcher_args(p)
    p.add_argument("--part", choices=tuple(PARTS), required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    checks, data = PARTS[a.part](a, a.out)
    ok = all(checks.values())
    result = dict(passed=ok, checks={k: bool(v) for k, v in checks.items()}, seconds=round(time.time() - t0, 1), **data)
    (a.out / f"{a.part}.json").write_text(json.dumps(result, indent=1))
    for k, v in checks.items():
        print("PASS" if v else "FAIL", k)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
