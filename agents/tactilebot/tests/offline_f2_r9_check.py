"""CPU-only F-route timing analysis and paired controller plant evaluation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib.util
import json
from multiprocessing import get_context
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np
from scipy.spatial import ConvexHull

from hdmi_gates import fh_f4_readout_replay as f4
from hdmi_gates import vision_entry_skill as baseline
import offline_vision_entry_check as grid
from hdmi_withdraw_plant import LABELS, ROOT, load_trace, profile_from
from offline_f2_r8_check import R8EntryPlant
from test_vision_entry_skill import Fixture


OUT = ROOT / "fh_f2_r9_offline"
SEEDS = [seed for seed in range(240) if seed % 8 < 4]


def progress_ticks(depth, entry):
    best = depth[entry]
    updates = [entry]
    for i in range(entry + 1, len(depth)):
        if depth[i] >= best + .025:
            best = depth[i]
            updates.append(i)
    return np.array(updates)


def selected_json(relative_path, selector):
    return json.loads(subprocess.check_output(["jq", "-c", selector, str(ROOT / relative_path)]))


def recorded_rows(curves=None, guard=None):
    readout = selected_json("fh_f4_readout/results.json", """{
        hole_depth_mm,
        episodes: [.batches.fh_f2_r8e_batch[] | {path, d_hat_mm, seat_check_ticks, t3_first_truth_tick}]
    }""")
    plug = np.asarray(selected_json("s1c_asset_geometry.json", ".HDMI[0].surface_points"))
    hull = plug[ConvexHull(plug).vertices]
    for row in readout["episodes"]:
        attempt = ROOT / row["path"]
        log_path = str(attempt / "run.log")
        lines = subprocess.check_output(
            ["bash", "-c", r"""tr '\r' '\n' < "$1" | grep -a '\[vision_entry\]'""", "bash", log_path],
            text=True, errors="replace",
        )
        event = re.search(r"seat_check seated step=(\d+) (.*)", lines)
        entry = re.search(r"(?:r6|free_descent) entry step=(\d+)", lines)
        assert event and entry, attempt
        with np.load(attempt / "vision_entry_s1/diagnostic.npz") as data:
            ticks = data["tick"]
            dt = float(data["dt_s"])
            phase = data["phase_names"][data["phase"]]
            frame = data["wrench_frame_world_m_R"]
            depth = -1000 * np.einsum("ni,ni->n", data["control_tip_world_m"] - frame[:, :, 0],
                                     frame[:, :, 3])
            truth = f4.point_depths_mm(data, hull).max(axis=1)
            shallow = f4.point_depths_mm(data, data["plug_tip_points_m"]).min(axis=1)
            raw, filt = data["tared_wrench"][:, 2], data["filtered_wrench"][:, 2]
            contact = np.flatnonzero(data["socket_primitive_peak_N"] > 0)[0]
            unload = np.flatnonzero(phase == "fh_unload")[-1]
            seat = np.searchsorted(ticks, int(event[1]))
            start = np.searchsorted(ticks, int(entry[1]))
            t3 = np.flatnonzero(truth >= readout["hole_depth_mm"] - row["d_hat_mm"] - .15)[0]
            updates = start + progress_ticks(depth[start:seat + 1], 0)
            last = updates[-1]
            # A plateau proxy within 0.02 mm of the final deepest contact depth.
            floor = t3 + np.flatnonzero(truth[t3:seat + 1] >= truth[seat] - .02)[0]
            fast_tick = None
            if guard is not None:
                samples = np.arange(start, seat + 1)
                progress = updates[np.searchsorted(updates, samples, side="right") - 1]
                force = data["tared_wrench"][samples, :3]
                eligible = ((depth[samples] >= guard.FAST_SEAT_DEPTH_MM)
                            & (np.minimum(raw[samples], filt[samples]) >= guard.FAST_SEAT_FORCE_N)
                            & (np.linalg.norm(force[:, :2], axis=1) <= .50)
                            & (np.linalg.norm(force, axis=1) < guard.FLOOR_TARGET_MAX_N)
                            & ((ticks[samples] - ticks[progress]) * dt >= guard.FAST_SEAT_STALL_S))
                run = np.convolve(eligible, np.ones(18, dtype=int), mode="valid")
                hits = np.flatnonzero(run == 18)
                if hits.size:
                    fast_tick = start + hits[0] + 17
            assert ticks[t3] == row["t3_first_truth_tick"] and ticks[seat] == row["seat_check_ticks"][0]
            height_log = -float(re.search(r"'height_mm': ([^,]+)", event[2])[1])
            assert abs(depth[seat] - height_log) < .001
            assert np.isclose(filt[seat], float(re.search(r"'axial_n': ([^,]+)", event[2])[1]))
            elapsed = lambda a, b: float((ticks[b] - ticks[a]) * dt)
            if curves is not None:
                x = depth[t3:seat + 1] - depth[t3]
                ids = np.r_[True, np.diff(np.maximum.accumulate(x)) > 0.]
                curves.append((x[ids], filt[t3:seat + 1][ids]))
            yield dict(case=attempt.parent.name, truth_to_seat=elapsed(t3, seat),
                       truth_to_progress=elapsed(t3, last), progress_to_seat=elapsed(last, seat),
                       truth_to_floor_proxy=elapsed(t3, floor),
                       floor_proxy_speed=(float(truth[floor] - truth[t3]) / elapsed(t3, floor)),
                       guard_saved_s=elapsed(fast_tick, seat) if fast_tick is not None else None,
                       guard_depth=float(shallow[fast_tick]) if fast_tick is not None else None,
                       seat_to_unload=elapsed(seat, unload), contact_to_truth=elapsed(contact, t3),
                       contact_s=elapsed(contact, unload), floor_stall="True" in event[2],
                       truth_gain=float(truth[last] - truth[t3]), t3_tip_depth=float(depth[t3]),
                       last_depth=float(depth[last]), seat_depth=float(depth[seat]),
                       contact_preload=float(filt[t3]), last_axial=float(filt[last]),
                       seat_axial=float(filt[seat]), seat_raw_axial=float(raw[seat]),
                       last_truth=float(truth[last]), seat_truth=float(truth[seat]),
                       seat_shallow_truth=float(shallow[seat]))



class TerminalPlant(R8EntryPlant):
    """Quasi-static terminal approach fitted to recorded depth and pad force."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.terminal_start = None

    def tip_est_mm(self):
        tip = super().tip_est_mm()
        if self.terminal_start is not None:
            tip[2] -= self.anchor_depth + self.terminal_start
        return tip

    def _contact(self, points, axis, shoulder=None):
        force, moment, gap, rim = super()._contact(points, axis, shoulder)
        if (self._phase == "insert" and self.terminal_start is None and self._inside
                and -self.physical_min_gap_mm >= 9.261):
            self.terminal_start = self.cmd[2]
        if self.terminal_start is None or self._phase not in ("insert", "unload"):
            return force, moment, gap, rim
        travel = self.terminal_start - self.cmd[2]
        if self._phase == "insert":
            axial = np.interp(travel, self.travel_knots, self.force_knots)
            self.unload_anchor = travel, axial
        else:
            seat_travel, seat_force = self.unload_anchor
            axial = max(0., seat_force + baseline.CI.K_AX_N_PER_MM * (travel - seat_travel))
        truth_depth = 9.261 + min(travel, .168)
        self._physical_z = -truth_depth - points[:, 2].min()
        self.physical_min_gap_mm = -truth_depth
        force = np.r_[force[:2], axial]
        return force, moment, gap, False


def fitted_plant():
    curves = []
    recorded = list(recorded_rows(curves))
    x = [0., .15, .18, .20, .22, .24]
    y = [float(np.median([np.interp(k, u, f) for u, f in curves if u[-1] >= k])) for k in x]
    # Continue the measured terminal rise beyond the sparse first-passage knots.
    # The extension uses the nominal gel stiffness of the stock plant.
    x.append(.27)
    y.append(y[-1] + baseline.CI.K_AX_N_PER_MM * (x[-1] - x[-2]))
    anchor = float(np.median([row["t3_tip_depth"] for row in recorded]))
    return type("FittedTerminalPlant", (TerminalPlant,),
                dict(anchor_depth=anchor, travel_knots=x, force_knots=y))


def patched_skill(filename="r9.patch"):
    with TemporaryDirectory(prefix="r9-skill-") as directory:
        target = Path(directory) / "hdmi_gates/vision_entry_skill.py"
        target.parent.mkdir()
        target.write_bytes(Path(baseline.__file__).read_bytes())
        subprocess.run(["patch", "--batch", "--forward", "-p1", "-i", str(OUT / filename)],
                       cwd=directory, check=True, capture_output=True, text=True)
        spec = importlib.util.spec_from_file_location("hdmi_gates._offline_r9", target)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


def guard_skill(*, permissive=False):
    module = patched_skill("guard_experiment.patch")
    if permissive:
        module.FAST_SEAT_DEPTH_MM, module.FAST_SEAT_FORCE_N, module.FAST_SEAT_STALL_S = 9.15, 1.40, .40
    return module


def fast_feed_skill(module):
    class FastFeed(module.VisionEntrySkill):
        def in_hole_command(self, target, lateral, pivot_travel, *, deep):
            delta, turn = super().in_hole_command(target, lateral, pivot_travel, deep=deep)
            if deep and -self.b.tip_est_mm()[2] >= 8.90:
                delta[2] = max(2. * delta[2], -module.IN_HOLE_SPEED_MM_S * self.b.dt)
            return delta, turn

    return type("FeedCandidate", (), dict(VisionEntrySkill=FastFeed))


def jam_challenges(module):
    cases = [
        ("rim_block", -.02, (0., 0., 2.2), None),
        ("shallow_support", 8.70, (0., 0., 2.2), None),
        ("deep_unsupported", 8.85, (0., 0., .8), None),
        ("near_floor_lateral_release", 9.20, (.8, 0., 2.2), 1.1),
        ("near_floor_axial_release", 9.20, (0., 0., 2.2), 1.1),
    ]
    for name, depth, load, pulse_s in cases:
        class Stall(Fixture):
            hit = None

            def step(self, delta, turn):
                super().step(delta, turn)
                if self.tip[2] > -depth:
                    return [(baseline.ZERO, baseline.ZERO)], None
                self.tip[2] = -depth
                if self.hit is None:
                    self.hit = self.clock
                active = pulse_s is None or (self.clock - self.hit) * self.dt < pulse_s
                force = np.array(load if active else (0., 0., .8))
                return [(force, baseline.ZERO)], None

        result = module.VisionEntrySkill(Stall(), None).descend(0.)
        yield dict(case=name, result=result)

def init_grid():
    cv2.setNumThreads(1)
    frames, geometry, mount = grid.captured_frames()
    clean = grid.fit_frames(frames, geometry, mount, grid.source.SCENARIOS[0], 0)
    extraction = selected_json("fh_f2_r8_offline/results.json", "{passed, parameters}")
    calibration = selected_json("fh_f2_calib/calibration.json", "{gate_pass, coefficients}")
    assert calibration["gate_pass"] and extraction["passed"]
    profiles = [profile_from(load_trace(label)) for label in LABELS]
    return frames, geometry, mount, clean, profiles, extraction["parameters"], np.array(calibration["coefficients"])


def run_seed(seed):
    frames, geometry, mount, clean, profiles, parameters, coefficients = context
    frame = int(np.random.default_rng([1891, seed]).integers(len(frames)))
    group = "clean" if seed < 120 else "stress"
    observed = clean if group == "clean" else grid.fit_frames(
        [frames[frame]] * 3, geometry, mount, grid.source.SCENARIOS[-2], 1000 + seed)

    def observation(attempt, index):
        if group == "clean":
            return clean[frame]
        if attempt and len(observed) == 3:
            observed.extend(grid.fit_frames([frames[frame]] * 6, geometry, mount,
                                            grid.source.SCENARIOS[-2], 1000 + seed)[3:])
        return observed[3 * attempt + index]

    rows = []
    for name, module, plant_base in arms:
        state = {"false_seated": False, "seat_checks": 0}

        class Plant(plant_base):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.first_truth = None
                state["plant"] = self

            def _contact(self, points, axis, shoulder=None):
                result = super()._contact(points, axis, shoulder)
                if (self._phase in ("vertical_entry", "insert") and self.first_truth is None
                        and self._inside and -(self._physical_z + points[:, 2].min()) >= 9.261):
                    self.first_truth = self.steps
                return result

        Plant.profile = profiles[(seed // 2) % len(profiles)]
        Plant.parameters = parameters
        Plant.coefficients = coefficients

        class Skill(module.VisionEntrySkill):
            def report(self, name, outcome, start, **params):
                if name == "seat_check" and outcome == "seated":
                    physically_seated = bool(self.b.seated())
                    state.update(seat_tick=self.b.steps, params=params, truth_tick=self.b.first_truth,
                                 seat_physical=physically_seated)
                    state["false_seated"] |= not physically_seated
                    state["seat_checks"] += 1
                if name == "unload" and outcome == "unloaded":
                    state["unload_tick"] = self.b.steps
                return super().report(name, outcome, start, **params)

        with patch.multiple(grid, EntryPlant=Plant, VisionEntrySkill=Skill):
            row = grid.case(seed, group, observation, random_inhand=bool((seed // 8) % 2))
        plant = state["plant"]
        seat, truth, unload = (state.get(k) for k in ("seat_tick", "truth_tick", "unload_tick"))
        rows.append(dict(arm=name, seed=seed, group=group, outcome=row["outcome"],
                         seated=bool(seat and state["seat_physical"]),
                         false_seated=state["false_seated"], seat_checks=state["seat_checks"],
                         latency_s=(seat - truth) * plant.dt if seat and truth else None,
                         contact_s=(unload - plant.first_contact_tick) * plant.dt if unload else None,
                         rim_n=float(row["peak_rim_n"]), in_hole_n=float(row["peak_in_hole_sensed_n"]),
                         depth_mm=float(row["min_tip_depth_mm"]), seat=state.get("params")))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["audit", "pilot", "calibration", "grid", "strict", "final", "jam"])
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.mode == "audit":
        rows = list(recorded_rows(guard=guard_skill()))
    elif args.mode == "jam":
        strict, permissive = guard_skill(), guard_skill(permissive=True)
        candidates = [("baseline", baseline), ("guarded", permissive), ("combined", fast_feed_skill(permissive)),
                      ("strict", strict), ("strict_feed", fast_feed_skill(strict)), ("r9", patched_skill())]
        rows = [dict(row, arm=name) for name, module in candidates for row in jam_challenges(module)]
    else:
        global context, arms
        context = init_grid()
        arms = [("stock", baseline, R8EntryPlant)]
        if args.mode == "calibration":
            arms = [("calibrated", baseline, fitted_plant())]
        if args.mode in ("grid", "strict", "final"):
            pilot = json.loads((OUT / "calibration.json").read_text())
            latency = np.median([r["latency_s"] for r in pilot if r["latency_s"] is not None])
            observed = np.median(selected_json(
                "fh_f4_readout/results.json", "[.batches.fh_f2_r8e_batch[].seat_check_minus_t3_truth_s]"))
            if not abs(latency - observed) <= 1.:
                raise SystemExit(f"Calibration reproduction gate failed: {latency:.3f} s vs {observed:.3f} s")
            calibrated = fitted_plant()
            if args.mode == "grid":
                guard = guard_skill(permissive=True)
                arms = [("stock", baseline, R8EntryPlant), ("calibrated", baseline, calibrated),
                        ("guarded", guard, calibrated), ("fast_feed", patched_skill(), calibrated),
                        ("combined", fast_feed_skill(guard), calibrated)]
            elif args.mode == "strict":
                guard = guard_skill()
                arms = [("strict", guard, calibrated), ("strict_feed", fast_feed_skill(guard), calibrated)]
            else:
                proposed = patched_skill()
                arms = [("r9", proposed, calibrated), ("r9_stock", proposed, R8EntryPlant)]
        seeds = SEEDS if args.mode in ("grid", "strict", "final") else SEEDS[::6]
        with ProcessPoolExecutor(args.workers, mp_context=get_context("fork")) as pool:
            rows = []
            for i, result in enumerate(pool.map(run_seed, seeds), 1):
                rows.extend(result)
                if i % 10 == 0:
                    print(f"{i}/{len(seeds)} seeds", flush=True)
    (OUT / f"{args.mode}.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    if args.mode == "jam":
        assert all(row["result"] in ("jam", "rim_block") for row in rows if row["arm"] == "r9")
    if args.mode == "final":
        proposed = [row for row in rows if row["arm"] == "r9"]
        assert len(proposed) == len(SEEDS) and all(row["seated"] and not row["false_seated"] for row in proposed)
        assert max(row["rim_n"] for row in proposed) < 3. and max(row["in_hole_n"] for row in proposed) < 5.


if __name__ == "__main__":
    main()
