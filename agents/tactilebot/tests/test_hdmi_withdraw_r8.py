"""Regressions for the offline fit and the actual proposed runtime patch."""
from dataclasses import asdict
from unittest.mock import patch

import numpy as np
import pytest

from hdmi_withdraw_plant import (AXIAL_STIFFNESS, DT, LABELS, WithdrawReplay, fit, load_trace,
                                 r7, replay, reproduction, reproduction_pass)
from offline_f2_r8_check import R7_SETTINGS, patched_skill


@pytest.fixture(scope="module")
def fit_data():
    traces = [load_trace(label) for label in LABELS]
    profiles, parameters = fit(traces)
    return traces, profiles, parameters


@pytest.fixture(scope="module")
def r8():
    return patched_skill()


def test_r7_reproduces_all_archived_extraction_caps(fit_data):
    traces, profiles, parameters = fit_data
    rows = reproduction(traces, profiles, parameters)
    assert reproduction_pass(rows)
    assert all(row["unload"] == "unloaded" for row in rows.values())
    assert all(row["rmse"]["axial_n"] < .35 for row in rows.values())
    assert all(row["rmse"]["lateral_n"] < .08 for row in rows.values())


@pytest.mark.parametrize("index", range(3), ids=LABELS)
def test_candidate_clears_each_mode_with_bounded_forces(r8, fit_data, index):
    _, profiles, parameters = fit_data
    skill, backend, outcome = replay(r8.VisionEntrySkill, profiles[index], parameters)
    history = np.array(backend.history)
    assert outcome == "clear"
    assert skill.calls[0].termination == "unloaded"
    assert skill.calls[0].params["hold_s"] >= .5
    assert skill.contact_cap_n == r7.CAP_N == 3.
    assert backend.model.plug >= profiles[index].depth_mm + 2.9
    assert not backend.model.wedged
    # The admittance pull settles below the soft load and never reaches the 3 N cap.
    assert history[:, 2].max() <= r8.WITHDRAW_SOFT_LOAD_N
    assert history[:, -1].max() < r8.CAP_N
    assert history[-1, -1] < r8.UNLOAD_AXIAL_N
    rises = np.diff(np.r_[0., history[:, 0]])
    assert rises.max() <= r8.WITHDRAW_FAST_MM_S * DT + 1e-10
    assert np.linalg.norm(backend.xyz[:2]) <= r8.WITHDRAW_XY_TRAVEL_MM
    assert np.linalg.norm(backend.turn) <= r8.WITHDRAW_TURN_TRAVEL_DEG


def test_r7_constants_restore_original_commands(r8, fit_data):
    _, profiles, parameters = fit_data
    with patch.multiple(r8, **R7_SETTINGS):
        for profile in profiles:
            before, plant_before, outcome_before = replay(r7.VisionEntrySkill, profile, parameters)
            after, plant_after, outcome_after = replay(r8.VisionEntrySkill, profile, parameters)
            assert outcome_before == outcome_after
            assert [asdict(call) for call in before.calls] == [asdict(call) for call in after.calls]
            np.testing.assert_array_equal(plant_before.history, plant_after.history)


def test_withdraw_settles_at_target_tension_and_stalls_when_stuck(r8, fit_data):
    """A plug that stops moving loads the gel; the pull slows to zero below the cap and then stalls."""
    _, profiles, parameters = fit_data

    class Stuck(WithdrawReplay):
        def __init__(self):
            super().__init__(profiles[0], parameters)
            self.commands = []
            self.stuck_at = None

        def step(self, delta, turn):
            samples, flag = super().step(delta, turn)
            if self.phase == "withdraw":
                self.commands.append((delta.copy(), turn.copy()))
                if self.stuck_at is None and self.xyz[2] - self.initial[2] >= .07:
                    self.stuck_at = self.xyz[2]
                if self.stuck_at is not None:
                    tension = .8 + AXIAL_STIFFNESS * max(0., self.xyz[2] - self.stuck_at)
                    return [(np.array([0., 0., -tension]), np.zeros(3))], flag
            return samples, flag

    plant = Stuck()
    skill = r8.VisionEntrySkill(plant, None)
    assert skill.unload_withdraw(0.) == "stalled"
    dz = np.array([d[2] for d, _ in plant.commands])
    assert dz.max() <= r8.WITHDRAW_FAST_MM_S * DT + 1e-12
    final_tension = .8 + AXIAL_STIFFNESS * (plant.xyz[2] - plant.stuck_at)
    # r8d follows the filtered tension, so it may overshoot the target slightly but stays below the soft load.
    assert final_tension <= r8.WITHDRAW_SOFT_LOAD_N
    assert skill.peak_sensed_n < r8.CAP_N - .2


@pytest.mark.parametrize("deep, stop, cap", [(False, 2.45, 3.), (True, 4., 5.)])
def test_feed_acceleration_stays_inside_gel_headroom_and_preserves_interlocks(r8, deep, stop, cap):
    plant = type("Clock", (), dict(dt=DT, substeps=1, period_s=.05))()
    skill = r8.VisionEntrySkill(plant, None)
    assert skill.in_hole_command(1.5, np.zeros(2), 0., deep=deep)[0][2] == -DT
    skill._feed_progressing = True
    skill.raw_force[2] = r8.FAST_IN_HOLE_BELOW_N - .001
    delta, _ = skill.in_hole_command(1.5, np.zeros(2), 0., deep=deep)
    assert delta[2] == -2. * DT
    assert skill.raw_force[2] + AXIAL_STIFFNESS * abs(delta[2]) < stop < cap
    skill.raw_force[2] = stop
    assert skill.in_hole_command(1.5, np.zeros(2), 0., deep=deep)[0][2] == 0.
    skill.raw_force[2] = 0.
    skill._feed_progressing = False
    assert skill.in_hole_command(1.5, np.zeros(2), 0., deep=deep)[0][2] == -DT
