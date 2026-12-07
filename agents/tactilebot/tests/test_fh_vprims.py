from collections import deque
import json
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_agent_runner import ToolCall, dry_run, run_episode
from hdmi_gates.fh_l0_sequence import L0Sequence
from hdmi_gates.fh_prims import Quantity, Report
from hdmi_gates.fh_tools import call_tool, render_report, tool_schemas
from hdmi_gates.fh_vprims import PARAMETERS, VisionPrimitives
from hdmi_gates.slide_skill import BODY_TIP_MM
from hdmi_gates.vision_entry_skill import OBSERVATION_MM
from offline_vision_entry_check import EntryPlant
from test_vision_entry_skill import Fixture, observation


def fixture(load=None):
    plant = Fixture(load)
    plant.tip[2] = 6.
    primitives = VisionPrimitives(plant, lambda *_: observation(x=0., height=6.))
    return plant, primitives


def test_public_schema_and_validation_before_motion():
    schemas = tool_schemas()
    assert len(schemas) == 10
    assert json.loads(json.dumps(schemas)) == schemas
    plant, p = fixture()
    for schema in schemas:
        name = schema["name"]
        specs = PARAMETERS[name]
        assert schema["parameters"]["additionalProperties"] is False
        valid = {key: False if spec.boolean else spec.choices[0] if spec.choices else spec.minimum
                 for key, spec in specs.items()}
        for key, spec in specs.items():
            bad = "invalid" if spec.choices else spec.maximum + 1
            rejected = call_tool(p, name, {**valid, key: bad})
            assert rejected.termination == "invalid_parameters"
            assert spec.rule in rejected.flag
    assert p.withdraw(speed_mm_s=float("nan")).termination == "invalid_parameters"
    assert p.withdraw(cap_n=True).termination == "invalid_parameters"
    assert p.descend_entry(extra=True).termination == "invalid_parameters"
    assert p.retreat(height_mm=None).termination == "invalid_parameters"
    assert p.retreat().termination == "invalid_state"
    assert p.insert().termination == "invalid_state"
    assert call_tool(p, "_return_to_view", {}).termination == "invalid_tool"
    assert call_tool(p, "observe", []).termination == "invalid_parameters"
    assert call_tool(L0Sequence(plant, lambda *_: None), "insert", {}).termination == "invalid_profile"
    assert not plant.commands


def test_observation_stages_vision_and_tare_reports():
    plant, p = fixture()
    plant.bias_info = lambda: {"bias_f_N": [.1, .2, .3], "bias_m_Nmm": [1., 2., 3.]}
    samples = deque([observation(head_gap=3.), observation(.1, yaw=1.2), observation(.1, yaw=1.2)])
    p.controller.capture = lambda *_: samples.popleft()
    assert p.observe("coarse").termination == "stage_unavailable"
    p.coarse_capture = lambda *_: observation(.1, yaw=1.2)
    assert p.observe("coarse").q("height") == 6.
    assert p.align_above().termination == "invalid_state"
    result = p.observe()
    assert result.termination == "accepted"
    assert {"head_wrist_disagree", "head_wrist_agree", "frame_agreement"} <= set(result.flags)
    np.testing.assert_array_equal(result.q("opening_xy_from_tip"), [-.1, 0.])
    assert p.observe("close").termination == "stage_unavailable"
    p.controller.prepare = lambda c, sample, attempt: c.observe(lambda _: sample, reference=sample)
    assert p.observe("close").termination == "accepted"
    assert p.align_above(yaw=1.2).termination == "yaw_mismatch"
    result = p.align_above(1.2, -1.2)
    assert result.termination == "tared"
    np.testing.assert_allclose(result.q("tip_xyz"), [.0 - .1, .4, 1.2])
    assert result.q("tare_force") == [.1, .2, .3]
    assert result.quantities["tare_force"].window_s == pytest.approx(.1)
    assert "free_air_sanity_pass" in result.flags


def test_public_contact_loop_full_cycle_and_wrench_reports():
    plant, p = fixture(lambda tip: np.array([0., 0., max(0., (-tip[2] - 9.12) * 20.)]))
    assert p.observe().termination == "accepted"
    assert p.align_above().termination == "tared"
    entry = p.descend_entry(force_n=1.2, speed=.25)
    assert entry.termination == "free_descent"
    assert entry.q("height") <= -.30
    assert entry.quantities["axial"].sigma == 0.
    assert entry.q("peak_axial") == 0.
    insert = p.insert(speed_mm_s=.5)
    assert insert.termination == "floor_evidence"
    assert insert.q("depth") >= 8.93
    assert insert.q("peak_moment") == 0.
    assert insert.q("progress_rate") > 0.
    assert insert.q("pivot_travel") == 0.
    before = len(plant.commands)
    evidence = p.seat_check(stall_s=.8, force_n=1.)
    assert evidence.q("seated") is True
    assert evidence.q("support_time") >= .8
    assert all(not delta.any() for _, delta, _ in plant.commands[before:])
    assert p.retreat(2.).termination == "invalid_state"
    result = p.unload()
    assert result.termination == "unloaded"
    assert abs(result.q("residual_axial")) < .15
    assert result.q("hold") == pytest.approx(.5)
    assert result.q("relief_travel") > 0.
    result = p.withdraw()
    assert result.termination == "clear"
    assert result.q("realized_lift") > 11.
    assert result.q("peak_pull") == 0.
    assert result.q("cap_hit") is False
    assert plant.tip[2] == pytest.approx(3.)
    assert plant.substeps == 6
    assert all(-delta[2] <= .5 * plant.dt + 1e-12 for phase, delta, _ in plant.commands if phase == "insert")


@pytest.mark.parametrize("pivot,stalled,expect_turn", [
    ("off", True, False), ("on", False, True),
    ("stall_only", False, False), ("stall_only", True, True),
])
def test_public_pivot_modes_require_low_load(pivot, stalled, expect_turn):
    _, p = fixture()
    p.stroke = SimpleNamespace(pivot=0.)
    c = p.controller
    c.in_hole = True
    c.force[:] = c.raw_force[:] = [0., 0., .4]
    c.moment[:] = [10., 0., 0.]
    delta, turn = p._insert_command(1.5, .25, pivot, np.zeros(2), deep=True, stalled=stalled)
    assert bool(turn.any()) is expect_turn
    assert delta[2] == 0. if expect_turn else -.25 * p.b.dt <= delta[2] < 0.
    c.raw_force[2] = 2.
    _, turn = p._insert_command(1.5, .25, pivot, np.zeros(2), deep=True, stalled=stalled)
    assert not turn.any()


def test_entry_cap_and_rim_recovery():
    plant, p = fixture(lambda tip: np.array([0., 0., max(0., -tip[2] * 20.)]))
    p.observe()
    p.align_above()
    assert p.descend_entry().termination == "rim_block"
    assert p.seat_check().q("seated") is False
    start = len(plant.commands)
    assert p.retreat(2.3).termination == "clear"
    assert p.attempt == 1
    assert all(not delta[:2].any() for _, delta, _ in plant.commands[start:])
    assert p.observe().termination == "accepted"
    p.align_above()
    plant.load = lambda tip: np.array([0., 0., 3.1])
    report = p.descend_entry()
    assert report.termination == "cap"
    assert report.q("peak_axial") == 3.1


def test_runner_callback_count_limit_and_jsonl(tmp_path):
    plant, _ = fixture()
    log = tmp_path / "calls.jsonl"

    def policy(history):
        if not history:
            return ToolCall("observe", {})
        assert len(history[-1].text) <= 600
        return {"name": "align_above", "arguments": {"height_mm": ["bad", float("nan")]}}

    result = run_episode(plant, lambda *_: observation(), policy, log, max_calls=3)
    assert result.termination == "call_limit"
    assert [step.report.termination for step in result.history] == ["accepted", "invalid_parameters",
                                                                    "invalid_parameters"]
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert [row["call_index"] for row in records] == [1, 2, 3]
    assert records[1]["report"]["params"]["height_mm"] == ["bad", None]
    assert not plant.commands
    long = Report("observe", {}, quantities={str(i): Quantity(i, .1, "N", .25) for i in range(100)})
    assert len(render_report(long)) <= 600
    assert "±0.1 N [0.25s]" in render_report(long)


def test_runner_time_budget_covers_vision_and_restores_substeps(tmp_path):
    plant, _ = fixture()

    def grab(controller, *_):
        controller.step("observe_hold")
        return observation()

    result = run_episode(plant, grab, [{"name": "observe"}], tmp_path / "vision.jsonl", max_sim_s=.07)
    assert result.termination == "sim_time_limit"
    assert result.history[-1].report.termination == "sim_time_limit"
    assert result.sim_time_s == pytest.approx(.05)
    assert len(plant.commands) == 1

    plant, _ = fixture()
    calls = [ToolCall(name, {}) for name in ("observe", "align_above", "descend_entry")]
    result = run_episode(plant, lambda *_: observation(), calls, tmp_path / "entry.jsonl", max_sim_s=4.021)
    assert result.termination == "sim_time_limit"
    assert result.history[-1].call.name == "descend_entry"
    assert any(phase == "vertical_entry" for phase, _, _ in plant.commands)
    assert result.sim_time_s <= 4.021
    assert plant.substeps == 6


def test_dry_run_ordinary_tool_path_over_cpu_plant(tmp_path):
    plant = EntryPlant(OBSERVATION_MM[:2], mouth_entry=True, housing_contact=True)
    plant.cmd[2] = plant.start_z = OBSERVATION_MM[2] + BODY_TIP_MM[2]
    calls = [ToolCall(name, {}) for name in ("observe", "align_above", "descend_entry")]
    result = dry_run(plant, calls, tmp_path / "plant.jsonl")
    assert result.termination == "completed"
    assert [step.report.termination for step in result.history] == ["accepted", "tared", "free_descent"]


@pytest.mark.parametrize("monitor,value,flag", [
    ("slip_mm", .151, "slip_guard"),
    ("matched_rotation_deg", 1., "rotation_guard"),
])
def test_supplied_grasp_monitor_terminates_contact_call(tmp_path, monitor, value, flag):
    plant, _ = fixture()
    calls = [ToolCall(name, {}) for name in ("observe", "align_above", "descend_entry", "insert")]
    result = run_episode(plant, lambda *_: observation(), calls, tmp_path / "grasp.jsonl",
                         **{monitor: lambda: value})
    assert result.termination == "grasp_guard"
    assert result.history[-1].report.flag == flag
    assert len(result.history) == 3
    assert [phase for phase, _, _ in plant.commands].count("vertical_entry") == 1
    assert plant.substeps == 6


def test_ease_down_requires_a_lift_and_valid_limits():
    plant, p = fixture()
    for key, values in {"depth_mm": (.049, 1.01), "speed_mm_s": (.049, .201),
                        "max_n": (.49, 1.51)}.items():
        for value in values:
            args = {"depth_mm": .05, "speed_mm_s": .05, "max_n": .5, key: value}
            assert p.ease_down(**args).termination == "invalid_parameters"
    assert p.ease_down(.05, .05, .5).termination == "invalid_state"
    assert p.ease_down(1., .2, 1.5).termination == "invalid_state"
    assert not plant.commands


@pytest.mark.parametrize("lift", ["retreat", "withdraw"])
def test_ease_down_stays_within_last_realized_lift(lift):
    plant, p = fixture()
    plant.tip[:] = [.2, .35, 1.9]

    def load(tip):
        phase = "l1_retreat" if lift == "retreat" else "withdraw"
        return np.array([0., 0., -.8 if plant.phase == phase and tip[2] >= 2.0 else 0.])

    plant.load = load
    p.state = "contact" if lift == "retreat" else "unloaded"
    raised = p.retreat(.3) if lift == "retreat" else p.withdraw(style="fixed")
    assert raised.termination == "extraction"
    assert 0.05 < raised.q("realized_lift") < .3
    assert raised.q("peak_pull") == pytest.approx(.8)
    first = p.ease_down(.05)
    rest = p.ease_down(1.)
    assert first.termination == rest.termination == "eased"
    assert first.q("realized_descent") == pytest.approx(.05)
    # Retreat already samples one built-in easing tick before reporting extraction.
    assert first.q("peak_pull") == pytest.approx(.8 if lift == "withdraw" else 0.)
    assert first.q("realized_descent") + rest.q("realized_descent") == pytest.approx(raised.q("realized_lift"))
    np.testing.assert_allclose(plant.tip, [.2, .35, 1.9])
    for phase, delta, rotation in plant.commands:
        if phase == "ease_down":
            assert not delta[:2].any() and not rotation.any()
            assert 0. < -delta[2] <= .2 * plant.dt
    assert plant.substeps == 6


@pytest.mark.parametrize("load, expected", [(1., "loaded"), (3., "cap")])
def test_ease_down_stops_on_wrench(load, expected):
    plant, p = fixture()
    p.state = "contact"
    assert p.retreat(.3).termination == "clear"
    plant.load = lambda _: np.array([load, 0., 0.])
    before = len(plant.commands)
    report = p.ease_down(.3)
    assert report.termination == expected
    assert report.q("peak_load") == load
    assert report.q("realized_descent") == pytest.approx(.2 * plant.dt)
    assert len(plant.commands) == before + 1
    if expected == "cap":
        assert p.ease_down(.3).termination == "invalid_state"
        assert p.unload().termination == "invalid_state"


def test_ease_down_times_out_without_descent():
    plant, p = fixture()
    p.state = "contact"
    assert p.retreat(.3).termination == "clear"
    step = plant.step
    plant.step = lambda delta, turn: step(np.zeros_like(delta), turn)
    result = p.ease_down(.1, .05)
    assert result.termination == "timeout"
    assert result.q("realized_descent") == 0.
    assert result.duration_s == pytest.approx(3., abs=plant.dt)
    assert plant.substeps == 6


@pytest.mark.parametrize("initial,load,termination,withdraw_legal", [
    (.05, .05, "timeout", True),
    (.15, .15, "timeout", True),
    (.18, .18, "timeout", False),
    (-.12, -.12, "tension", True),
    (-.18, -.18, "tension", False),
])
def test_agent_failed_unload_transitions(initial, load, termination, withdraw_legal):
    plant, p = fixture(lambda _: np.array([.37, 0., load]))
    plant.tip[2] = -.5
    p.state = "eased"
    p._lift_origin = -.8
    p.controller.raw_force[2] = p.controller.force[2] = initial
    report = p.unload(threshold_n=.1, lateral_check=True)
    assert report.termination == termination
    assert set(report.allowed_next) == {"unload", "ease_down", "withdraw"}
    if withdraw_legal:
        plant.load = lambda _: np.zeros(3)
        assert p.withdraw(height_mm=2., style="fixed").termination == "clear"
    else:
        assert p.withdraw(style="fixed").termination == "invalid_state"
        assert p.ease_down(.1).termination == "eased"
        p.controller.raw_force[2] = p.controller.force[2] = load
        assert p.unload(threshold_n=.1, lateral_check=True).termination == termination
        compliant = p.withdraw(style="compliant")
        assert compliant.termination == ("tension" if load < 0 else "timeout")
        assert not any(phase == "withdraw" for phase, *_ in plant.commands)


@pytest.mark.parametrize("failure", ["tension", "timeout"])
def test_failed_unload_resumes_in_hole_feed(failure):
    plant, p = fixture(lambda _: np.array([.37, 0., .05]))
    plant.tip[2] = 1.
    p.state = "aligned"
    p.descend_entry()
    assert p.stroke is not None

    plant.tip[2] = -7.
    p.state = "contact"
    p.controller.in_hole = True
    if failure == "tension":
        p.controller.raw_force[2] = p.controller.force[2] = -.2
    report = p.unload(lateral_check=True)
    assert report.termination == failure
    assert "insert" in report.allowed_next

    old_stroke = p.stroke
    plant.load = lambda _: np.array([0., 0., .05])
    start_z = plant.tip[2]
    assert p.insert().termination == "seat_unconfirmed"
    assert p.stroke is not old_stroke
    assert p.stroke.branch == old_stroke.branch
    assert plant.tip[2] < start_z


def test_retry_unload_after_lateral_timeout():
    plant, p = fixture(lambda _: np.array([.37, 0., .05]))
    plant.tip[2] = -.5
    p.state = "contact"
    assert p.unload(lateral_check=True).termination == "timeout"
    plant.load = lambda _: np.zeros(3)
    assert p.unload().termination == "unloaded"
    assert p.withdraw(height_mm=2.).termination == "clear"


def test_axial_unload_and_combined_compliant_withdraw():
    plant, p = fixture(lambda _: np.array([.3, 0., .05]))
    plant.tip[2] = -.5
    p.state = "floor_evidence"
    assert "withdraw" in p.allowed_next()
    assert p.withdraw(style="fixed").termination == "invalid_state"
    result = p.withdraw(height_mm=2., speed_mm_s=.05)
    assert result.termination == "clear"
    assert result.q("residual_lateral") == pytest.approx(.3)
    assert result.q("clear_low_load_hold") == pytest.approx(.5)
    assert plant.tip[2] == pytest.approx(3.)
    assert any(phase == "withdraw" and delta[0] > 0. for phase, delta, _ in plant.commands)


@pytest.mark.parametrize("arguments, cap, outcome", [({}, 3., "clear"), ({"cap_n": 2.}, 2., "cap")])
def test_compliant_withdraw_cap_can_only_lower_l0_cap(arguments, cap, outcome):
    plant, p = fixture()
    plant.tip[2] = .01
    plant.load = lambda tip: np.array([0., 0., -2.1 if tip[2] < .03 else 0.])
    p.state = "unloaded"

    report = p.withdraw(**arguments)

    assert p.controller.contact_cap_n == cap
    assert report.termination == outcome
    assert report.q("peak_pull") == pytest.approx(2.1)


def test_first_unload_tension_has_no_ease_down_travel():
    plant, p = fixture()
    plant.tip[2] = -7.
    p.state = "contact"
    p.controller.raw_force[2] = -.2
    result = p.unload()
    assert result.termination == "tension"
    assert "ease_down" in result.allowed_next
    state = p.decision_state()
    ease = p.ease_down(.1)
    assert ease.termination == "no_travel"
    assert ease.q("realized_descent") == 0.
    assert p.decision_state() == state
    assert not plant.commands


@pytest.mark.parametrize("retreat_first", [False, True])
def test_clear_withdraw_without_seat_enables_fresh_entry(retreat_first):
    from hdmi_gates.fh_f3b1_dryrun import run_fixture

    calls = [ToolCall("unload", {}), ToolCall("withdraw", {})]
    if retreat_first:
        calls.append(ToolCall("retreat", {"height_mm": .2}))
    calls += [ToolCall("observe", {}), ToolCall("align_above", {}), ToolCall("descend_entry", {})]
    result, _, _ = run_fixture("tilt_bind", calls, "/dev/null", max_sim_s=180.,
                               on_escalate=lambda _: None, stop_on_success=True)
    withdrawn = next(step.report for step in result.history if step.call.name == "withdraw")
    assert {"observe", "retreat"} <= set(withdrawn.allowed_next)
    assert result.history[-1].call.name == "descend_entry"
    assert result.history[-1].report.termination == "r6"


@pytest.mark.parametrize("axial,termination", [(-.2, "tension"), (.2, "timeout")])
def test_l0_failed_unload_matches_live_and_never_withdraws(axial, termination):
    from hdmi_gates.vision_entry_skill import VisionEntrySkill

    def loaded_plant():
        plant, _ = fixture(lambda _: np.array([.37, 0., axial]))
        plant.tip[2] = -.5
        return plant

    raw, replay = loaded_plant(), loaded_plant()
    live = VisionEntrySkill(raw, None)
    sequence = L0Sequence(replay, None)
    sequence.state = "floor_evidence"
    for controller in (live, sequence.controller):
        controller.force = np.array([.37, 0., axial])
        controller.raw_force = controller.force.copy()
    assert live.unload_withdraw(0.) == termination
    assert sequence.unload_withdraw() == "unload_" + termination
    assert len(raw.commands) == len(replay.commands)
    for left, right in zip(raw.commands, replay.commands):
        assert left[0] == right[0] == "unload"
        np.testing.assert_array_equal(left[1:], right[1:])
