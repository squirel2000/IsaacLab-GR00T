"""Command-byte and verdict parity between L0Sequence and the live VisionEntrySkill.

The main tests run with the live module constants (r8e: low-load entry/capture/in-hole feed, unload relief
law, compliant withdrawal with the residual-load clearance hold). A reduced r7 variant patches the r7
constants back in and checks that L0 follows them the same way.
"""

from collections import Counter
import json
from unittest.mock import patch

import cv2
import numpy as np
import pytest

import offline_vision_entry_check as grid
from hdmi_gates.fh_l0_sequence import L0Sequence
from hdmi_gates.fh_tools import call_tool
from hdmi_gates.fh_vprims import VisionPrimitives
from hdmi_gates.vision_entry_skill import VisionEntrySkill
from hdmi_gates import vision_entry_skill as ve
from hdmi_withdraw_plant import AXIAL_STIFFNESS, LABELS, WithdrawReplay, f2_evidence, fit, load_trace
from offline_f2_r8_check import R8EntryPlant
from test_vision_entry_skill import Fixture, observation

R7_PROFILE = dict(COMPLIANT_WITHDRAW=False, FAST_IN_HOLE_SPEED_MM_S=0., LOW_LOAD_ENTRY_SPEED_MM_S=.25,
                  UNLOAD_RELIEF_SPEED_MM_S=.25, UNLOAD_RELIEF_GAIN=2.)
# 20 clean + 20 stress seeds spaced six apart, plus the two archived random-in-hand loaded-retry cases.
ARCHIVED_SEEDS = [*range(0, 120, 6), *range(120, 240, 6), 240 + 225, 240 + 236]
# r7 variant: a clean/stress pair and the two random-in-hand cases that end retry_lift_failed under r7.
R7_ARCHIVED_SEEDS = [0, 126, 240 + 225, 240 + 236]
# Calibrated entry plant with the fitted extraction law (fh_f2_r8_offline): clean, stress and
# random-in-hand seeds over all three extraction profiles (profile = seed % 3).
EXTRACTION_SEEDS = [0, 1, 2, 120, 121, 122, 240 + 3, 240 + 124, 240 + 8]


def r7_constants():
    return patch.multiple(ve, **R7_PROFILE)


def test_equivalence_runs_on_live_r8e_constants():
    # These tests prove parity for the current live controller, not a patched one.
    assert ve.COMPLIANT_WITHDRAW and ve.FAST_IN_HOLE_SPEED_MM_S > 0. and ve.LOW_LOAD_ENTRY_SPEED_MM_S > .25
    assert ve.WITHDRAW_CLEAR_RESIDUAL_N > ve.UNLOAD_AXIAL_N


class GridL0:
    """Adapt the archived scorer's controller instrumentation and post-run release."""

    def __init__(self, *args, **kwargs):
        self.sequence = L0Sequence(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.sequence.controller, name)

    def run(self):
        return self.sequence.run()


class GridPublic(GridL0):
    """Drive the public tools with omitted arguments in r8e order."""

    def __init__(self, *args, **kwargs):
        self.sequence = VisionPrimitives(*args, **kwargs)
        self.terminations = []

    def call(self, name, **arguments):
        report = call_tool(self.sequence, name, arguments)
        self.terminations.append((name, report.termination))
        return report.termination

    def run(self):
        for attempt in range(2):
            if self.call("observe") != "accepted":
                return "vision_rejected"
            if self.prepare is not None and self.call("observe", stage="close") != "accepted":
                return "verification_failed"
            if self.call("align_above") != "tared":
                return "cap"
            result = self.call("descend_entry")
            if result in ("r6", "free_descent"):
                result = self.call("insert")
            if result == "floor_evidence":
                assert self.call("seat_check") == "supported"
                if self.on_seat is not None:
                    self.on_seat()
                unload = self.call("unload")
                if unload != "unloaded":
                    return f"unload_{unload}"
                withdraw = self.call("withdraw")
                return "seated" if withdraw == "clear" else f"withdraw_{withdraw}"
            if result == "cap":
                return result
            if self.in_hole:
                return f"{result}_in_hole"
            relief = self.call("retreat")
            if relief == "cap":
                return relief
            if attempt == 0 and result in ("rim_block", "jam"):
                if relief != "clear":
                    return "retry_lift_failed"
                continue
            return result
        raise AssertionError("retry loop did not terminate")


def encoded(phase, delta, turn):
    return (phase, np.asarray(delta).tobytes(), np.asarray(turn).tobytes())


def decoded(commands, phase):
    return [(np.frombuffer(d), np.frombuffer(t)) for *_, name, d, t in commands if name == phase]


@pytest.fixture(scope="module")
def archived_grid():
    threads = cv2.getNumThreads()
    cv2.setNumThreads(1)
    try:
        frames, geometry, mount = grid.captured_frames()
        clean = grid.fit_frames(frames, geometry, mount, grid.source.SCENARIOS[0], 0)
        yield frames, geometry, mount, clean
    finally:
        cv2.setNumThreads(threads)


@pytest.fixture(scope="module")
def extraction():
    profiles, parameters = fit([load_trace(label) for label in LABELS])
    calibration = json.loads(f2_evidence("fh_f2_calib/calibration.json").read_text())
    return profiles, parameters, np.array(calibration["coefficients"])


def paired_grid(archived_grid, seeds, plant_type=None):
    """Run each seed with the live skill and with L0, assert identical scorer rows and plant commands,
    and yield (seed, row, commands)."""
    traces = []
    original_step = grid.EntryPlant.step

    def record(plant, delta, turn):
        traces.append((plant.substeps, *encoded(plant._phase, delta, turn)))
        return original_step(plant, delta, turn)

    with patch.object(grid.EntryPlant, "step", record):
        for seed in seeds:
            runs = []
            for controller in (VisionEntrySkill, GridL0):
                plant = {} if plant_type is None else {"EntryPlant": plant_type(seed)}
                with patch.multiple(grid, VisionEntrySkill=controller, **plant):
                    runs.append((grid.run_case(*archived_grid, seed), traces))
                traces = []
            (baseline, expected), (actual, commands) = runs
            assert actual == baseline, seed
            assert commands == expected, seed
            yield seed, baseline, expected


def test_l0_matches_live_skill_on_archived_cases(archived_grid):
    outcomes = Counter()
    command_count = 0
    for _, baseline, commands in paired_grid(archived_grid, ARCHIVED_SEEDS):
        outcomes[baseline["group"], baseline["outcome"]] += 1
        command_count += len(commands)
        if baseline["outcome"] == "seated":
            assert decoded(commands, "withdraw") and decoded(commands, "withdraw_hold")
    assert sum(outcomes.values()) == len(ARCHIVED_SEEDS) == 42
    print(f"{len(ARCHIVED_SEEDS)} archived seeds, {command_count} identical commands, {dict(outcomes)}")


def test_l0_matches_live_skill_on_calibrated_extraction(archived_grid, extraction):
    """The archived grid plant releases the plug without tension. Here the fitted extraction law loads the
    compliant pull with tension, lateral force and tip moment."""
    profiles, parameters, coefficients = extraction

    def plant_type(seed):
        return type("Plant", (R8EntryPlant,), dict(profile=profiles[seed % len(profiles)],
                                                    parameters=parameters, coefficients=coefficients))

    outcomes = Counter()
    lateral = turned = 0
    command_count = 0
    for _, baseline, commands in paired_grid(archived_grid, EXTRACTION_SEEDS, plant_type):
        outcomes[baseline["outcome"]] += 1
        command_count += len(commands)
        pulls = decoded(commands, "withdraw")
        lateral += any(d[:2].any() for d, _ in pulls)
        turned += any(t.any() for _, t in pulls)
    assert outcomes["seated"] >= 6, outcomes
    assert lateral and turned
    print(f"{len(EXTRACTION_SEEDS)} calibrated extraction seeds, {command_count} identical commands, "
          f"{dict(outcomes)}; {lateral} with lateral and {turned} with moment-following withdraw commands")


@pytest.mark.parametrize("calibrated", [False, True], ids=["archived", "calibrated"])
def test_agent_defaults_match_l0(archived_grid, extraction, calibrated):
    profiles, parameters, coefficients = extraction
    seeds = EXTRACTION_SEEDS if calibrated else ARCHIVED_SEEDS
    original_step = grid.EntryPlant.step
    command_count = 0
    seated_count = 0
    for seed in seeds:
        outcomes = []
        for adapter in (GridL0, GridPublic):
            commands, terminations = [], []

            def record(plant, delta, turn):
                commands.append((plant.substeps, *encoded(plant._phase, delta, turn)))
                return original_step(plant, delta, turn)

            def controller(*args, **kwargs):
                skill = adapter(*args, **kwargs)
                if adapter is GridL0:
                    skill.sequence._on_primitive = lambda r: terminations.append((r.name, r.termination))
                else:
                    skill.terminations = terminations
                return skill

            plant_type = grid.EntryPlant
            if calibrated:
                plant_type = type("Plant", (R8EntryPlant,), dict(profile=profiles[seed % len(profiles)],
                                  parameters=parameters, coefficients=coefficients))
            with patch.object(grid.EntryPlant, "step", record), patch.multiple(
                    grid, VisionEntrySkill=controller, EntryPlant=plant_type):
                row = grid.run_case(*archived_grid, seed)
            outcomes.append((row, terminations, commands))
        (expected, l0_terms, l0_commands), (actual, agent_terms, agent_commands) = outcomes
        # Public retreat owns both retry lift legs and wrist observe owns the return.
        # The scorer's branches below also compare each private leg's verdict.
        for i, (name, _) in enumerate(l0_terms):
            if name == "_retry_lift":
                end = i + 1
                if l0_terms[end][0] == "_retry_clearance":
                    end += 1
                result = l0_terms[end - 1][1]
                if l0_terms[end][0] == "_return_to_view":
                    assert l0_terms[end][1] == "reobserve"
                    end += 1
                l0_terms[i:end] = [("retreat", result)]
                break
        assert agent_terms == l0_terms, seed
        assert len(agent_commands) == len(l0_commands), seed
        first = next((i for i, (left, right) in enumerate(zip(l0_commands, agent_commands, strict=True))
                      if left != right), None)
        assert first is None, (seed, first)
        assert actual == expected, seed
        command_count += len(agent_commands)
        if actual["outcome"] == "seated":
            seated_count += 1
            assert l0_terms[-3:] == [("seat_check", "supported"), ("unload", "unloaded"), ("withdraw", "clear")]
            for phase in ("insert", "unload", "withdraw", "withdraw_hold"):
                assert decoded(agent_commands, phase)
    assert seated_count
    print(f"{len(seeds)} seeds, {seated_count} seated, {command_count} identical commands and exact tool terminations")


class RecordingReplay(WithdrawReplay):
    stuck_after_mm = None

    def __init__(self, profile, parameters):
        super().__init__(profile, parameters)
        self.commands = []
        self.stuck_at = None

    def step(self, delta, turn):
        self.commands.append(encoded(self.phase, delta, turn))
        samples, flag = super().step(delta, turn)
        if self.stuck_after_mm is not None and self.phase == "withdraw":
            # The plug stops after a short pull; further lift only stretches the gel.
            if self.stuck_at is None and self.xyz[2] - self.initial[2] >= self.stuck_after_mm:
                self.stuck_at = self.xyz[2]
            if self.stuck_at is not None:
                tension = .8 + AXIAL_STIFFNESS * max(0., self.xyz[2] - self.stuck_at)
                return [(np.array([0., 0., -tension]), np.zeros(3))], flag
        return samples, flag


@pytest.mark.parametrize("stuck_after_mm", [None, .07], ids=["free", "stuck"])
@pytest.mark.parametrize("index", range(3), ids=LABELS)
def test_l0_unload_withdraw_matches_live_on_extraction_replay(extraction, index, stuck_after_mm):
    profiles, parameters, _ = extraction
    plant_type = type("Plant", (RecordingReplay,), dict(stuck_after_mm=stuck_after_mm))
    live_plant = plant_type(profiles[index], parameters)
    live = VisionEntrySkill(live_plant, None)
    expected = live.unload_withdraw(0.)
    l0_plant = plant_type(profiles[index], parameters)
    sequence = L0Sequence(l0_plant, None)
    sequence.state = "floor_evidence"
    actual = sequence.unload_withdraw()
    assert expected == ("clear" if stuck_after_mm is None else "stalled")
    assert actual == (expected if expected == "clear" else f"{live.calls[-1].name}_{expected}")
    assert l0_plant.commands == live_plant.commands
    assert [r.as_dict() for r in sequence.controller.calls] == [r.as_dict() for r in live.calls]
    np.testing.assert_array_equal(l0_plant.history, live_plant.history)
    public_plant = plant_type(profiles[index], parameters)
    public = VisionPrimitives(public_plant, None)
    public.state = "floor_evidence"
    assert call_tool(public, "unload", {}).termination == "unloaded"
    assert call_tool(public, "withdraw", {}).termination == expected
    assert public_plant.commands == l0_plant.commands
    assert [r.as_dict() for r in public.controller.calls] == [r.as_dict() for r in sequence.controller.calls]
    np.testing.assert_array_equal(public_plant.history, l0_plant.history)


FAKE_PROFILES = ["seat", "retry_then_seat", "retry_then_block", "vision_rejected", "close_rejected",
                 "entry_cap", "withdraw_cap", "timeout"]
# Compliant-withdrawal exits that only the live r8 profile has.
R8_WITHDRAW_PROFILES = ["withdraw_stall", "withdraw_bind", "withdraw_timeout", "withdraw_residual"]
EXPECTED = {"seat": "seated", "retry_then_seat": "seated", "retry_then_block": "rim_block",
            "vision_rejected": "vision_rejected", "close_rejected": "verification_failed",
            "entry_cap": "cap", "withdraw_cap": "withdraw_cap", "timeout": "timeout",
            "withdraw_stall": "withdraw_stalled", "withdraw_bind": "withdraw_stalled",
            "withdraw_timeout": "withdraw_timeout", "withdraw_residual": "withdraw_loaded_at_clearance"}


def run_fake(cls, profile):
    attempt_numbers = []
    seat_hooks = []
    plant = Fixture()
    plant.tip[2] = 6.

    def load(tip):
        if profile.startswith("retry") and (not plant.returns or profile == "retry_then_block"):
            return np.array([0., 0., max(0., -tip[2] * 20)])
        if profile == "entry_cap" and tip[2] < .5:
            return np.array([0., 0., 4.])
        if profile == "withdraw_cap" and plant.phase == "withdraw":
            return np.array([0., 0., -4.])
        if profile == "withdraw_stall" and plant.phase == "withdraw":
            return np.array([.3, -.2, -1.2])  # held plug: lateral load and tension below the soft load
        if profile == "withdraw_bind" and plant.phase == "withdraw":
            return np.array([0., .4, -2.6])  # above the soft load: stop, then ease down
        if profile == "withdraw_residual" and plant.phase == "withdraw_hold":
            return np.array([.9, 0., 0.])  # residual load at the clearance height
        return np.array([0., 0., max(0., (-tip[2] - 9.14) * 30)])

    plant.load = load
    step = plant.step
    if profile == "timeout":
        def no_vertical_progress(delta, turn):
            prior = plant.tip.copy()
            result = step(delta, turn)
            if plant.phase == "vertical_entry" and prior[2] < .2:
                plant.tip = prior
            return result

        plant.step = no_vertical_progress
    elif profile in ("withdraw_stall", "withdraw_timeout"):
        def slow_pull(delta, turn):
            prior = plant.tip.copy()
            samples, flag = step(delta, turn)
            if plant.phase == "withdraw":
                # Stall: the plug does not follow and loads a tip moment. Timeout: it follows at 5 %.
                plant.tip = prior + (0. if profile == "withdraw_stall" else .05) * delta
                if profile == "withdraw_stall":
                    samples = [(force, np.array([12., -8., 0.])) for force, _ in samples]
            return samples, flag

        plant.step = slow_pull

    def capture(attempt, index):
        attempt_numbers.append(attempt)
        if profile != "vision_rejected":
            return observation(x=float(plant.tip[0]), height=float(plant.tip[2]))

    def prepare(c, obs, attempt):
        return c.observe(lambda _: None if profile == "close_rejected" else obs, reference=obs)

    skill = cls(plant, capture, prepare=prepare, on_seat=lambda: seat_hooks.append(plant.sim_time()))
    outcome = skill.run()
    c = skill if cls is VisionEntrySkill else skill.controller
    commands = [encoded(*row) for row in plant.commands]
    reports = [report.as_dict() for report in c.calls]
    return outcome, commands, reports, attempt_numbers, seat_hooks


@pytest.mark.parametrize("profile", FAKE_PROFILES + R8_WITHDRAW_PROFILES)
def test_l0_fake_backend_branches(profile):
    baseline = run_fake(VisionEntrySkill, profile)
    assert run_fake(L0Sequence, profile) == baseline
    assert baseline[0] == EXPECTED[profile]
    if profile.startswith("retry"):
        assert 1 in baseline[3]
    pulls = decoded(baseline[1], "withdraw")
    if profile == "withdraw_stall":
        assert any(d[:2].any() for d, _ in pulls) and any(t.any() for _, t in pulls)
    if profile == "withdraw_bind":
        assert any(d[2] < 0. for d, _ in pulls)  # eased down after WITHDRAW_EASE_S at the soft load


@pytest.mark.parametrize("profile", FAKE_PROFILES)
def test_l0_fake_backend_branches_r7_constants(profile):
    with r7_constants():
        baseline = run_fake(VisionEntrySkill, profile)
        assert run_fake(L0Sequence, profile) == baseline
    assert baseline[0] == EXPECTED[profile]


def test_l0_matches_r7_constants_on_archived_subset(archived_grid):
    outcomes = Counter()
    with r7_constants():
        for _, baseline, _ in paired_grid(archived_grid, R7_ARCHIVED_SEEDS):
            outcomes[baseline["outcome"]] += 1
    assert outcomes == {"seated": 2, "retry_lift_failed": 2}, outcomes
