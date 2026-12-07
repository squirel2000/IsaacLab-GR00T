"""CPU coverage for the opt-in L1 above-rim X alignment."""
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_agent_bridge import AgentBridge
from hdmi_gates.fh_agent_runner import run_episode
from hdmi_gates.fh_f3b3_offline import f3c_fixture
from hdmi_gates.fh_l1_sequence import L1Sequence
from test_vision_entry_skill import Fixture, observation


def axis(x_deg):
    x = np.deg2rad(x_deg)
    return np.array([np.sin(x), 0., np.cos(x)])


def command_bytes(plant):
    return [(phase, delta.tobytes(), turn.tobytes()) for phase, delta, turn in plant.commands]


@pytest.mark.parametrize("case", ["quiet", "bind", "false_floor"])
@pytest.mark.parametrize("escalate", [False, True])
def test_deadband_preserves_commands_and_handoff(case, escalate, tmp_path):
    runs = []
    for enabled in (False, True):
        plant = f3c_fixture(case)
        # The default route must never ask for tilt, clearance or new images.
        if enabled:
            plant.measured_plug_axis_estimate = lambda: axis(.45)
        frames, handoffs = [], []

        def capture(attempt, index):
            frames.append((attempt, index))
            assert index < 2
            return observation()

        if escalate:
            directory = tmp_path / str(enabled)
            bridge = AgentBridge(directory, plant.sim_time, mode="escalate_l1")

            def policy(_):
                handoffs.append((bridge.trigger, plant.clock, len(plant.commands)))
                return None

            result = run_episode(plant, lambda _, a, i: capture(a, i), policy,
                                 directory / "calls.jsonl", align_tilt=enabled,
                                 install=lambda: pytest.fail("unexpected registration"),
                                 **bridge.episode_options()).termination
        else:
            result = L1Sequence(plant, capture, align_tilt=enabled,
                                install=lambda: pytest.fail("unexpected registration")).run()
        runs.append((result, command_bytes(plant), frames, handoffs))
    assert runs[0] == runs[1]


@pytest.mark.parametrize("fresh_tilt,clearance,expected,passes", [
    (1.0, 6., "residual", 2),
    (0., 1.5, "aligned", 1),
    (0., -0.1, "insufficient_clearance", 0),
    (0., np.nan, "insufficient_clearance", 0),
    (None, 6., "fallback", 1),
])
def test_tilt_pass_limits_clearance_and_capture_failure(fresh_tilt, clearance, expected, passes):
    plant = Fixture()
    plant.tip[2] = 6.
    plant.realized_tip_est_mm = lambda: plant.tip_est_mm() - [0., 0., 6. - clearance]
    fit = SimpleNamespace(x=2.5)
    plant.measured_plug_axis_estimate = lambda: axis(fit.x)
    frames = []

    def capture(attempt, frame):
        frames.append((attempt, frame))
        return observation() if fresh_tilt is not None else None

    def install():
        fit.x = fresh_tilt

    route = L1Sequence(plant, capture, align_tilt=True, install=install)
    pre_turn = route.observation = observation()
    route.state = "observed"
    report = route.align_above()
    assert report.termination == "tared"
    readouts = [r for r in route.controller.calls if r.name == "align_tilt"]
    assert readouts[-1].termination == expected
    if expected == "fallback":
        fallback = readouts[-1].params
        assert fallback["reobserve"] == "fallback"
        assert fallback["rejected"] == "fit_failed,fit_failed,fit_failed"
        assert fallback["x_after_deg"] == pytest.approx(2.5)
        assert fallback["turn_clipped"] and fallback["outside_deadband"]
        assert route.observation is pre_turn
    turns = [turn for phase, delta, turn in plant.commands if phase == "align_tilt"]
    for phase, delta, _ in plant.commands:
        if phase == "align_tilt":
            assert not np.any(delta)
    if passes:
        assert sum(turn[1] for turn in turns) == pytest.approx(-2. - (passes - 1))
        assert max(abs(turn[1]) for turn in turns) <= .6 * plant.period_s
        assert all(r.params["clearance_mm"] >= 3. for r in readouts)
    else:
        assert not turns
    assert len(frames) == (3 if fresh_tilt is None else 2 * passes)
    assert len(frames) == len(set(frames))
    if expected == "residual":
        # A second above-rim approach after a rim retry shares the episode budget.
        plant.tip[2] = 6.
        route.state = "observed"
        route.attempt = 1
        start = len(plant.commands)
        assert route.align_above().termination == "tared"
        assert not any(phase == "align_tilt" for phase, _, _ in plant.commands[start:])
        assert len(frames) == 2 * passes
        reports = [r for r in route.controller.calls if r.name == "align_tilt"]
        assert reports[-1].termination == "pass_limit"


def test_tilt_turn_keeps_guard_active():
    plant = Fixture(lambda _: np.array([0., 0., 3.1]) if plant.phase == "align_tilt" else np.zeros(3))
    plant.tip[2] = 6.
    plant.realized_tip_est_mm = plant.tip_est_mm
    plant.measured_plug_axis_estimate = lambda: axis(-1.)
    route = L1Sequence(plant, lambda *_: pytest.fail("unexpected capture"), align_tilt=True,
                       install=lambda: pytest.fail("unexpected registration"))
    route.observation = observation()
    route.state = "observed"
    assert route.align_above().termination == "cap"
    assert [phase for phase, _, _ in plant.commands].count("align_tilt") == 1
    assert not plant.tares
