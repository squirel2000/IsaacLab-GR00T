"""CPU regressions for contact slide and its measured-signal safety rules."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates.slide_skill import (
    BOTTOM_MM, CAPTURE_BIAS_MM, EntryEvidence, LOADED_SEARCH_S, LOADED_TRAVEL_MM,
    LOCAL_RADIUS_MM, SLIDE_MM_S, STANDOFF_MM, TIME_LIMIT_S, SlideSkill,
    direction_from_reaction,
)
from hdmi_slide_plant import OPENING, SlidePlant
from offline_slide_check import replay_rotation, saved_entry_evidence, smoke_rejection, smoke_replay


def test_entry_preserves_sustained_support_through_gradual_drop_and_reload():
    evidence = EntryEvidence()
    samples = [(0.5, 0.)] * 4 + [(.4, -.04), (.3, -.10), (.17, -.15), (.13, -.17)]
    for i, (force, height) in enumerate(samples):
        assert not evidence.update(.05 * i, force, height)
    assert evidence.candidate
    reference = evidence.loaded
    assert not evidence.update(.4, .24, -.18)
    assert evidence.loaded == reference
    assert not evidence.update(.45, .1, -.19)
    assert evidence.update(.5, .1, -.20)


@pytest.mark.parametrize("samples", [
    [(.5, 0.)] * 4 + [(.1, -.03)] * 5,  # unloading without geometry
    [(.5, 0.)] * 4 + [(.4, -.2)] * 5,   # descent without unloading
    [(.1, -.03 * i) for i in range(12)],  # free air without a support reference
    [(.5, 0.)] * 4 + [(-.6, -.2)] * 5,  # extraction
])
def test_non_entry_does_not_satisfy_both_signals(samples):
    evidence = EntryEvidence()
    assert not any(evidence.update(.05 * i, f, z) for i, (f, z) in enumerate(samples))


def test_entry_reference_expires_and_real_trace_stays_a_candidate():
    evidence = EntryEvidence()
    for i in range(4):
        assert not evidence.update(.05 * i, .5, 0.)
    assert not evidence.update(.25, .1, -.16)
    assert not evidence.update(5., .1, -.40)
    report = saved_entry_evidence()
    assert report["old_drop_mm"] == pytest.approx(.0053)
    assert report["revised_drop_mm"] >= .15
    assert not report["confirmed_on_saved_samples"]


def test_smoke_b_rejects_outside_prior_before_issuing_commands():
    result = smoke_rejection()
    assert result["prior_mm"] == pytest.approx(1.2025892)
    assert result["steps"] == 0


def test_saved_command_replay_matches_partial_depth_rotation_and_extraction_ramp():
    fit = smoke_replay("A", slide_contact=True)
    holdout = smoke_replay("C", slide_contact=True)
    assert fit["last_slide_depth_mm"] == pytest.approx(.226, abs=.06)
    assert fit["plant_legacy_max_low_drop_mm"] < .15
    for replay in (fit, holdout):
        observed, wrench, generated = replay["slide_peaks_deg"]
        assert wrench == pytest.approx(observed, abs=.15)
        assert generated == pytest.approx(observed, abs=.15)
    load = np.array(holdout["relief"])
    assert np.all(np.diff(load[:, 1]) < 0.)
    assert load[-1, 2] == pytest.approx(3., abs=.25)


@pytest.mark.parametrize("target_n", [.5, 1.])
def test_admittance_holds_slide_force_on_rim(target_n):
    plant = SlidePlant(disturbances=True, seed=14)
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, contact_force_n=target_n)
    # Short section of solid top away from the opening.
    direction = np.array([1., 0.])
    target = np.array([-7., 0.])
    touch = skill.tilt_touch(target, direction, 1.25, 0., np.zeros(2))
    assert touch.flag == "contact"
    slide = skill.directed_slide(direction, target, stop_xy=plant.tip_est_mm()[:2] + direction)
    assert slide.flag == "overshoot"
    assert len(slide.trace) >= 39
    assert all(.7 * target_n <= step["f"][2] <= 1.3 * target_n for step in slide.trace)


def test_matched_air_replay_cancels_free_air_lift_and_tilt():
    plant = SlidePlant(rotation_direction=180)
    moves = [([0., 0., .05], [0., .25, 0.])] * 40
    for pos, turn in moves:
        plant.step(pos, turn)
    result = replay_rotation(plant, moves, 180, 0.)
    assert result["raw_rotation_deg"] > .1
    assert result["air_rotation_deg"] == pytest.approx(result["raw_rotation_deg"])
    assert result["net_rotation_deg"] < 1.e-12


def test_wall_reaction_points_back_toward_opening():
    plant = SlidePlant(tilt_deg=8.)
    # Enter part-way, then command past the +x wall with the leading edge engaged.
    for _ in range(40):
        plant.step([0., 0., -.05], [0., 0., 0.])
    for _ in range(65):
        samples, _ = plant.step([.025, 0., 0.], [0., 0., 0.])
    force = samples[-1][0]
    assert force[0] < -.25
    proposal = direction_from_reaction(force, [1., 0.])
    assert proposal is not None
    assert proposal @ np.array([-1., 0.]) > .7
    assert direction_from_reaction([-.2, 0., 1.], [1., 0.]) is None


def test_jam_causes_retreat():
    plant = SlidePlant()
    original_step = plant.step
    jam_z = []

    def step(dpos, drot):
        samples, flag = original_step(dpos, drot)
        if plant._phase == "pivot_insert" and not jam_z:
            # A sustained early obstruction, before any seating depth.
            jam_z.append(plant.tip_est_mm()[2])
        if plant._phase == "pivot_insert":
            samples = [(np.array([0., 0., 3.1]), m) for _, m in samples]
        return samples, flag

    plant.step = step
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm)
    result = skill.pivot_insert()
    assert result.flag == "jam"
    assert skill.retreat(result.flag).flag == "retreated"
    assert plant.tip_est_mm()[2] >= jam_z[0] + .8 - 1e-9


def test_seating_uses_depth_and_force_without_backend_truth():
    plant = SlidePlant(tilt_deg=5., tilt_axis=(0., -1.), disturbances=True, seed=5,
                       slide_contact=True)
    plant.cmd[:] = [0., .4, -.4]  # captured footprint, with the body still tilted
    actual_seat = plant.seated

    def unavailable():
        pytest.fail("slide controller called the privileged seated handover")

    plant.seated = unavailable
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm)
    skill.tilt = plant.rotation
    skill.leading = BOTTOM_MM[:2].mean(axis=0)
    result = skill.pivot_insert()
    assert result.flag == "seat_evidence"
    assert actual_seat()


def test_slip_limit_causes_retreat():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=lambda: .151)
    reports = skill.run((0., 0.), 0.)
    assert [report.flag for report in reports] == ["slip", "retreated"]


def test_search_deadline_reserves_quiet_periods():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm)
    skill.deadline = plant.period_s
    report = skill.directed_slide(np.array([1., 0.]), np.array([1., 0.]))
    assert report.flag == "timeout"
    assert plant.sim_time() <= skill.deadline


def test_verify_does_not_start_without_time_for_both_quiet_periods():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm)
    skill.search_started_s = plant.sim_time() - LOADED_SEARCH_S + plant.period_s
    assert skill.entry_check().flag == "loaded_time_budget"
    assert plant.steps == 0


@pytest.mark.parametrize(("approach_sign", "side"), [(None, 1.), (-1, -1.)])
def test_short_axis_approach_and_touch_clock(approach_sign, side):
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING)
    target = np.array([-.8, .1])
    reports = skill.run(target, 1.5, approach_sign=approach_sign)
    approach = [report for report in reports if report.name == "precontact"]
    offset = skill.tilt.apply(skill.leading)
    body_xy = approach[-1].params["target_xy_mm"]
    assert body_xy[0] + offset[0] == pytest.approx(target[0] + side * (3. + STANDOFF_MM))
    assert body_xy[1] == pytest.approx(target[1] + CAPTURE_BIAS_MM)
    first_slide = next(report for report in reports if report.name == "directed_slide")
    np.testing.assert_allclose(first_slide.params["direction"], [-side, 0.])
    assert skill.deadline - TIME_LIMIT_S > sum(report.duration_s for report in approach)
    assert skill.loaded_travel_mm <= LOADED_TRAVEL_MM + 1e-9
    assert skill.search_ended_s - skill.search_started_s <= LOADED_SEARCH_S + 1e-9


def test_wall_shear_requires_persistence_and_backs_off_before_correction():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING)
    moves = []
    readings = iter(([0., 0., 1.], [-2.5, 0., 1.], [-2.5, 0., 1.], [-2.5, 0., 1.]))
    original = plant.step

    def step(dpos, drot):
        samples, flag = original(dpos, drot)
        moves.append(np.asarray(dpos).copy())
        if plant._phase == "directed_slide":
            force = next(readings, [-2.5, 0., 1.])
            samples = [(np.asarray(force), m) for _, m in samples]
        return samples, flag

    plant.step = step
    report = skill.directed_slide(np.array([1., 0.]), np.array([1., 0.]))
    assert report.flag == "wall_block"
    assert sum(move[0] > 0 for move in moves) == 1
    start = plant.tip_est_mm()
    moves.clear()
    relief = skill.wall_relief()
    assert relief.flag == "wall_relieved"
    first_xy = next(i for i, move in enumerate(moves) if np.linalg.norm(move[:2]) > 0)
    assert sum(move[2] for move in moves[:first_xy]) == pytest.approx(.1)
    assert plant.tip_est_mm()[0] - start[0] == pytest.approx(-.2)


def test_s5_scan_stays_inside_radius_and_loaded_budget():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm, opening_polygon=OPENING)
    direction = np.array([1., 0.])
    touch = skill.tilt_touch(np.array([-7., 0.]), direction, .3, 0., np.zeros(2))
    assert touch.flag == "contact"
    origin = plant.tip_est_mm()[:2]
    skill.search_started_s = plant.sim_time()
    report = skill.local_contact_search(origin, [origin + [0., 1.4]])
    assert report.flag == "loaded_travel_budget"
    xy = np.array([step["tip"][:2] for step in report.trace])
    assert np.linalg.norm(xy - origin, axis=1).max() <= LOCAL_RADIUS_MM + .0001
    assert np.linalg.norm(np.diff(xy, axis=0), axis=1).max() <= SLIDE_MM_S * plant.period_s + .0002


def test_relief_stops_lifting_under_tension_and_reverses_at_low_load():
    plant = SlidePlant()
    skill = SlideSkill(plant, slip_estimate_mm=plant.measured_slip_mm)
    skill.search_direction = np.array([1., 0.])
    skill.wall_direction = np.array([0., 1.])
    initial_z = plant.cmd[2]
    moves = []
    advance = plant.step

    def step(dpos, turn):
        tension = -32. * max(0., plant.cmd[2] - initial_z)
        moves.append((np.asarray(dpos).copy(), tension))
        samples, flag = advance(dpos, turn)
        tension = -32. * max(0., plant.cmd[2] - initial_z)
        return [(np.array([0., 0., tension]), m) for _, m in samples], flag

    plant.step = step
    assert skill.wall_relief().flag == "wall_relieved"
    assert max(move[2] for move, _ in moves) <= .02
    assert any(tension < -.5 for _, tension in moves)
    assert all(move[2] <= 0. for move, tension in moves if tension < -.5)
    assert all(abs(tension) <= .5 for move, tension in moves if move[0] != 0.)
    assert plant.cmd[0] == pytest.approx(-.2)
    assert plant.cmd[1] == pytest.approx(0.)
