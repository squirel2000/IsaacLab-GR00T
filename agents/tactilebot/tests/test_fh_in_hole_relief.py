"""CPU fixtures for the F3e tool limits and escalation boundary."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_agent_bridge import AgentBridge, history_payload
from hdmi_gates.fh_agent_runner import run_episode
from hdmi_gates.fh_f3b3_offline import f3c_fixture
from hdmi_gates.fh_in_hole_relief import FEED_ENVELOPE_N, InHoleRelief, PULL_CLEARANCE_MM
from hdmi_gates.fh_l1_sequence import L1Sequence, RELAX_NO_PROGRESS_CYCLES
from hdmi_gates.fh_vprims import VisionPrimitives, _Stroke
from test_vision_entry_skill import Fixture, ZERO, observation

E2 = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill/fh_f3e/e2"
MODES = {"probe": {}, "shift": {"x_mm": .10}, "turn": {"axis": "pitch", "angle_deg": .8},
         "feed": {}, "extract": {}, "comply": {}}


def primitives(plant, route=VisionPrimitives):
    obj = route(plant, lambda *_: observation())
    obj.state = "contact"
    obj.controller.in_hole = True
    obj.stroke = _Stroke(0., plant.tip[2], 0., branch="free_descent")
    return obj


def contact_plant(load=None, depth=7.2):
    plant = Fixture(load)
    plant.tip[2] = -depth
    plant.plug_axis_estimate = lambda: np.array([0., 0., 1.])
    plant.realized_tip_est_mm = plant.tip_est_mm
    return plant


def quantity(report, key):
    return report.quantities[key].value


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("preloaded", [True, False])
def test_modes_stop_at_first_raw_cap(mode, preloaded):
    plant = contact_plant(lambda _: np.array([0., 0., 3.1]))
    tool = primitives(plant)
    plant_dt = plant.dt
    if preloaded:
        tool.controller.raw_force = np.array([0., 0., 3.1])
    elif mode == "turn":
        tool.controller.raw_force = tool.controller.force = np.array([0., 0., .5])
    report = tool.relieve_in_hole(mode, **MODES[mode])
    assert len(plant.commands) == (0 if preloaded else 1)
    assert report.duration_s <= plant_dt + 1e-10
    assert quantity(report, "peak_raw_resultant") == 3.1
    assert report.allowed_next == []
    if mode == "extract":
        assert report.termination == "stuck" and report.flags == ["cap"]
    else:
        assert report.termination == "cap"


def test_probe_is_radial_and_returns_wrench_response():
    plant = contact_plant(lambda tip: np.array([.15 + 2 * tip[0], 0., .5]))
    tool = primitives(plant)
    tool.controller.force = tool.controller.raw_force = plant.load(plant.tip)
    report = tool.relieve_in_hole("probe")
    assert report.termination == "probed" and report.duration_s <= 2.
    offsets = np.cumsum([delta[:2] for _, delta, _ in plant.commands], axis=0)
    assert np.linalg.norm(offsets, axis=1).max() == pytest.approx(.02)
    np.testing.assert_allclose(offsets[-1], 0., atol=1e-12)
    assert quantity(report, "best_direction") == (-1, 0)
    for direction in range(1, 5):
        assert len(quantity(report, f"probe_lateral_{direction}")) == 2
        assert len(quantity(report, f"probe_moment_{direction}")) == 3
    assert not any(np.any(turn) for _, _, turn in plant.commands)


def test_shift_budgets_and_sustained_filtered_rise():
    plant = contact_plant()
    tool = primitives(plant)
    for target in ({"x_mm": .10, "y_mm": .10}, {"x_mm": -.10}):
        report = tool.relieve_in_hole("shift", target_n=0., **target)
        assert report.duration_s <= 2.
        assert quantity(report, "shift_travel") == pytest.approx(.10)
    assert tool.relieve_in_hole("shift", x_mm=.10).termination == "travel_limit"
    assert sum(np.linalg.norm(delta[:2]) for _, delta, _ in plant.commands) == pytest.approx(.20)

    plant = contact_plant(lambda tip: np.array([min(.30, 30. * tip[0]), 0., 0.]))
    report = primitives(plant).relieve_in_hole("shift", x_mm=.1, target_n=0.)
    assert report.termination == "rising_load"
    assert 3 < len(plant.commands) <= 15


@pytest.mark.parametrize("axis,component", [("roll", 0), ("pitch", 1)])
def test_turn_step_rate_range_and_rollback(axis, component):
    plant = contact_plant(lambda _: np.array([0., 0., .5]))
    tool = primitives(plant)
    tool.controller.force = tool.controller.raw_force = plant.load(plant.tip)
    report = tool.relieve_in_hole("turn", axis=axis, angle_deg=-.8)
    assert report.termination == "turned" and report.duration_s <= 5.
    commands = np.array([turn for _, _, turn in plant.commands])
    assert np.abs(commands).max() <= min(.05, .3 * plant.dt) + 1e-12
    assert commands[:, component].sum() == pytest.approx(-.8)
    assert np.abs(commands).sum() == pytest.approx(.8)
    assert quantity(report, "achieved_turn") == pytest.approx(-.8)

    plant.commands.clear()
    plant.load = lambda _: np.array([0., 0., .5 + .3 * min(len(plant.commands) / 12, 1.)])
    report = tool.relieve_in_hole("turn", axis=axis, angle_deg=.2, accept_if_falling=True)
    assert report.termination == "turn_undone"
    commands = np.array([turn for _, _, turn in plant.commands])
    assert 6 <= len(commands) <= 18
    np.testing.assert_array_equal(commands[-3:], -commands[-6:-3][::-1])
    assert quantity(report, "achieved_turn") == pytest.approx(commands[:, component].sum())


@pytest.mark.parametrize("depth,outcome", [(7.2, "stalled"), (9.05, "shallow_floor"), (9.13, "floor_evidence")])
def test_feed_envelope_and_floor_depth(depth, outcome):
    load = np.array([FEED_ENVELOPE_N, 0., 1.01]) * .97
    load[2] = 1.01
    plant = contact_plant(lambda _: load, depth)
    tool = primitives(plant)
    tool.controller.force = tool.controller.raw_force = load
    report = tool.relieve_in_hole("feed", stall_s=1.25)
    assert report.termination == outcome
    assert report.duration_s == pytest.approx(1.25)
    assert all(not np.any(delta) and not np.any(turn) for _, delta, turn in plant.commands)


def test_feed_travel_and_speed():
    plant = contact_plant()
    report = primitives(plant).relieve_in_hole("feed", max_travel_mm=.10, speed_mm_s=.1)
    assert report.termination == "travel_limit" and report.duration_s <= 35.
    assert quantity(report, "progress") == pytest.approx(.10)
    for _, delta, turn in plant.commands:
        assert -.1 * plant.dt - 1e-12 <= delta[2] <= 0.
        assert not np.any(turn)


def test_feed_pivot_uses_a_separate_tick():
    load = np.array([0., 0., .45])
    plant = contact_plant(lambda _: load)
    tool = primitives(plant)
    tool.controller.force = tool.controller.raw_force = load
    tool.controller.moment = np.array([30., 0., 0.])
    report = tool.relieve_in_hole("feed", pivot="on", max_travel_mm=.10)
    assert report.termination == "stalled"
    assert np.any(plant.commands[0][2])
    assert all(delta[2] == 0. for _, delta, turn in plant.commands if np.any(turn))


def test_extract_follows_axis_and_requires_realized_clearance_and_hold():
    plant = contact_plant(depth=.10)
    angle = np.deg2rad(1.9)
    axis = np.array([np.sin(angle), 0., np.cos(angle)])
    plant.plug_axis_estimate = lambda: axis
    report = primitives(plant).relieve_in_hole("extract", speed_mm_s=.2)
    assert report.termination == "extracted" and report.duration_s <= 90.
    assert plant.tip[2] >= 3. - 1e-10
    assert quantity(report, "rim_clearance") >= 1.
    assert quantity(report, "post_extract_lift") == pytest.approx(2.)
    assert all(np.linalg.norm(delta) <= .002 for _, delta, _ in plant.commands)
    moving = [delta for _, delta, _ in plant.commands if np.any(delta)]
    first_vertical = next(i for i, delta in enumerate(moving) if delta[0] == 0.)
    assert all(np.linalg.norm(np.cross(delta, axis)) < 1e-12 for delta in moving[:first_vertical])
    assert all(not np.any(delta[:2]) for delta in moving[first_vertical:])
    assert sum(not np.any(delta) for _, delta, _ in plant.commands) >= 59


def pull_relief(moment=7.):
    plant = contact_plant()
    load = np.array([1.1, 0., 0.])
    controller = SimpleNamespace(b=plant, raw_force=load, force=load, moment=np.array([0., moment, 0.]))
    return InHoleRelief(controller, lambda *_: None, 1., limit=FEED_ENVELOPE_N)


@pytest.mark.parametrize("reason", ["before_pull", "load_rise"])
@pytest.mark.parametrize("result, expected_stop", [
    ("cap", "cap"), ("grasp_guard", "grasp_guard"), ("missing_pose", "missing_pose"),
    ("sim_time_limit", "sim_time_limit"), ("deadline", "time_limit"),
    ("time_limit", None), ("no_relief", None), ("turn_limit", None),
    ("load_blocked", None), ("floor_evidence", None),
])
def test_compliant_pull_only_aborts_on_safety_stops(monkeypatch, reason, result, expected_stop):
    relief = pull_relief()
    lifts = []

    def pause(kind, seconds, budget):
        relief.turn_travel = 0.
        if kind != reason:
            return "relaxed"
        if result == "deadline":
            relief.b.clock = round(relief.end / relief.b.dt)
            return "time_limit"
        return result

    def step(delta):
        lifts.append(delta[2])
        return "lift_absorbed"

    monkeypatch.setattr(relief, "_pause_pull", pause)
    monkeypatch.setattr(relief, "step", step)
    assert relief.compliant_extract() == (expected_stop or "lift_absorbed")
    assert len(lifts) == (0 if expected_stop else 1)
    assert all(lift > 0. for lift in lifts)


@pytest.mark.parametrize("result, spend_budget, pause_ticks", [
    ("time_limit", False, [0, 3]), ("load_blocked", False, [0, 3]),
    ("relaxed", True, [0]), ("no_relief", False, [0]), ("turn_limit", False, [0]),
])
@pytest.mark.parametrize("reset", ["load", "moment"])
def test_compliant_pull_rearms_only_after_trigger_clears_and_budget_remains(
        monkeypatch, result, spend_budget, pause_ticks, reset):
    relief = pull_relief()
    observed = []

    def pause(reason, seconds, budget):
        relief.turn_travel = 0.
        if reason == "before_pull":
            return "relaxed"
        assert len(observed) < len(pause_ticks)
        observed.append(relief.b.clock)
        if spend_budget:
            relief.turn_travel = budget
        return result

    def step(delta):
        assert delta[2] > 0.
        relief.b.clock += 1
        if reset == "load":
            relief.c.raw_force[0] = .9 if relief.b.clock == 2 else 1.1
        else:
            relief.c.moment[1] = {1: 4., 2: 2.9}.get(relief.b.clock, 7.)
        return "lift_absorbed" if relief.b.clock == 4 else None

    monkeypatch.setattr(relief, "_pause_pull", pause)
    monkeypatch.setattr(relief, "step", step)
    assert relief.compliant_extract() == "lift_absorbed"
    assert observed == pause_ticks


@pytest.mark.parametrize("reset", ["raw", "filtered", "range", "fk"])
def test_compliant_clearance_requires_unbroken_stable_hold(monkeypatch, reset):
    relief = pull_relief(moment=0.)
    relief.b.tip[2] = PULL_CLEARANCE_MM
    relief.c.raw_force = np.array([.18, 0., 0.])
    relief.c.force = relief.c.raw_force.copy()

    def pause(*_):
        relief.turn_travel = 0.
        return "relaxed"

    disturbed_tick = 30

    def realized_tip():
        return relief.b.tip - (np.array([0., 0., .001])
                               if reset == "fk" and relief.b.clock == disturbed_tick else 0.)

    def step(_=ZERO):
        relief.b.clock += 1
        disturbed = relief.b.clock == disturbed_tick
        relief.c.raw_force[0] = .41 if disturbed and reset == "raw" else .18
        relief.c.force[0] = .41 if disturbed and reset == "filtered" else .18
        if disturbed and reset == "range":
            relief.c.raw_force[0] = .26

    monkeypatch.setattr(relief, "_pause_pull", pause)
    monkeypatch.setattr(relief, "step", step)
    monkeypatch.setattr(relief.b, "realized_tip_est_mm", realized_tip)
    assert relief.compliant_extract() == "extracted"
    assert relief.b.clock == disturbed_tick + 1 + round(.5 / relief.b.dt)


class StuckPlug(Fixture):
    """Friction pins the plug. The hand realizes 10% of a short tensile command."""

    def __init__(self):
        self.samples = []
        self.angle = np.deg2rad(1.9)
        self.axis = np.array([np.sin(self.angle), 0., np.cos(self.angle)])
        self.origin = np.array([0., 0., -7.2])
        super().__init__(self.wrench)
        self.tip = self.origin.copy()

    def wrench(self, tip):
        delta = tip - self.origin
        lift = max(0., float(delta @ self.axis))
        # Static interference plus a transverse breakaway spike at the e1 offset.
        lateral_error = abs(delta[0] * np.cos(self.angle) - delta[2] * np.sin(self.angle))
        transverse = 2.8 if lift > 0. and lateral_error >= .00155 else 0.
        return np.array([0., transverse, -min(2.35, 40. * lift)])

    def plug_axis_estimate(self):
        return self.axis

    def realized_tip_est_mm(self):
        return self.origin + .10 * (self.tip - self.origin)

    def step(self, delta, turn):
        rows, flag = super().step(delta, turn)
        self.samples.extend((self.sim_time(), np.linalg.norm(force), self.tip[2] - self.origin[2],
                             self.realized_tip_est_mm()[2] - self.origin[2]) for force, _ in rows)
        return rows, flag


def original_l1():
    path = E2 / "backup/hdmi_gates/fh_l1_sequence.py"
    return runpy.run_path(str(path), run_name="hdmi_gates._before_e2")["L1Sequence"]


def rule4_extraction():
    rows = []
    for route in (original_l1(), L1Sequence):
        plant = StuckPlug()
        obj = primitives(plant, route)
        obj.state = "unloaded"
        obj._safe_fail("limiter_stall", "unloaded")
        result = obj.controller.calls[-1].params["withdrawal"]
        peak = max(plant.samples, key=lambda row: row[1])
        rows.append(SimpleNamespace(result=result, peak=peak, final=plant.samples[-1],
                                    commands=plant.commands))
    return rows


def test_rule4_stuck_plant():
    old, new = rule4_extraction()
    assert old.result == "cap"
    time, peak, commanded, realized = old.peak
    assert peak > 3. and time <= .2
    assert .043 <= commanded <= .053
    assert .004 <= realized <= .006
    assert new.result == "stuck"
    assert new.peak[1] <= 2.8
    assert new.final[2] < 7.2 and new.final[0] <= 90.
    assert any(delta[2] < 0. for _, delta, _ in new.commands)
    assert any(not delta[2] and np.any(delta[:2]) for _, delta, _ in new.commands)


@pytest.mark.parametrize("case", ["quiet", "false_floor", "bind"])
def test_l1_parity_and_escalation_tick(case, tmp_path):
    outcomes, commands, ticks, reasons = [], [], [], []
    for route in (original_l1(), L1Sequence):
        plant = f3c_fixture(case)
        route_obj = route(plant, lambda *_: observation())
        events = {}

        def record(report):
            if report.name == "insert" and report.termination in ("limiter_stall", "shallow_floor"):
                events.setdefault("trigger", (plant.clock, len(plant.commands), report.termination))
            if report.name == "unload":
                events.setdefault("unload", (plant.clock, len(plant.commands)))

        route_obj._on_primitive = record
        outcomes.append(route_obj.run())
        commands.append([(phase, delta.tobytes(), turn.tobytes()) for phase, delta, turn in plant.commands])
        ticks.append(events.get("trigger"))

    assert outcomes[0] == outcomes[1]
    prior = next((i for i, cmd in enumerate(commands[0]) if cmd[0] == "withdraw"), len(commands[0]))
    assert commands[0][:prior] == commands[1][:prior]
    if outcomes[0] == "seated":
        assert commands[0] == commands[1]
    assert ticks[0] == ticks[1]

    plant = f3c_fixture(case)
    bridge = AgentBridge(tmp_path, plant.sim_time, mode="escalate_l1")
    options = bridge.episode_options()

    def policy(history):
        reasons.append((bridge.trigger, plant.clock, len(plant.commands)))
        payload = history_payload(history, bridge.names)
        assert "relieve_in_hole" in payload[-1]["allowed_next"]
        assert payload[-1]["termination"] == bridge.trigger
        return None

    result = run_episode(plant, lambda *_: observation(), policy, tmp_path / "calls.jsonl", **options)
    if ticks[0] is None:
        assert not reasons and result.termination == outcomes[0]
    else:
        tick, count, cause = ticks[0]
        assert reasons == [(cause, tick, count)] and result.termination == "completed"
        escalated = [(phase, delta.tobytes(), turn.tobytes()) for phase, delta, turn in plant.commands]
        assert escalated == commands[0][:count]


class Wedge(Fixture):
    """Stored angular deflection with a breakaway threshold and bounded pad jitter."""

    def __init__(self, sign=1., *, stiffness=22.):
        self.theta = 1.9
        self.sign = sign
        self.stiffness = stiffness
        self.force_samples = []
        super().__init__(self.wrench)
        self.tip[2] = -7.
        self.plug_axis_estimate = lambda: np.array([0., 0., 1.])
        self.realized_tip_est_mm = self.tip_est_mm

    def wrench(self, tip):
        noise = .045 * np.sin(self.clock * 2.1)
        sample = np.array([.23 + noise, 0., max(.08, .4 - 35. * (tip[2] + 7.))])
        self.force_samples.append(np.linalg.norm(sample))
        return sample

    def moment(self):
        error = self.theta if self.sign > 0 else self.theta - 3.8
        return np.array([0., -np.sign(error) * max(0., self.stiffness * abs(error) - 1.), 0.])

    def step(self, delta, turn):
        if abs(self.moment()[1]) > 1.:
            self.theta += turn[1]
        rows, flag = super().step(delta, turn)
        return [(force, self.moment()) for force, _ in rows], flag


@pytest.mark.parametrize("sign", [1., -1.])
def test_comply_uses_measured_moment_after_unloading(sign):
    plant = Wedge(sign)
    tool = primitives(plant)
    c = tool.controller
    c.raw_force = c.force = plant.wrench(plant.tip)
    c.filter.y = np.r_[c.force, plant.moment()]
    c.moment = plant.moment()
    report = tool.relieve_in_hole("comply")
    assert report.termination == "relaxed"
    assert sign * quantity(report, "achieved_turn_vector")[1] < -1.7
    assert np.linalg.norm(quantity(report, "moment_end")) < 3.
    assert max(plant.force_samples) < 2.2
    assert all(delta[2] >= 0. for _, delta, _ in plant.commands)
    assert all(abs(turn[1]) <= .3 * plant.dt + 1e-12 for _, _, turn in plant.commands)


def test_comply_then_feed_gets_its_own_stall_clock():
    plant = contact_plant(lambda _: np.array([0., 0., .1]))
    obj = primitives(plant)
    report = obj.relieve_in_hole("comply", then_feed=True, max_travel_mm=.025)
    assert report.termination == "travel_limit"
    assert quantity(report, "comply_relaxed") is True
    assert all(delta[2] == 0 for _, delta, _ in plant.commands[:30])
    assert sum(delta[2] for _, delta, _ in plant.commands) == pytest.approx(-.025)


def test_extracted_observe_blocks_motion_if_clearance_is_lost():
    plant = contact_plant(depth=.1)
    obj = primitives(plant)
    assert obj.relieve_in_hole("extract").termination == "extracted"
    plant.tip[2] = .25
    count = len(plant.commands)
    assert obj.observe().termination == "cap"
    assert not plant.returns and len(plant.commands) == count


@pytest.mark.parametrize("escalate", [False, True])
def test_relax_turn_candidate_runs_before_handoff(escalate):
    plant = Wedge()
    obj = L1Sequence(plant, lambda *_: observation(), relax_turn=True, escalate_on_recovery=escalate)
    obj.state = "contact"
    obj.controller.in_hole = True
    obj.stroke = _Stroke(0., plant.tip[2], 0., branch="free_descent")
    # This branch tests bounded no-relief cycles and the extracted fallback.
    obj.controller.force = obj.controller.raw_force = np.array([0., 0., .08])
    obj.controller.moment = np.array([0., -30., 0.])
    plant.load = lambda tip: np.array([0., 0., .08])
    plant.moment = lambda: np.array([0., -30. if plant.phase == "insert" else 0., 0.])
    advance = plant.step

    def pinned_insert(delta, turn):
        return advance(ZERO if plant.phase == "insert" else delta, turn)

    plant.step = pinned_insert
    assert obj._after_insert("limiter_stall") == "unseated"
    cycles = [r for r in obj.controller.calls if r.name == "relax_turn"]
    assert [r.params["cycle"] for r in cycles] == list(range(1, RELAX_NO_PROGRESS_CYCLES + 1))
    assert all(r.params["comply"] in ("no_relief", "turn_limit") and r.params["feed"] == "stalled"
               for r in cycles)
    assert obj.controller.calls[-1].params["withdrawal"] == "extracted"
    assert plant.tip[2] >= PULL_CLEARANCE_MM
