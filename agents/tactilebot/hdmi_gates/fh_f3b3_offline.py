"""Reproduce the F3b-2 tilt-d0 bind and evaluate L2 on CPU."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

from . import fh_agent_runner
from .fh_agent_bridge import read_json
from .fh_f3b1_dryrun import DRY_RUN_SIM_S, live_episode, run_fixture
from .fh_agent_runner import EpisodeStop, ToolCall
from .fh_l0_sequence import L0Sequence


OUT = Path("var/hdmi_gates/skill/fh_f3b3")
RECOVERY = [
    ToolCall("unload", {}),
    ToolCall("insert", {"pivot": "on"}),
    ToolCall("seat_check", {}),
    ToolCall("unload", {}),
    ToolCall("withdraw", {}),
]


def evaluate(directory, policy, **options):
    directory.mkdir(parents=True, exist_ok=True)
    episode, seated, plant = run_fixture("tilt_bind", policy, directory / "calls.jsonl", **options)
    steps = episode.history
    decisions = [json.loads(line) for line in (directory / "decisions.jsonl").open()] if (
        directory / "decisions.jsonl").exists() else []
    calls = [f"{step.call.name}/{step.report.termination}" for step in steps]
    if episode.termination.startswith("agent_"):
        calls.append(episode.termination)
    first_insert = next(step.report for step in steps if step.call.name == "insert")
    return dict(name=directory.name, outcome=episode.termination, seated=seated, cleared=plant.recovered,
                relief_mm=plant.tilt_relief_mm, pivot_deg=plant.tilt_pivot_deg,
                initial_depth_mm=first_insert.q("depth"), initial_axial_n=first_insert.q("peak_axial"),
                sim_time_s=episode.sim_time_s, calls=calls,
                caps=sum(step.report.termination == "cap" for step in steps),
                decisions=len(decisions), timeouts=sum(row["response_status"] == "agent_timeout" for row in decisions),
                attempt_timeouts=sum(a["timed_out"] for row in decisions for a in row.get("attempts", [])),
                estimated_decisions=sum(row["estimated"] for row in decisions),
                uncached=sum(row["uncached_tokens"] for row in decisions),
                total=sum(row["total_tokens"] for row in decisions))


def reproduced(row):
    return ("descend_entry/r6" in row["calls"] and row["outcome"] in {"timeout_in_hole", "jam_in_hole"}
            and abs(row["initial_depth_mm"] - 7.9) < .02 and abs(row["initial_axial_n"] - 1.43) < .1)


def run_round2_fixture(directory, fixture, policy, **options):
    directory.mkdir(parents=True, exist_ok=True)
    episode, seated, plant = run_fixture(fixture, policy, directory / "calls.jsonl", **options)
    return round2_row(directory, fixture, episode.termination, seated, bool(plant.lateral_released))


def round2_row(directory, fixture, outcome, seated=None, lateral_released=None):
    # This is the bounded tool history, at most MAX_CALLS rows for a live episode.
    with (directory / "calls.jsonl").open() as stream:
        reports = [json.loads(line)["report"] for line in stream]
    calls = [f"{report['name']}/{report['termination']}" for report in reports]
    timeout = next((report["quantities"] for report in reports
                    if report["name"] == "unload" and report["termination"] == "timeout"), {})
    withdrawal = next((i for i, call in enumerate(calls) if call == "withdraw/clear"), len(calls))
    cleared = withdrawal < len(calls)
    axial = timeout.get("residual_axial", {}).get("value")
    lateral = timeout.get("residual_lateral", {}).get("value")
    if seated is None:
        supported = next((r for r in reversed(reports)
                          if r["name"] == "seat_check" and r["termination"] == "supported"), {})
        depth = supported.get("quantities", {}).get("depth", {}).get("value", 0.)
        seated = outcome == "seated" and depth >= 9.14
    if lateral_released is None:
        lateral_released = (fixture == "unload_lateral_hold" and cleared and withdrawal > 0
                            and "unload/timeout" in calls[:withdrawal] and lateral == .37
                            and axial is not None and abs(axial) <= .15)
    after = iter(calls[withdrawal + 1:])
    reattempt = all(call in after for call in ("observe/accepted", "align_above/tared", "descend_entry/r6"))
    if not reattempt:
        after = iter(calls[withdrawal + 1:])
        reattempt = all(call in after for call in (
            "observe/accepted", "align_above/tared", "descend_entry/free_descent"))
    return dict(name=directory.name, fixture=fixture, outcome=outcome, seated=seated,
                withdrawal_clear=cleared, lateral_released=lateral_released,
                reattempt=reattempt, caps=sum(call.endswith("/cap") for call in calls),
                invalid_states=sum(call.endswith("/invalid_state") for call in calls),
                axial=axial, lateral=lateral, calls=calls)


def round2(args, raw):
    source = OUT / "round1/r1/o0_t1.5_d0/agent/calls.jsonl"
    with source.open() as stream:
        recorded = [json.loads(line)["call"] for line in stream]

    def recorded_l0(sequence):
        # The archived L0 insert speed is outside the public parameter range.
        for call in recorded[:5]:
            report = getattr(sequence, call["name"])(**call["arguments"])
        return report.termination + "_in_hole"

    options = dict(max_sim_s=DRY_RUN_SIM_S, stop_on_success=True, recovery_transitions=False)
    if args.resume:
        legacy_lateral = round2_row(raw / "legacy_lateral", "unload_lateral_hold", "completed")
        legacy_tilt = round2_row(raw / "legacy_tilt", "tilt_bind", "completed")
    else:
        with patch.object(L0Sequence, "_run", recorded_l0):
            saved = iter(recorded[5:])
            legacy_lateral = run_round2_fixture(raw / "legacy_lateral", "unload_lateral_hold",
                                               lambda _: next(saved, None), on_escalate=lambda _: None,
                                               prepare=lambda _, observation, __: observation, **options)
        tilt = iter([ToolCall("unload", {}), ToolCall("withdraw", {}),
                     ToolCall("observe", {}), ToolCall("align_above", {}), ToolCall("descend_entry", {})])
        legacy_tilt = run_round2_fixture(raw / "legacy_tilt", "tilt_bind", lambda _: next(tilt, None),
                                        on_escalate=lambda _: None, **options)
    reproduced_both = (
        legacy_lateral["calls"] == [
            "observe/accepted", "observe/accepted", "align_above/tared", "descend_entry/r6",
            "insert/timeout", "unload/unloaded", "insert/floor_evidence", "seat_check/supported",
            "unload/timeout", "unload/invalid_state", "withdraw/invalid_state",
        ]
        and abs(legacy_lateral["axial"] - .05) < 1e-4
        and abs(legacy_lateral["lateral"] - .37) < 1e-4
        and legacy_tilt["calls"][-4:] == [
            "withdraw/clear", "observe/invalid_state", "align_above/invalid_state",
            "descend_entry/invalid_state",
        ]
    )
    agents = []
    if reproduced_both and not args.scripted_only:
        for fixture, count in (("unload_lateral_hold", 3), ("tilt_bind", 2)):
            for number in range(1, count + 1):
                directory = raw / f"{fixture}_{number}"
                if args.resume and (directory / "DONE").is_file():
                    done = read_json(directory / "DONE")
                    row = round2_row(directory, fixture, done["termination"])
                else:
                    with live_episode(directory, "escalate") as (bridge, state):
                        def policy(history):
                            if bridge.index >= 20:
                                raise EpisodeStop("run_decision_limit")
                            return bridge(history)

                        row = run_round2_fixture(directory, fixture, policy, bind_clock=bridge.bind_clock,
                                                 **bridge.episode_options())
                        state["termination"] = row["outcome"]
                    done = read_json(directory / "DONE")
                row.update(decisions=done["decisions"], uncached=done["uncached_tokens"],
                           total=done["total_tokens"], reset_at=done.get("reset_at"))
                agents.append(row)
                print(json.dumps(row), flush=True)
    clears = sum(row["withdrawal_clear"] for row in agents if row["fixture"] == "unload_lateral_hold")
    tilt_progress = sum(row["reattempt"] or row["seated"] for row in agents if row["fixture"] == "tilt_bind")
    caps = sum(row["caps"] for row in agents)
    invalid = sum(row["invalid_states"] for row in agents)
    passed = reproduced_both and len(agents) == 5 and clears >= 2 and tilt_progress >= 1 and not (caps or invalid)
    lines = [
        "# F3b-3 round-2 rule-4 offline check", "",
        f"**{'PASS' if passed else 'FAIL'}**. Zero-token reproduction {'passed' if reproduced_both else 'failed'}.",
        f"Lateral clear {clears}/3. Tilt re-attempt or seated {tilt_progress}/2. Caps {caps}. Invalid states {invalid}.",
        f"Legacy unload residual axial {legacy_lateral['axial']} N, lateral {legacy_lateral['lateral']} N.",
        "", "| Episode | Outcome | Clear | Lateral released | Re-attempt | Seated | Caps | Invalid states | Decisions |",
        "|---|---|---|---|---|---|---:|---:|---:|",
    ]
    rows = [legacy_lateral, legacy_tilt, *agents]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(key, "—")) for key in (
            "name", "outcome", "withdrawal_clear", "lateral_released", "reattempt", "seated",
            "caps", "invalid_states", "decisions")) + " |")
    lines += [""] + [f"- {row['name']} — " + " → ".join(row["calls"]) for row in rows]
    lines += [f"- {row['name']} usage reset at {row['reset_at']}."
              for row in agents if row["outcome"] == "agent_unavailable"]
    (args.out / "offline_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (raw / "results.json").write_text(json.dumps(dict(passed=passed, reproduced=reproduced_both, rows=rows),
                                                indent=2) + "\n", encoding="utf-8")
    return 0 if passed or (args.scripted_only and reproduced_both) else 1


ROUND3_CASES = {"lateral": "o2_d0_t0", "tension": "o0_t1.5_d0"}


def round3_fixture(case):
    from test_vision_entry_skill import Fixture

    class Plant(Fixture):
        def __init__(self):
            super().__init__(self.wrench)
            self.tip[2] = 6.
            self.strokes = 0
            self.pull_origin = None
            self.pull_released = False

        def set_phase(self, phase):
            if phase == "insert" and getattr(self, "phase", None) != phase:
                self.strokes += 1
            if phase == "withdraw" and self.pull_origin is None:
                self.pull_origin = self.tip[2]
            super().set_phase(phase)

        def wrench(self, tip):
            z = tip[2]
            if self.phase == "vertical_entry":
                return np.array([0., 0., .22 if -.12 < z < .20 else 0.])
            if self.phase not in {"insert", "unload", "withdraw", "ease_down", "withdraw_hold"}:
                return np.zeros(3)
            if case == "tension":
                return np.array([0., 0., -.2 if self.strokes >= 2 else .05])
            if self.phase == "insert":
                return np.array([0., 0., max(0., (-z - 9.22) * 30.)])
            if self.pull_released:
                return np.zeros(3)
            lift = 0. if self.pull_origin is None else max(0., z - self.pull_origin)
            axial = .05 - 30. * lift
            # Report the breakaway sample before dropping the load on the next tick.
            self.pull_released = axial <= -1.8
            return np.array([.3, 0., axial])

        def step(self, delta, turn):
            if case == "tension" and self.phase == "insert" and delta[2] < 0.:
                delta = delta.copy()
                delta[2] = max(delta[2], -(.22 if self.strokes == 1 else .035) * self.dt)
            return super().step(delta, turn)

    return Plant()


def f3c_fixture(case):
    """Synthetic r8e contact with a pivot-driven bind and vision/seat depth offsets."""
    from test_vision_entry_skill import Fixture, ZERO

    class Plant(Fixture):
        def __init__(self):
            super().__init__(self.wrench)
            self.tip[2] = 6.
            self.signed_pivot = 0.
            self.unload_origin = None
            self.unload_axial = 0.
            self.released = False
            self.quiet_pulse = False
            self.last_rows = []

        def set_phase(self, phase):
            if phase == "unload":
                self.unload_origin = -self.tip[2]
                self.unload_axial = self.last_rows[-1][0][2]
            super().set_phase(phase)

        def floor(self):
            if case == "false_floor":
                return (9.0415, 9.3355) if self.released else (9.0088, 9.189)
            return 9.1281, 9.3700

        def wrench(self, tip):
            depth = -tip[2]
            if self.phase == "unload":
                backoff = max(0., self.unload_origin - depth)
                if case == "bind":
                    release_mm = .12 + .4 * min(abs(self.signed_pivot), .5)
                    self.released |= backoff >= release_mm
                    axial = max(0., self.unload_axial - 8. * backoff)
                    lateral = self.bind_lateral() * max(0., 1. - backoff / .15)
                    return np.array([0. if self.released else lateral, 0., axial])
                if case == "false_floor":
                    self.released |= backoff >= .06
                return np.array([0., 0., max(0., self.unload_axial - 30. * backoff)])
            if self.phase != "insert":
                return ZERO
            if case == "bind" and not self.released and depth >= 7.:
                return np.array([self.bind_lateral(), 0., 1.474])
            vision_depth, _ = self.floor()
            # The reported floor is at the end of the preload ramp.
            axial = max(0., 30. * (depth - vision_depth) + 2.482)
            lateral = .10 if axial > 0. else 0.
            if case == "quiet" and depth >= vision_depth - .002 and not self.quiet_pulse:
                self.quiet_pulse = True
                axial = np.sqrt(2.66**2 - lateral**2)
            return np.array([lateral, 0., axial])

        def bind_lateral(self):
            pivot = abs(self.signed_pivot)
            # Precursor, steep rise, then sustained load during the timeout.
            return float(np.interp(pivot, [0., .03, .08, .105, .135, .20],
                                   [.08, .12, 1.08, 4.1, 4.1, 2.65]))

        def step(self, delta, turn):
            if self.phase == "insert":
                self.signed_pivot += turn[0]
            rows, flag = super().step(delta, turn)
            binding = case == "bind" and not self.released and self.phase == "insert" and -self.tip[2] >= 7.
            moment = np.array([30., 0., 0.]) if binding else ZERO
            self.last_rows = [(force, moment) for force, _ in rows]
            return self.last_rows, flag

    return Plant()


def run_round3_fixture(case, policy, directory, *, bridge=None):
    from test_vision_entry_skill import observation

    plant = round3_fixture(case)
    directory.mkdir(parents=True, exist_ok=True)
    options = dict(max_sim_s=DRY_RUN_SIM_S, stop_on_success=True)
    if bridge is not None:
        bridge.bind_clock(plant.sim_time)
        options.update(bridge.episode_options())
    return fh_agent_runner.run_episode(
        plant, lambda *_: observation(x=float(plant.tip[0]), height=float(plant.tip[2])),
        policy, directory / "calls.jsonl", prepare=lambda _, sample, __: sample, **options)


def round3(args, raw):
    spec = spec_from_file_location("hdmi_gates._round2_vprims",
                                   args.out / "backup/hdmi_gates/fh_vprims.py")
    legacy = module_from_spec(spec)
    sys.modules[spec.name] = legacy
    spec.loader.exec_module(legacy)
    legacy.VisionPrimitives.decision_state = fh_agent_runner.VisionPrimitives.decision_state
    archives = {}
    replay = {}
    for case, condition in ROUND3_CASES.items():
        source = OUT / "round2/full" / condition / "agent/calls.jsonl"
        with source.open() as stream:
            archives[case] = [json.loads(line) for line in stream]
        recorded = archives[case]
        calls = [ToolCall(**row["call"]) for row in recorded]
        expected = [row["report"]["termination"] for row in recorded]
        with patch.object(fh_agent_runner, "VisionPrimitives", legacy.VisionPrimitives):
            episode = run_round3_fixture(case, calls, raw / f"legacy_{case}")
        actual = [step.report.termination for step in episode.history]
        failure = next((step.report for step in episode.history
                        if step.call.name == "unload" and step.report.termination in {"timeout", "tension"}), None)
        residual = None if failure is None else failure.q("residual_lateral")
        replay[case] = dict(expected=expected, actual=actual, residual_lateral=residual,
                            matched=(expected == actual and (case != "lateral" or abs((residual or 0.) - .3) < 1e-6)))
        print(json.dumps({case: replay[case]}), flush=True)

    reproduced = all(row["matched"] for row in replay.values())
    live = []
    if reproduced and not args.scripted_only:
        for case in ROUND3_CASES:
            prefix_end = 7 if case == "lateral" else 8
            for number in range(1, 3):
                name = f"{case}_{number}"
                directory = raw / name
                prefix = iter(ToolCall(**row["call"]) for row in archives[case][1:prefix_end])
                with live_episode(directory, "full") as (bridge, state):
                    def policy(history):
                        call = next(prefix, None)
                        if call is not None:
                            return call
                        if bridge.decisions >= 15:
                            raise EpisodeStop("run_decision_limit")
                        return bridge(history)

                    episode = run_round3_fixture(case, policy, directory, bridge=bridge)
                    state["termination"] = episode.termination
                calls = [f"{step.call.name}/{step.report.termination}" for step in episode.history]
                ordered_clear = "unload/unloaded" in calls and "withdraw/clear" in calls[
                    calls.index("unload/unloaded") + 1:]
                done = read_json(directory / "DONE")
                passed = (ordered_clear if case == "lateral" else
                          ("seat_check/supported" in calls or episode.termination in {"agent_stop", "agent_loop"})
                          and episode.termination not in {"agent_token_limit", "agent_total_token_limit"}
                          and done["decisions"] <= 15)
                live.append(dict(name=name, calls=calls, requests=bridge.index,
                                 caps=sum(call.endswith("/cap") for call in calls),
                                 passed=passed, **done))
                print(json.dumps(live[-1]), flush=True)

    caps = sum(row["caps"] for row in live)
    passed = reproduced and len(live) == 4 and all(row["passed"] for row in live) and caps == 0
    lines = ["# F3b-3 round-3 Rule-4 CPU check", "",
             f"**{'PASS' if passed else 'FAIL'}**. Round-2 exact replay {'matched' if reproduced else 'mismatched'}. "
             f"Replay used 0 tokens. Live episodes completed {len(live)}/4, caps {caps}.", ""]
    for case, row in replay.items():
        lines.append(f"- {case} replay matched {row['matched']}, residual lateral {row['residual_lateral']} N. "
                     + " → ".join(row["actual"]))
        if not row["matched"]:
            lines.append("- Expected " + " → ".join(row["expected"]))
    lines.extend(["", "| Episode | Outcome | Decisions | Caps | Uncached / total tokens | Gate |",
                  "|---|---|---:|---:|---:|---|"])
    for row in live:
        lines.append(f"| {row['name']} | {row['termination']} | {row['decisions']} | {row['caps']} | "
                     f"{row['uncached_tokens']:,} / {row['total_tokens']:,} | {row['passed']} |")
    lines += [""] + [f"- {row['name']} — " + " → ".join(row["calls"]) for row in live]
    (args.out / "offline_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (raw / "results.json").write_text(json.dumps(dict(passed=passed, replay=replay, live=live),
                                                indent=2) + "\n", encoding="utf-8")
    return 0 if passed or (args.scripted_only and reproduced) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--scripted-only", action="store_true")
    rounds = parser.add_mutually_exclusive_group()
    rounds.add_argument("--round2", action="store_true")
    rounds.add_argument("--round3", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Read completed round-2 episodes and run remaining ones")
    args = parser.parse_args()
    if args.resume and not args.round2:
        parser.error("--resume requires --round2")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    raw = args.out / "offline"
    if not args.resume:
        raw.mkdir(parents=True, exist_ok=False)
    if args.round2:
        return round2(args, raw)
    if args.round3:
        return round3(args, raw)
    options = dict(max_sim_s=DRY_RUN_SIM_S, stop_on_success=True)
    l0 = evaluate(raw / "l0", [], on_escalate=lambda reason: (_ for _ in ()).throw(EpisodeStop(reason)), **options)
    recovery_calls = iter(RECOVERY)
    recovery = evaluate(raw / "scripted", lambda _: next(recovery_calls, None),
                        on_escalate=lambda _: None, **options)
    print(json.dumps(l0), flush=True)
    print(json.dumps(recovery), flush=True)
    if not reproduced(l0) or not (recovery["seated"] and recovery["cleared"]):
        raise SystemExit("Scripted prechecks failed")
    if args.scripted_only:
        return
    agents = []
    for number in range(1, 4):
        directory = raw / f"escalate_{number}"
        with live_episode(directory, "escalate") as (bridge, state):
            def policy(history):
                if bridge.index >= 20:
                    raise EpisodeStop("run_decision_limit")
                return bridge(history)

            row = evaluate(directory, policy, bind_clock=bridge.bind_clock, **bridge.episode_options())
            state["termination"] = row["outcome"]
            assert bridge.index == row["decisions"]
        assert read_json(directory / "DONE")["total_tokens"] == row["total"]
        agents.append(row)
        print(json.dumps(row), flush=True)

    rows = [l0, *agents, recovery]
    clears = sum(row["seated"] and row["cleared"] for row in agents)
    totals = {key: sum(row[key] for row in rows) for key in (
        "caps", "decisions", "timeouts", "attempt_timeouts", "uncached", "total", "estimated_decisions")}
    assert totals["decisions"] <= 60
    passed = reproduced(l0) and totals["caps"] == 0 and clears >= 1
    lines = [
        "# F3b-3 rule-4 offline check", "",
        f"**{'PASS' if passed else 'FAIL'}** · L0 reproduction {'yes' if reproduced(l0) else 'no'} · "
        f"{totals['caps']} caps · {clears}/3 real L2 episodes cleared and seated/withdrew.", "",
        f"L0 entered via R6 and ended `{l0['outcome']}` at −{l0['initial_depth_mm']:.2f} mm "
        f"with {l0['initial_axial_n']:.2f} N peak axial. The fixture seat is about −9.2 mm.",
        "Unload releases axial preload through a ≤0.5 mm backoff. The fixture requires a measured "
        "0.1–1 mm backoff and a realized ≥0.05° pivot on reinsertion. The public unload provides "
        "the small retreat. A pivot request alone cannot release the bind.", "",
        "| Episode | Outcome | Caps | Decision/attempt timeouts | Decisions | Uncached / total tokens |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(f"| {row['name']} | {row['outcome']} | {row['caps']} | "
                     f"{row['timeouts']}/{row['attempt_timeouts']} | {row['decisions']} | "
                     f"{row['uncached']:,} / {row['total']:,} |")
    lines += ["", f"Real L2 used gpt-6.2-sol with a 20-decision limit per episode. "
              f"Total {totals['decisions']}/60 decisions, {totals['uncached']:,} uncached / "
              f"{totals['total']:,} total tokens, {totals['estimated_decisions']} decisions with estimated usage.", ""]
    lines += [f"- {row['name']} — " + " → ".join(row["calls"]) for row in rows]
    (args.out / "offline_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (raw / "results.json").write_text(json.dumps(dict(passed=passed, rows=rows, totals=totals), indent=2) + "\n")


if __name__ == "__main__":
    sys.exit(main())
