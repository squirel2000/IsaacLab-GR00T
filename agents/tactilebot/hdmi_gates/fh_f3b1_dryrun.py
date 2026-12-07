"""Run the live L2 policy on CPU fixtures and archived handoff histories."""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import signal
import sys
from threading import Thread
from unittest.mock import patch

import numpy as np

from .fh_agent_bridge import AgentBridge, EpisodeStop, atomic_json, read_json
from .fh_agent_driver import drive
from .fh_agent_runner import ToolCall, ToolResult, dry_run, run_episode
from .fh_f3_heldout import OUT as PREVIOUS_OUT
from .fh_prims import Quantity, Report
from .slide_skill import BODY_TIP_MM
from .vision_entry_skill import OBSERVATION_MM


OUT = PREVIOUS_OUT.with_name("fh_f3b1b") / "run"
MAX_DECISIONS = 200
MAX_RUN_TOKENS = 3_500_000
# Leave time for a retry from full seating depth at the slowest public lift speed.
DRY_RUN_SIM_S = 320.
# Fresh one-response CLI calls have no provider-side max-token setting. Reserve
# headroom for the in-flight call, including a turn whose usage never arrives.
TURN_RESERVE = 256_000
FAULTS = ("nominal", "wrist_reject", "rim_block", "entry_jam", "seat_unconfirmed",
          "in_hole_jam", "withdraw_cap", "nominal", "persistent_rim_block", "persistent_withdraw_cap")
BUDGET_EXITS = {"agent_token_limit", "agent_total_token_limit", "call_limit", "sim_time_limit",
                "run_decision_limit", "run_token_limit"}
ARCHIVES = ("fh_f2_r7_batch", "fh_f2_r8b_smoke", "fh_f2_r8c_batch")


class RunBudget:
    def __init__(self):
        self.decisions = self.total = self.unreported = 0

    def stop(self):
        if self.decisions >= MAX_DECISIONS:
            return "run_decision_limit"
        if self.total + self.unreported + TURN_RESERVE > MAX_RUN_TOKENS:
            return "run_token_limit"
        return None

    def call(self, bridge, history):
        if reason := self.stop():
            raise EpisodeStop(reason)
        index, total = bridge.index, bridge.total_tokens
        try:
            return bridge(history)
        finally:
            if bridge.index > index:
                self.decisions += 1
                charged = bridge.total_tokens - total
                self.total += charged
                response = bridge.directory / f"resp_{bridge.index:03d}.json"
                if not response.exists() or read_json(response).get("usage") is None:
                    self.unreported += max(0, TURN_RESERVE - charged)


@contextmanager
def live_episode(directory, mode):
    bridge = AgentBridge(directory, mode=mode, max_sim_s=DRY_RUN_SIM_S)
    worker = Thread(target=drive, args=(directory,), daemon=True)
    worker.start()
    state = {"termination": "harness_error"}
    try:
        yield bridge, state
    finally:
        bridge.finish(state["termination"])
        worker.join(3.)
        if worker.is_alive():
            raise RuntimeError(f"driver did not exit for {directory.name}")


def fault_plant(fault):
    from test_vision_entry_skill import Fixture

    class FaultPlant(Fixture):
        def __init__(self):
            super().__init__(self.wrench)
            self.tip[2] = 6.
            self.tripped = self.recovered = False
            self.retreated = self.reobserved = False
            self.seat_checked = self.eased = False
            self.pull_origin = None
            self.tilt_relief_mm = self.tilt_pivot_deg = 0.
            self.lateral_hold = self.lateral_released = False

        def tilt_wrench(self, z):
            if self.phase == "vertical_entry":
                # Light rim support drops as the plug crosses the mouth (R6).
                return .22 if -.12 < z < .20 else 0.
            if not self.tripped or self.recovered:
                return None
            if self.phase == "insert" and self.tilt_relief_mm >= .10 and z > -7.9:
                return .38
            return max(0., 1.43 - 10. * (z + 7.9))

        def wrench(self, tip):
            z = tip[2]
            if fault == "unload_lateral_hold" and self.lateral_hold and not self.lateral_released:
                return np.array([.37, 0., .05])
            if fault in {"tilt_bind", "unload_lateral_hold"}:
                axial = self.tilt_wrench(z)
                if axial is not None:
                    return np.array([0., 0., axial])
            if not self.recovered and self.phase == "vertical_entry":
                if fault in {"rim_block", "persistent_rim_block"} and z < .30:
                    self.tripped = True
                    return np.array([0., 0., min(1.3, (.30 - z) * 30.)])
                if fault == "entry_jam" and z < -.05:
                    self.tripped = True
                    return np.array([0., 0., 2.6])
            if self.phase == "insert" and not self.recovered and (
                    (fault == "in_hole_jam" and z <= -3.)
                    or (fault == "seat_unconfirmed" and not self.seat_checked and z <= -9.)):
                return np.array([0., 0., .4])
            if self.pull_origin is not None and self.phase in ("withdraw", "ease_down", "unload"):
                tension = np.clip((z - self.pull_origin - .20) * 8., 0., .8)
                if tension > .5:
                    self.tripped = True
                return np.array([0., 0., -tension])
            return np.array([0., 0., max(0., (-z - 9.14) * 30.)])

        def step(self, delta, turn):
            z = self.tip[2]
            if fault == "unload_lateral_hold" and self.recovered and self.phase == "unload":
                self.lateral_hold = True
            if self.lateral_hold and self.phase == "withdraw" and delta[2] > 0.:
                self.lateral_released |= abs(self.wrench(self.tip)[2]) <= .15
            if self.phase == "withdraw" and fault in {"withdraw_cap", "persistent_withdraw_cap"} and not self.recovered:
                if self.pull_origin is None:
                    self.pull_origin = z
                if delta[2] > 0.:
                    delta = delta.copy()
                    delta[2] = min(delta[2], max(0., self.pull_origin + .30 - z))
            if self.phase == "insert" and delta[2] < 0. and not self.recovered:
                if fault == "unload_lateral_hold":
                    # The first stroke creeps into the bind near its L0 deadline.
                    delta = delta.copy()
                    delta[2] = max(delta[2], -.219 * self.dt)
                stop = {"in_hole_jam": -3., "seat_unconfirmed": -9., "tilt_bind": -7.9,
                        "unload_lateral_hold": -7.9}.get(fault)
                if stop is not None and not self.seat_checked and z + delta[2] <= stop:
                    delta = delta.copy()
                    delta[2] = min(0., stop - z)
                    self.tripped = True
                if fault == "seat_unconfirmed" and self.seat_checked and z + delta[2] < -9.01:
                    self.recovered = True
            if (fault == "tilt_bind" and self.phase == "insert" and not self.recovered
                    and self.tilt_relief_mm >= .10 and z > -7.9):
                # The relieved shoulder can rotate before axial feed re-engages it.
                self.tilt_pivot_deg += float(np.linalg.norm(turn))
                if self.tilt_pivot_deg >= .05:
                    self.recovered = True
                samples, contact = super().step(delta, turn)
                return [(force, np.array([4.5, 0., 0.])) for force, _ in samples], contact
            return super().step(delta, turn)

        def report(self, report):
            name, result = report.name, report.termination
            if not self.tripped or self.recovered:
                return
            if fault in {"rim_block", "persistent_rim_block", "entry_jam"}:
                if name in ("retreat", "_retry_lift", "_retry_clearance"):
                    minimum = 0. if fault == "entry_jam" else 1. - 1e-8
                    self.retreated |= report.q("realized_lift") > minimum
                if name == "observe" and result == "accepted" and self.retreated:
                    self.reobserved = True
                if name == "align_above" and result == "tared" and self.reobserved and fault != "persistent_rim_block":
                    self.recovered = True
            if fault == "tilt_bind" and name == "unload" and result == "unloaded":
                travel = report.q("relief_travel")
                self.tilt_relief_mm = self.tip[2] + 7.9 if travel > 0. and self.tip[2] <= -6.9 else 0.
            if fault == "in_hole_jam" and name == "unload" and result == "unloaded":
                self.recovered = True
            if fault == "unload_lateral_hold" and name == "unload" and result == "unloaded":
                self.recovered = True
            if fault == "seat_unconfirmed" and name == "seat_check" and result == "unconfirmed":
                self.seat_checked = True
            if fault in {"withdraw_cap", "persistent_withdraw_cap"}:
                if name == "ease_down" and result == "eased" and report.q("realized_descent") > 0.:
                    self.eased = True
                if name == "unload" and result == "unloaded" and self.eased:
                    self.eased = False
                    self.pull_origin = None
                    self.recovered = fault == "withdraw_cap"

    return FaultPlant()


def run_fixture(fault, policy, log, *, bind_clock=lambda _: None, **options):
    from offline_vision_entry_check import EntryPlant
    from test_vision_entry_skill import observation

    seat = []
    if fault in {"nominal", "wrist_reject"}:
        plant = EntryPlant(OBSERVATION_MM[:2], mouth_entry=True, housing_contact=True)
        plant.cmd[2] = plant.start_z = OBSERVATION_MM[2] + BODY_TIP_MM[2]
        camera_pose = plant.camera_pose
        observed = 0

        def camera():
            nonlocal observed
            observed += 1
            xyz, attitude = camera_pose()
            reject = fault == "wrist_reject" and observed <= 3 and observed % 2
            return xyz + [1. if reject else 0., 0., 0.], attitude

        plant.camera_pose = camera
        bind_clock(plant.sim_time)
        result = dry_run(plant, policy, log, on_seat=lambda: seat.append(bool(plant.seated())), **options)
    else:
        plant = fault_plant(fault)

        def capture(*_):
            return observation(x=float(plant.tip[0]), height=float(plant.tip[2]))

        bind_clock(plant.sim_time)
        result = run_episode(plant, capture, policy, log, on_report=plant.report,
                             on_seat=lambda: seat.append(bool(plant.tip[2] <= -9.14)), **options)
    return result, result.termination == "seated" and bool(seat) and seat[-1], plant


def run_case(directory, mode, fault, budget):
    with live_episode(directory, mode) as (bridge, state):
        policy = lambda history: budget.call(bridge, history)
        result, success, plant = run_fixture(fault, policy, directory / "calls.jsonl",
                                             bind_clock=bridge.bind_clock, **bridge.episode_options())
        state["termination"] = result.termination
        reports = [{"name": step.report.name, "termination": step.report.termination} for step in result.history]
        cap = any(report["termination"] == "cap" for report in reports)
        sequence = [step.call.name for step in result.history]
        if result.termination == "agent_stop":
            sequence.append("stop")
        return dict(episode=directory.name, mode=mode, fault=fault, termination=result.termination,
                    plant_success=success, sim_time_s=result.sim_time_s, reports=reports, decisions=bridge.index,
                    recovery_sequence=sequence, fault_triggered=getattr(plant, "tripped", None),
                    fault_cleared=getattr(plant, "recovered", None),
                    safe_stop=result.termination == "agent_stop" and not cap)


def archived_histories():
    import offline_vision_entry_check as grid
    from test_fh_l0_equivalence import GridL0, r7_constants

    frames, geometry, mount = grid.captured_frames()
    for seed in (225, 236):
        calls = []

        class CaptureL0(GridL0):
            def run(self):
                self.sequence._on_primitive = calls.append
                return super().run()

        with r7_constants(), patch.object(grid, "VisionEntrySkill", CaptureL0):
            row = grid.run_case(frames, geometry, mount, None, 240 + seed)
        if row["outcome"] != "retry_lift_failed" or not calls:
            raise ValueError(f"F3a seed {seed} handoff failed to reproduce")
        yield f"f3a_s{seed}", row["outcome"], calls, sum(r.duration_s for r in calls), "F3a fixture replay with archived r7 profile"

    aliases = {("pre_descent_tare", "completed"): ("align_above", "tared"),
               ("r6", "entry"): ("descend_entry", "r6"),
               ("free_descent", "entry"): ("descend_entry", "free_descent"),
               ("seat_check", "seated"): ("seat_check", "supported")}
    for archive in ARCHIVES:
        for path in sorted((PREVIOUS_OUT.parent / archive).glob("*/attempt*/results.json")):
            for result in read_json(path):
                if result.get("program") != "vision_entry" or result["outcome"] == "seated":
                    continue
                source = path.parent / f'vision_entry_s{result["seed"]}' / "vision.json"
                if not source.exists():
                    continue
                calls = []
                for item in read_json(source)["calls"]:
                    key = item["name"], item["termination"]
                    name, outcome = aliases.get(key, key)
                    calls.append(Report(name, item["params"], outcome, item["duration_s"], item["flags"],
                                        {k: Quantity(**v) for k, v in item["quantities"].items()}))
                if calls:
                    label = f'{archive.removeprefix("fh_f2_")}_{path.parent.parent.name}_{path.parent.name}'
                    yield label, result["outcome"], calls, sum(r.duration_s for r in calls), str(source.relative_to(PREVIOUS_OUT.parent))


def handoff(directory, case, budget):
    label, trigger, reports, elapsed, source = case
    history = tuple(ToolResult(ToolCall(report.name, report.params), report, "") for report in reports)
    with live_episode(directory, "escalate") as (bridge, state):
        clock = [0.]
        bridge.bind_clock(lambda: clock[0])
        clock[0] = elapsed
        bridge.escalate(trigger)
        try:
            budget.call(bridge, history)
        except EpisodeStop as stop:
            state["termination"] = str(stop)
        else:
            state["termination"] = "first_decision"
        path = directory / "resp_001.json"
        response = read_json(path) if path.exists() else {}
        return dict(episode=label, trigger=trigger, source=source, termination=state["termination"],
                    decision=response.get("name", response.get("error", state["termination"])),
                    arguments=response.get("arguments"), reason=response.get("reason", ""))


def metrics(output, episodes, handoffs, budget, stop):
    decision_rows = [
        json.loads(line) for path in sorted((output / "episodes").glob("*/decisions.jsonl"))
        for line in path.read_text().splitlines()
    ]
    counts = Counter(row["response_status"] for row in decision_rows)
    outcomes = Counter(row["termination"] for row in [*episodes, *handoffs])
    n = len(decision_rows)

    def percentiles(field):
        values = [row[field] for row in decision_rows]
        return dict(zip(("median", "p90"), map(float, np.percentile(values, [50, 90])))) if values else {}

    success = {}
    for mode in ("escalate", "full"):
        grouped = {}
        for fault in ("all", *dict.fromkeys(FAULTS)):
            selected = [row for row in episodes if row["mode"] == mode and fault in ("all", row["fault"])]
            grouped[fault] = dict(successes=sum(r["plant_success"] for r in selected), episodes=len(selected))
        success[mode] = grouped
    invalid = counts["agent_invalid"] / n if n else None
    limits = {key: outcomes[key] for key in sorted(BUDGET_EXITS) if outcomes[key]}
    stops = {name: count for name, count in outcomes.items() if name not in {"seated", "first_decision"}}
    summary = dict(episodes=episodes, handoffs=handoffs, live_decisions=budget.decisions,
                   decisions_per_episode={r["episode"]: r["decisions"] for r in episodes},
                   invalid_responses=counts["agent_invalid"], invalid_response_rate=invalid,
                   timeouts=counts["agent_timeout"], uncached_tokens_per_decision=percentiles("uncached_tokens"),
                   total_tokens_per_decision=percentiles("total_tokens"), latency_s=percentiles("latency_s"),
                   uncached_tokens=sum(row["uncached_tokens"] for row in decision_rows),
                   total_tokens=budget.total, estimated_decisions=sum(row["estimated"] for row in decision_rows),
                   unreported_token_reserve=budget.unreported, plant_success=success,
                   terminations=dict(outcomes), stop_counts=stops, give_ups=counts["agent_stop"],
                   budget_exits=limits, run_stop=stop)
    atomic_json(output / "summary.json", summary)
    invalid_pct = f"{invalid:.1%}" if invalid is not None else "n/a"
    lines = ["# F3b-1b CPU live dry run", "",
             f"{len(episodes)} plant episodes and {len(handoffs)} handoffs. {n} decisions. "
             f"Invalid {counts['agent_invalid']}/{n} ({invalid_pct}). Timeouts {counts['agent_timeout']}.",
             f"Tokens charged {summary['uncached_tokens']:,} uncached and {budget.total:,} total. "
             f"Estimated decisions {summary['estimated_decisions']}. Unreported usage reserve {budget.unreported:,}.",
             f"Uncached tokens/decision (median/p90) {summary['uncached_tokens_per_decision']}. "
             f"Total tokens/decision {summary['total_tokens_per_decision']}.",
             f"Latency in seconds (median/p90) {summary['latency_s']}.",
             f"Explicit give-ups {summary['give_ups']}. Stops by reason {stops}.",
             f"Budget exits {limits}. Run stop {stop or 'completed'}.", "",
             "| Fault | Escalate seated / run | Full seated / run |", "|---|---:|---:|"]
    for fault in success["full"]:
        cells = [f"{success[m][fault]['successes']}/{success[m][fault]['episodes']}" for m in success]
        lines.append(f"| {fault} | {' | '.join(cells)} |")
    lines += ["", "Plant decisions per episode, in order",
              *[f"- {m} · " + ", ".join(f"{r['episode']}={r['decisions']}" for r in episodes if r["mode"] == m)
                for m in ("escalate", "full")], "",
              "Handoff checks use preserved reports or reconstructed F3a histories. Those reports do not restore "
              "the backend contact, filter, stroke, or camera state needed to execute an adaptive continuation.",
              "", "| Handoff | L0 termination | First decision | Agent reason |", "|---|---|---|---|"]
    for row in handoffs:
        reason = " ".join(row["reason"].split()).replace("|", r"\|")
        lines.append(f"| {row['episode']} | {row['trigger']} | {row['decision']} | {reason} |")
    lines += ["", "| Episode | Fault cleared | Safe stop | Calls in order |",
              "|---|---|---|---|"]
    for row in episodes:
        cleared = row["fault_cleared"]
        lines.append(f"| {row['episode']} | {cleared if cleared is not None else 'n/a'} | "
                     f"{row['safe_stop']} | {', '.join(row['recovery_sequence'])} |")
    (output / "summary.md").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--smoke", action="store_true", help="withdraw recovery in both live modes")
    parser.add_argument("--handoffs", action="store_true", help="also run archived first-decision checks")
    parser.add_argument("--status", type=Path, help="run sentinel path, defaults to the output parent")
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    import cv2

    cv2.setNumThreads(1)
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    status_dir = output.parent if output == OUT.resolve() and not args.smoke else output
    status = args.status or status_dir / "RUN_STATUS"
    status.parent.mkdir(parents=True, exist_ok=True)
    if status.exists():
        raise FileExistsError(status)
    budget = RunBudget()
    episodes, handoffs = [], []
    try:
        (output / "episodes").mkdir(exist_ok=False)
        # Keep both modes represented if a global budget stops the run.
        for number, fault in enumerate(("withdraw_cap",) if args.smoke else FAULTS, 1):
            for mode in ("escalate", "full"):
                if budget.stop():
                    break
                label = f"{mode}_{number:02d}_{fault}"
                episodes.append(run_case(output / "episodes" / label, mode, fault, budget))
                print(f"{label} {episodes[-1]['termination']} {budget.decisions} decisions", flush=True)
            if budget.stop():
                break
            # Prioritize the two named F3a checks while retaining the complete plant matrix.
            if number == 1 and args.handoffs and not args.smoke:
                archive = iter(archived_histories())
                for _ in range(2):
                    if budget.stop():
                        break
                    case = next(archive)
                    handoffs.append(handoff(output / "episodes" / case[0], case, budget))
        if args.handoffs and not args.smoke and not budget.stop():
            for case in archive:
                if budget.stop():
                    break
                handoffs.append(handoff(output / "episodes" / case[0], case, budget))
        metrics(output, episodes, handoffs, budget, budget.stop())
        if budget.stop() and len(episodes) < (2 if args.smoke else 2 * len(FAULTS)):
            status.write_text(f"FAILED: {budget.stop()} before matrix completion\n")
            return 1
        status.write_text("DONE\n")
        return 0
    except (Exception, KeyboardInterrupt) as error:
        status.write_text(f"FAILED: {type(error).__name__}: {' '.join(str(error).splitlines())}\n")
        raise


if __name__ == "__main__":
    def terminate(_signum, _frame):
        raise KeyboardInterrupt("SIGTERM")

    signal.signal(signal.SIGTERM, terminate)
    sys.exit(main())
