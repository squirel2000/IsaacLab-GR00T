"""Run gate G3 (contact, control modes, force curves, bad starts, interface) and write <part>.json. Exit code 0 only when every check passes.

The parts are independent. All but `record` need no graphics card: run them at the same time with --device cpu.
"""
import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

os.environ.setdefault("NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED", "1")

from isaaclab.app import add_launcher_args  # noqa: E402

from hdmi_env.config.load import load  # noqa: E402
from hdmi_env.control.check import Check  # noqa: E402
from hdmi_env.env.api import GELS, IMAGES, HdmiEnv  # noqa: E402
from hdmi_env.env.cell import CAMERAS, DT, open_cell  # noqa: E402
from hdmi_env.env.starts import STARTS, begin, diagnose  # noqa: E402
from hdmi_env.physics.curve import curve_error, load_curve  # noqa: E402

G0_PEAK = 44.8  # N, 0.5 mm beside the axis with the stiff hand of gate G0
PIPE = Path(__file__).parents[1] / "config/curves/pipe_hdmi.csv"


def runs(names) -> list:
    """[[name, steps], ...]"""
    out = []
    for n in names:
        if out and out[-1][0] == n:
            out[-1][1] += 1
        else:
            out.append([n, 1])
    return out


def episode(env, a, name, **reset) -> dict:
    """One check run; the trace goes to <name>.npz."""
    env.reset(**reset)
    done = Check(env).run()
    t, g = env.hand.trace(), env.grade()
    np.savez_compressed(a.out / f"{name}.npz", **t)
    now, free = t["t"] - t["t"][0], t["depth"] < 5.0
    held = (t["phase"] == "hold") & (np.abs(t["load"][:, 2]) < 0.1)  # resting in the socket
    rms = lambda x: float(np.sqrt((x**2).mean())) if len(x) else None
    miss = t["wrench"][:, :3] - t["wrench_clean"][:, :3]
    return dict(mode=env.mode, **{k: v for k, v in reset.items() if k != "seed"}, **vars(done), grade=g, labels=runs(env.labels()), seconds=float(now[-1]),
                insert_peak=float(t["push"][free].max()), unplug_peak=float(-t["push"].min()), side_force=g["max_side"], tilt=float(t["tilt"].max()),
                error_x=rms(miss[held, 0]), error_z=rms(miss[held, 2]), error_x_moving=rms(miss[~held, 0]), error_z_moving=rms(miss[~held, 2]),
                clean_error=rms((t["wrench_clean"][:, 2] - t["plug_force"][:, 2])[held]))


# ---------------------------------------------------------------- parts
def run_mode(mode):
    def part(a) -> dict:
        """Full insertion and removal with the seen socket 0, 0.5 (and for the compliant modes 2) mm off."""
        with open_cell(a, cameras=False) as cell:
            env, m = HdmiEnv(cell, mode), load("measured")
            rows = [episode(env, a, f"{mode}_{e}", socket_error=(e, 0.0)) for e in ((0.0, 0.5) if mode == "position" else (0.0, 0.5, 2.0))]
        checks = {f"{mode}: goes in and out ({r['socket_error'][0]} mm)": r["result"] == "done" for r in rows[:2]}
        if mode != "position":
            c, near = load("connector"), rows[1]
            set_in, set_out = (c[k] * c["connector_state"] for k in ("insert_peak", "unplug_peak"))
            checks |= {"S1 insertion peak within 10 % of the setting": abs(rows[0]["insert_peak"] / set_in - 1) <= 0.1,
                       "S1 removal peak within 10 % of the setting": abs(rows[0]["unplug_peak"] / set_out - 1) <= 0.1,
                       "S5 graded as inserted and unplugged, not slipped": all(r["grade"]["inserted"] and r["grade"]["unplugged"] and not r["grade"]["slipped"] for r in rows[:2]),
                       "0.5 mm off: at least 10 % below G0 and within 44.1 N": near["grade"]["max_push"] <= min(0.9 * G0_PEAK, 44.1)}
        if mode == "admittance":
            checks |= {"S4 force estimate as good as measured, plug seated": all(r["error_x"] <= m["error_x"][1] and r["error_z"] <= m["error_z"][1] for r in rows[:2]),
                       "estimate without sensor errors agrees with the gel springs within 0.3 N": all(r["clean_error"] <= 0.3 for r in rows[:2])}
        return dict(checks=checks, rows=rows)
    return part


def _starts(cell, names, seeds=(0, 1)) -> list:
    rows = []
    for name in names:
        for seed in seeds:
            seen = []
            for _ in range(2):
                begin(cell, name, np.random.default_rng(seed))
                s = cell.plug_state()
                seen.append(np.r_[s.depth, cell.offset(), s.tilt, s.push, cell.grasp()[:2]])
            rows.append(dict(start=name, seed=seed, found=diagnose(cell), depth=s.depth, lateral=s.lateral, tilt=s.tilt, push=s.push, grasp=cell.grasp()[:2],
                             tip_gap=cell.tip_gap() * 1e3, repeat=float(np.abs(seen[1] - seen[0]).max())))
    return rows


def _start_checks(rows) -> dict:
    return {f"{n}: named correctly from truth": all(r["found"] == n for r in rows if r["start"] == n) for n in dict.fromkeys(r["start"] for r in rows)} | {
        "S2 same seed, same start (0.001 mm, deg, N)": max(r["repeat"] for r in rows) <= 1e-3}


def run_starts(a) -> dict:
    """The normal start and the bad starts that need no special socket."""
    with open_cell(a, cameras=False) as cell:
        rows = _starts(cell, [n for n in STARTS if n != "caught_inside"])
    return dict(checks=_start_checks(rows), rows=rows)


def run_edge(a) -> dict:
    """Socket with a second metal edge: the plug gets caught there; force without depth must not count as seated."""
    with open_cell(a, cameras=False, second_edge=True) as cell:
        rows = _starts(cell, ["caught_inside"])
        env = HdmiEnv(cell, "position")
        state = env.reset(0, "caught_inside")
        depth = env.truth()["depth"]
        goal, peak = env.phase("insert"), 0.0
        while state["wrench"][2] < 27 and state["t"] < 3:  # press straight on with a stiff hand, as a rule that looks only at the force would do
            goal[2] -= 1e-5
            state = env.step(np.r_[goal, 0.0])
            peak = max(peak, state["wrench"][2])
        t = env.truth()
        false_seat = dict(force=peak, depth_before=depth, depth=t["depth"], condition=t["condition"], inserted=env.grade()["inserted"], labels=runs(env.labels()))
        again = episode(HdmiEnv(cell, "admittance"), a, "from_edge", start="caught_inside")
    checks = _start_checks(rows) | {
        "force alone would be fooled: over 25 N at less than 3 mm": peak > 25 and t["depth"] < 3.0,
        "S5 not graded as inserted there": not false_seat["inserted"] and t["condition"] == "caught_inside",
        "labels: bad start is masked, then withdraw, insert, seated, unplug": _story(again["labels"])}
    return dict(checks=checks, rows=rows, false_seat=false_seat, again=again)


def _story(labels) -> bool:
    names, masked = [n for (n, _), _ in labels], [w for (_, w), _ in labels]
    at = [names.index(n) if n in names else -1 for n in ("withdraw", "insert", "seated", "unplug")]
    after = names[at[0]:]
    return masked[0] and not any(masked[max(at[0], 0):]) and min(at) >= 0 and "insert" in after and at[2] < at[3]


def _conventions(cell, env, state) -> dict:
    """What state() promises, against the simulator, while the plug presses on the socket face."""
    real, truth = cell.body_pose(f"{cell.r['side']}_gripper_tcp"), env.truth()
    off = np.linalg.norm(state["tcp"][:3] - real[:3, 3]) * 1e3
    turn = np.degrees((Rotation.from_quat(state["tcp"][3:]).inv() * Rotation.from_matrix(real[:3, :3])).magnitude())
    return {"state: TCP in the world, m, quaternion xyzw (0.1 mm, 0.1 deg)": bool(off < 0.1 and turn < 0.1),
            "state: pressing down reads as force up, + z": bool(state["wrench"][2] > 5 and truth["plug_force"][2] > 5),
            "state: seen socket pose is the mouth, m": bool(np.allclose(state["socket"][:3], cell.mouth())),
            "state holds no simulator truth": set(state) == {"t", "joints", "joints_commanded", "joint_torques", "tcp", "tcp_goal", "opening", "wrench", "socket", "phase"}}


def run_retry(a) -> dict:
    """From the socket face back into the hole: labels and mask along a recovery."""
    with open_cell(a, cameras=False) as cell:
        env = HdmiEnv(cell, "admittance")
        row = episode(env, a, "from_face", start="on_face")
        bad, signs = [], None
        for start in ("tilted_grasp", "upside_down", "finger_on_socket", "grip_slip"):  # with the last one the plug itself is in place
            state = env.reset(0, start)
            signs = _conventions(cell, env, state) if start == "upside_down" else signs
            goal = env.phase("hold")
            for _ in range(5):
                env.step(np.r_[goal, 0.0])
            bad.append(dict(start=start, inserted=env.grade()["inserted"], label=env.labels()[-1]))
    return dict(checks=signs | {"labels: bad start is masked, then withdraw, insert, seated, unplug": _story(row["labels"]),
                        "S5 bad starts are not graded as inserted": not any(b["inserted"] for b in bad),
                        "bad starts stay masked while nothing is corrected": all(b["label"][1] for b in bad[:3])}, rows=[row], bad=bad)


def run_curve(a) -> dict:
    """A measured insertion curve (--curve) or the published one in place of the assumed one: does the arm feel it again?"""
    full = load("connector")["insertion_depth"]
    curve = load_curve(a.curve, full) if a.curve else load_curve(PIPE, full, stretch=True)
    with open_cell(a, cameras=False, connector=curve) as cell:
        q = cell.angles_at(-0.001)
        cell.hold(q)
        seen, n = [], int(0.0085 / 0.005 / DT)
        for i in range(n):
            q = cell.angles_at(-0.001 + 0.0085 * (i + 1) / n, q)
            cell.aim(q)
            cell.step()
            s = cell.plug_state()
            seen.append((s.depth, s.push))
    d, f = np.array(seen).T
    use = (d > 0.1) & (d < full - 0.3) & (np.maximum.accumulate(d) - d < 0.005)
    order = np.argsort(d[use])
    grid = np.arange(0.2, full - 0.3, 0.1)
    felt = np.interp(grid, d[use][order], np.convolve(np.pad(f[use][order], 5, "edge"), np.ones(11) / 11, "valid"))
    error = curve_error(grid, felt, curve, full)
    return dict(checks={"imported curve felt again within 10 % of its peak": error <= 0.10}, error=error, depth=grid.tolist(), force=felt.tolist(), curve=curve)


def run_record(a) -> dict:
    """All sensors during a whole insertion and removal, one set of pictures every 0.04 s of the same moment."""
    pictures, times, cost = {}, [], []
    with open_cell(a) as cell:
        env = HdmiEnv(cell, "admittance")

        def watch(state):
            if len(times) and state["t"] - times[-1] < 0.039:
                return
            start = time.time()
            for name in CAMERAS:
                rgb, depth = cell.image(name)
                pictures.setdefault(name, []).append(rgb)
                pictures.setdefault(f"{name}_depth", []).append(np.where(np.isfinite(depth), depth * 1e3, 0).clip(0, 65535).astype(np.uint16))
            for name, finger in zip(GELS, cell.touch()):
                pictures.setdefault(name, []).append(finger.straight.cpu().numpy())
            times.append(state["t"])
            cost.append(time.time() - start)

        env.reset(a.seed, socket_error=(1.0, 0.5))
        done = Check(env, watch).run()
        t, grade, labels = env.hand.trace(), env.grade(), env.labels()
        shapes = {n: list(env.image(n).shape) for n in IMAGES}
    np.savez_compressed(a.out / "record.npz", times=np.array(times), began=env.began, labels=np.array([n for n, _ in labels]), **t)
    np.savez(a.out / "pictures.npz", **{k: np.array(v) for k, v in pictures.items()})
    alive = {k: bool(np.ptp(np.array(v[::10], np.int32), 0).max() > 0) and len(v) == len(times) for k, v in pictures.items()}
    return dict(checks={"S3 goes in and out with all sensors on": done.result == "done", "S3 every channel has a changing picture at every time": all(alive.values()),
                        "S3 image(name) gives every picture": all(s[:2] in ([480, 640], [300, 200]) for s in shapes.values()),
                        "S3 times 0.04 s apart": float(np.abs(np.diff(times) - 0.04).max()) < 1e-6}, result=vars(done), grade=grade, channels=alive, shapes=shapes,
                pictures=len(times), ms_per_set=float(np.median(cost) * 1e3))


PARTS = {m: run_mode(m) for m in ("position", "admittance", "impedance")} | dict(starts=run_starts, edge=run_edge, retry=run_retry, curve=run_curve, record=run_record)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--part", choices=PARTS, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--curve", type=Path, help="part curve: CSV with depth_mm,in_n,out_n instead of the published curve")
    add_launcher_args(p)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    start = time.time()
    r = PARTS[a.part](a)
    r["wall_seconds"] = time.time() - start
    plain = lambda x: x.item() if isinstance(x, np.generic) else x.tolist()
    (a.out / f"{a.part}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=plain))
    for name, ok in r["checks"].items():
        print("PASS" if ok else "FAIL", name, flush=True)
    return 0 if all(r["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
