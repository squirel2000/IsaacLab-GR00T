from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_lab_backend import LabBackend, VisionEntryGuard, VisionSafetyStop
from hdmi_gates.vision_entry_skill import FIT_LIMITS, Observation, VisionEntrySkill, ZERO


class Fixture:
    dt = 1 / 120
    substeps = 6
    period_s = .05

    def __init__(self, load=None):
        self.clock = 0
        self.tip = np.array([0., 0., .2])
        self.commands = []
        self.load = load or (lambda tip: ZERO)
        self.returns = 0
        self.tares = []

    def set_phase(self, phase):
        self.phase = phase

    def step(self, delta, turn):
        self.clock += self.substeps
        self.commands.append((self.phase, delta.copy(), turn.copy()))
        self.tip += delta
        return [(self.load(self.tip), ZERO)] * self.substeps, None

    def sim_time(self):
        return self.clock * self.dt

    def tip_est_mm(self):
        return self.tip.copy()

    def return_to_observation(self, skill):
        self.returns += 1
        return True

    def rezero_bias(self, steps, *, settle_steps):
        self.tares.append((self.tip.copy(), steps, settle_steps))


def observation(x=0., yaw=0., height=6., head_gap=0., **residuals):
    return Observation(np.array([x, 0., yaw, height]), head_gap,
                       dict(dict.fromkeys(FIT_LIMITS, 0.), **residuals), np.zeros(3))


@pytest.mark.parametrize("phase,load,external,flag", [
    ("observation_rise", 4., 0., None),
    ("observation_rise", 16., 0., None),
    ("observation_rise", 61., 0., "free_air_cap"),
    ("approach", 4., 0., None),
    ("pre_descent_hold", 4., 0., None),
    ("pre_descent_hold", 61., 0., "free_air_cap"),
    ("pre_descent_hold", 4., 2.1, "external_contact"),
    ("vertical_entry", 3.2, 0., "cap"),
    ("retry_lift", 3.2, 0., "cap"),
    ("observation_transfer", 0., 2.1, "external_contact"),
])
def test_lab_vision_cap_uses_phase_and_tared_force(phase, load, external, flag):
    class FakeLabBackend(LabBackend):
        def __init__(self):
            self._torch = np
            self.dt = 1 / 120
            self.period_s = self.dt * self.substeps
            self.q = self.p = ZERO
            self.R = np.eye(3)
            self.phase = "fh"
            self.task = SimpleNamespace(plan_success=True, _step=lambda _: None)
            self.robot = SimpleNamespace(set_arm=lambda *_, **__: None)
            self.frame_pose = object()
            self.cap_n = 3.
            self.bias = (np.array([0., 0., -2.25]), ZERO)
            self.load = self.bias[0] - np.array([0., 0., load])
            self._force = lambda: (0., np.linalg.norm(self.load))
            self._seated = lambda: False
            self.pad_squeeze_n = (210., 211.)
            self.vision_guard = VisionEntryGuard(lambda: external, lambda _: None)

        def _sensed_raw(self):
            return self.load, ZERO

        def _commit(self, q):
            self.q = q

    plant = FakeLabBackend()
    ctl = VisionEntrySkill(plant, None)
    if flag == "external_contact":
        with pytest.raises(VisionSafetyStop):
            ctl.step(phase)
    else:
        assert ctl.step(phase) == (flag is not None)
        assert ctl.last_flag == flag
        assert ctl.peak_sensed_n == pytest.approx(load)


def test_run_tares_at_one_mm_before_descent(monkeypatch):
    plant = Fixture(lambda _: np.array([4., 0., 0.]))
    plant.tip[2] = 6.
    plant.vision_guard = VisionEntryGuard(lambda: 0., lambda _: None)
    plant.motion_target = lambda delta, _: plant.tip + delta
    plant.remaining_motion = lambda target: (target - plant.tip, ZERO)
    advance = plant.step

    def step(delta, turn):
        start_height = plant.tip[2]
        samples, _ = advance(delta, turn)
        if plant.phase == "approach" and start_height <= 2. + 1e-9:
            assert abs(delta[2]) <= 2. * plant.period_s
        return samples, plant.vision_guard.check(plant.phase, 4., (200., 204.), 3.)

    monkeypatch.setattr(plant, "step", step)
    ctl = VisionEntrySkill(plant, lambda *_: observation())

    def descend(rim_z):
        [(tip, samples, settle_ticks)] = plant.tares
        assert tip[2] - rim_z == pytest.approx(1.)
        assert samples == 12
        assert settle_ticks * plant.dt >= .5
        assert plant.phase == "pre_descent_hold"
        np.testing.assert_allclose(ctl.raw_force, ZERO)
        assert ctl.step("vertical_entry")
        assert ctl.last_flag == "cap"
        return "cap"

    monkeypatch.setattr(ctl, "descend", descend)
    assert ctl.run() == "cap"


@pytest.mark.parametrize("loads,retry", [([4.], False), ([61.], True), ([1.] * 30 + [61.], False)])
def test_free_air_retry_requires_sanity_trip_and_high_p95(monkeypatch, loads, retry):
    plant = Fixture()
    plant.tip[2] = 6.
    stats = []
    plant.vision_guard = VisionEntryGuard(lambda: 0., stats.append)
    plant.motion_target = lambda delta, _: plant.tip + delta
    plant.remaining_motion = lambda target: (target - plant.tip, ZERO)
    ctl = VisionEntrySkill(plant, None)
    accelerations = []
    delta = np.array([4., 0., 0.])

    def profile(phase, movement, _turn, _speed, acceleration):
        accelerations.append(acceleration)
        plant.phase = phase
        for load in loads if len(accelerations) == 1 else [2.]:
            ctl.last_flag = plant.vision_guard.check(phase, load, (210., 211.), 3.)
        plant.tip += movement / 2. if ctl.last_flag else movement
        return ctl.last_flag is None

    monkeypatch.setattr(ctl, "_move_profile", profile)
    finished = retry or max(loads) <= VisionEntryGuard.FREE_AIR_SANITY_N
    assert ctl.move("observation_transfer", delta) == finished
    assert accelerations == ([35., 17.5] if retry else [35.])
    assert stats[0]["net_load_n"] == np.percentile(loads, [50, 95, 100]).tolist()
    assert stats[0]["left_squeeze_n"] == [210.] * 3
    assert stats[0]["right_squeeze_n"] == [211.] * 3
    np.testing.assert_allclose(plant.tip, [4. if finished else 2., 0., 6.])


def test_rezero_bias_excludes_pickup_settle_samples():
    plant = LabBackend.__new__(LabBackend)
    plant._torch = np
    plant.q = ZERO
    plant.robot = SimpleNamespace(set_arm=lambda *_, **__: None)
    loads = iter((9., 7., 2., 2.5))
    plant.task = SimpleNamespace(_step=lambda _: setattr(plant, "load", next(loads)))
    plant._sensed_raw = lambda: (np.array([0., 0., plant.load]), ZERO)

    plant.rezero_bias(steps=2, settle_steps=2)

    np.testing.assert_array_equal(plant.bias[0], [0., 0., 2.25])
    np.testing.assert_array_equal(plant.bias[1], ZERO)


@pytest.mark.parametrize("bad", [
    observation(head_gap=2.001), observation(plug_p90_px=3.01),
    observation(opening_p90_px=np.nan), None,
])
def test_bad_frame_breaks_consecutive_pair(bad):
    fixture = Fixture()
    ctl = VisionEntrySkill(fixture, None)
    assert ctl.observe([observation(), bad, observation()].__getitem__) is None
    assert ctl.calls[-1].params["frames"] == 3
    assert ctl.observe([bad, observation(), observation()].__getitem__) is not None


@pytest.mark.parametrize("outlier", [observation(.201), observation(yaw=.801), observation(height=6.201)])
def test_reobserve_on_frame_disagreement(outlier):
    ctl = VisionEntrySkill(Fixture(), None)
    assert ctl.observe([outlier, observation(), observation()].__getitem__) is not None
    assert ctl.calls[-1].params["rejected"] == "need_pair,frame_disagreement"
    assert ctl.calls[-1].as_dict(False)["params"]["frames"] == 3


def test_wrapped_yaw_and_closer_single_frame_guard():
    ctl = VisionEntrySkill(Fixture(), None)
    assert ctl.observe(lambda _: observation(yaw=-179.9), observation(yaw=179.9)) is not None
    assert ctl.observe(lambda _: observation(x=.25), observation()) is None


def test_lateral_admittance_reduces_chamfer_load_during_vertical_descent():
    # One-sided tapered surface: deeper feed shifts the contact normal's
    # lateral equilibrium. The controller follows the environment reaction.
    def chamfer(tip):
        edge_x = .05 + .10 * tip[2]
        return np.array([-24 * max(0., tip[0] - edge_x), 0., .35])

    plant = Fixture(chamfer)
    plant.tip[0] = .10
    ctl = VisionEntrySkill(plant, None)
    initial = abs(chamfer(plant.tip)[0])
    ctl.step("sample")
    for _ in range(12):
        dz = ctl.admittance(plant.tip[2])
        assert np.linalg.norm(dz) <= .25 * plant.period_s + 1e-12
        assert dz[2] < 0 and dz[0] <= 0
        assert not ctl.step("vertical_entry", dz)
    assert abs(chamfer(plant.tip)[0]) < .1 * initial
    assert all(np.array_equal(turn, ZERO) for _, _, turn in plant.commands)


def test_v4_lifts_at_fixed_xy_and_reobserves_once(monkeypatch):
    plant = Fixture(lambda tip: np.array([.6, 0., .4]) if tip[2] < .25 else ZERO)
    ctl = VisionEntrySkill(plant, lambda *_: observation())
    monkeypatch.setattr(ctl, "approach", lambda _: True)

    def blocked(_, **kw):
        plant.tip[2] = .2
        ctl.step("contact")
        return "rim_block"

    monkeypatch.setattr(ctl, "descend", blocked)
    assert ctl.run() == "rim_block"
    assert all(np.array_equal(delta[:2], ZERO[:2]) for _, delta, _ in plant.commands)
    assert [r.termination for r in ctl.calls if r.name == "retry"] == ["reobserve"]
    lifts = [r for r in ctl.calls if r.name == "retry_lift"]
    assert len(lifts) == 1 and lifts[0].params["requested_lift_mm"] == 2.
    assert plant.returns == 1
    assert ctl.calls[-1].name == "l1_retreat"


def test_extraction_stops_lift():
    plant = Fixture(lambda tip: np.array([0., 0., -.6]))
    ctl = VisionEntrySkill(plant, None)
    ctl.step("sample")
    assert ctl.retreat("retry_lift", 2.) == "extraction"
    assert plant.commands[-1][1][2] <= 0


def test_r6_drop_and_s7_seating_without_backend_truth():
    def axial(tip):
        z = tip[2]
        # Support decays over 0.18 mm before the free insertion interval.
        f = np.clip(.30 * (z + .08) / .18, 0., .30) if z > -.1 else max(0., 40 * (-9.88 - z))
        return np.array([0., 0., f])

    plant = Fixture(axial)
    plant.tip[2] = .30
    ctl = VisionEntrySkill(plant, None)
    assert ctl.descend(0.) == "seated"
    assert (ctl.calls[0].name, ctl.calls[0].termination) == ("r6", "entry")
    assert ctl.calls[0].params["drop_mm"] >= .15
    assert ctl.calls[-1].name == "seat_check"
    assert all(np.array_equal(turn, ZERO) for _, _, turn in plant.commands)



def test_aligned_entry_needs_three_complete_low_load_periods():
    plant = Fixture(lambda tip: np.array([0., 0., .04]))
    ctl = VisionEntrySkill(plant, None)
    assert ctl.descend(0.) == "seat_unconfirmed"
    entry = ctl.calls[0]
    assert (entry.name, entry.termination) == ("free_descent", "entry")
    assert entry.params["height_mm"] <= -.30
    crossing = np.where(np.cumsum([delta[2] for _, delta, _ in plant.commands]) + .2 <= -.30)[0][0]
    insert = next(i for i, (phase, _, _) in enumerate(plant.commands) if phase == "insert")
    # Allow one tick for the float rounding of the -0.30 mm boundary (r8 enters at 0.5 mm/s at low load).
    assert insert - crossing >= 3 * plant.substeps - 1


@pytest.mark.parametrize("stalled", [False, True])
def test_free_descent_does_not_accept_above_rim_or_rim_support(stalled):
    if stalled:
        plant = Fixture(lambda tip: np.array([0., 0., max(0., -40. * tip[2])]))
        rim_z = 0.
    else:
        plant = Fixture()
        rim_z = -30.
    ctl = VisionEntrySkill(plant, None)
    assert ctl.descend(rim_z) == ("rim_block" if stalled else "timeout")
    assert all(call.termination != "entry" for call in ctl.calls)


def test_single_tick_insert_interlock_limits_rigid_support():
    # Below the mouth, a fixed shank stop loads the combined 46 N/mm
    # gel and barrier slopes. Record raw load and the next issued motion.
    readings = []
    commands = []
    plant = Fixture(lambda tip: np.array([0., 0., max(0., 46. * (-4. - tip[2]))]))
    advance = plant.step

    def step(delta, turn):
        commands.append((plant.substeps, delta.copy()))
        samples, flag = advance(delta, turn)
        readings.append(np.linalg.norm(samples[-1][0]))
        return samples, flag

    plant.step = step
    ctl = VisionEntrySkill(plant, None)
    assert ctl.descend(0.) == "jam"
    assert ctl.calls[0].name == "free_descent"
    # At 4 mm the shank can still load the rim.
    from hdmi_gates.vision_entry_skill import CAP_N, FAST_IN_HOLE_SPEED_MM_S, IN_HOLE_SPEED_MM_S, SHANK_FEED_STOP_N
    assert 2. < max(readings) < CAP_N
    assert plant.substeps == 6
    assert all(substeps == 1 for substeps, _ in commands)
    # r8 may feed at FAST_IN_HOLE_SPEED_MM_S while the raw load is low; the interlock below still holds.
    feed = max(IN_HOLE_SPEED_MM_S, FAST_IN_HOLE_SPEED_MM_S)
    assert all(np.linalg.norm(delta) <= feed * plant.dt + 1e-12 for _, delta in commands)
    assert all(np.linalg.norm(delta) == 0. for force, (_, delta) in zip(readings, commands[1:])
               if force > SHANK_FEED_STOP_N)



@pytest.mark.parametrize("tilt_deg", [6., 8., 10.])
def test_mouth_plant_shank_jam_stays_under_hard_cap(tilt_deg):
    from hdmi_slide_plant import SlidePlant

    plant = SlidePlant(tilt_deg=tilt_deg, slide_contact=True, mouth_entry=True)
    plant.cmd[:] = [.08, .4, .5]
    ctl = VisionEntrySkill(plant, None)
    assert ctl.descend(0.) in ("jam", "seated", "seat_unconfirmed", "timeout")
    assert ctl.calls[0].name == "free_descent"
    assert plant.cmd[2] < -1.3
    assert 1. < plant.peak_contact_by_phase["insert"] < 5.


def test_in_hole_admittance_clears_fixed_xy_shank_bind():
    from hdmi_slide_plant import SlidePlant

    class FixedXY(VisionEntrySkill):
        def in_hole_command(self, target, lateral, pivot, *, deep):
            delta, _ = super().in_hole_command(target, lateral, pivot, deep=deep)
            return np.r_[0., 0., delta[2]], ZERO

    # The native plant binds with the observed bias and a deliberately
    # larger tilt than the smoke, because its tip has more wall clearance.
    for skill_type, expected in ((FixedXY, "jam"), (VisionEntrySkill, "seated")):
        plant = SlidePlant(tilt_deg=6., slide_contact=True, mouth_entry=True)
        plant.cmd[:] = [.09, .4, .5]
        skill = skill_type(plant, None)
        assert skill.descend(0.) == expected
        min_tip_depth = -(plant._physical_z + plant.rotation.apply(plant.perimeter)[:, 2].max())
        assert (min_tip_depth >= 9.26) == (expected == "seated")
        if expected == "seated":
            assert plant.peak_rim_force <= 3.


def test_in_hole_wrench_commands_relief_without_axial_retreat():
    skill = VisionEntrySkill(Fixture(), None)
    skill.force = np.array([1., 0., 3.5])
    skill.moment = np.array([-10., 4., 20.])
    delta, turn = skill.in_hole_command(1.5, np.zeros(2), 0., deep=True)
    assert delta[0] > 0. and delta[2] == 0.
    assert turn[0] < 0. < turn[1] and turn[2] == 0.
    _, last_turn = skill.in_hole_command(1.5, np.zeros(2), 2.999, deep=True)
    assert np.linalg.norm(last_turn) == pytest.approx(.001)
    _, no_turn = skill.in_hole_command(1.5, np.zeros(2), 3., deep=True)
    np.testing.assert_array_equal(no_turn, ZERO)


def test_approach_uses_only_the_fitted_yaw():
    plant = Fixture()
    skill = VisionEntrySkill(plant, None)
    obs = observation(yaw=.6)
    obs.rotation_delta = np.array([2.3, -.4, -.6])
    assert skill.approach(obs)
    turns = [turn for phase, _, turn in plant.commands if phase == "align_above"]
    np.testing.assert_allclose(np.sum(turns, axis=0), [0., 0., -.6])


@pytest.mark.parametrize("stop_depth,expected", [(9.10, "seated"), (8.70, "jam")])
def test_s7_distinguishes_supported_floor_and_shallow_jam(stop_depth, expected):
    def load(tip):
        return np.array([0., 0., 4.04 if -tip[2] >= stop_depth else 0.])

    plant = Fixture(load)
    skill = VisionEntrySkill(plant, None)
    assert skill.descend(0.) == expected
    assert all(delta[2] <= 0. for phase, delta, _ in plant.commands if phase == "insert")
    if expected == "seated":
        assert skill.calls[-1].params["floor_stall"]


@pytest.mark.parametrize("pull_n,expected", [(0., "clear"), (3.1, "cap")])
def test_seated_unload_hold_and_straight_withdraw(pull_n, expected):
    def load(tip):
        if plant.phase == "withdraw":
            return np.array([0., 0., -pull_n])
        return np.array([0., 0., 40. * max(0., -9.3 - tip[2])])

    plant = Fixture(load)
    plant.tip[:] = [.4, -.2, -9.39]
    skill = VisionEntrySkill(plant, None)
    skill.raw_force = skill.force = np.array([0., 0., 3.6])
    assert skill.unload_withdraw(0.) == expected
    commands = plant.commands
    i = next(i for i, (phase, _, _) in enumerate(commands) if phase == "withdraw")
    ticks = round(.5 / plant.dt)
    assert all(phase == "unload" and not delta.any() for phase, delta, _ in commands[i-ticks:i])
    assert all(not delta[:2].any() and not turn.any() for _, delta, turn in commands)
    if expected == "cap":
        assert len(commands) == i + 1
    else:
        assert plant.tip[2] == pytest.approx(3.)
        assert all(phase == "withdraw_hold" for phase, _, _ in commands[-ticks:])


def test_unload_detects_tension_without_issuing_withdrawal():
    plant = Fixture()
    plant.tip[2] = -9.3
    skill = VisionEntrySkill(plant, None)
    skill.raw_force = np.array([0., 0., -.16])
    assert skill.unload_withdraw(0.) == "tension"
    assert plant.commands == []


def test_diagnostic_log_keeps_cpu_plant_commands_bit_identical(tmp_path):
    from hdmi_gates.fh_diag_log import DiagnosticLog, readout_sample

    class ContactPlant(Fixture):
        def __init__(self, diagnostics_enabled):
            super().__init__(self.contact_load)
            self.diagnostics = DiagnosticLog(self.snapshot) if diagnostics_enabled else None

        def contact_load(self, tip):
            if self.phase == "withdraw":
                return np.array([.25, .5, -3.1])
            return np.array([0., 0., 40. * max(0., -9.5 - tip[2])])

        def snapshot(self, backend, q, sensed):
            commanded = np.r_[q, np.zeros(4)]
            measured = commanded + .01  # A test plant with tracking error.
            force = np.stack((sensed[0], -sensed[0]))
            torque = np.array([[1., 2., 3.], [4., 5., 6.]])
            tare = np.ones((2, 3))
            return dict(tick=self.clock, phase=self.phase, joint_target_rad=commanded,
                        tared_wrench=np.ravel(sensed), socket_force_world_N=np.full(3, 1.e6),
                        **readout_sample(measured, q / 1000, force + tare, torque + tare, tare, tare))

        def step(self, delta, turn):
            samples, flag = super().step(delta, turn)
            if self.diagnostics is not None:
                for sensed in samples:
                    self.diagnostics.capture(self, self.tip, sensed=sensed)
            return samples, flag

    plants = [ContactPlant(enabled) for enabled in (False, True)]
    for plant in plants:
        skill = VisionEntrySkill(plant, None)
        assert not skill.step("pre_descent_hold")
        assert skill.descend(0.) == "seated"
        assert skill.unload_withdraw(0.) == "cap"
    baseline, logged = plants
    assert [phase for phase, *_ in logged.commands] == [phase for phase, *_ in baseline.commands]
    assert np.array([c[1:] for c in logged.commands]).tobytes() == np.array(
        [c[1:] for c in baseline.commands]).tobytes()

    archive = tmp_path / "diagnostic.npz"
    logged.diagnostics.save(
        archive, lambda targets: (targets, targets[:, :3] / 1000),
        travel_reference=dict(travel_reference_tick=0, travel_start_q_rad=np.zeros(7),
                              travel_gripper_start_base_m=np.array([0., 0., .0002]),
                              travel_proprio_axis=np.array([0., 0., 1.]),
                              travel_command_axis_base=np.array([0., 0., 1.])))
    with np.load(archive, allow_pickle=False) as trace:
        phases = trace["phase_names"][trace["phase"]]
        assert list(phases[:6]) == ["pre_descent_hold"] * 6
        assert phases[-1] == "withdraw"
        assert trace["filtered_input_force_N"][-1, 2] < .15
        assert trace["filtered_wrench"][-1, 2] < 0.
        unload = phases == "unload"
        assert (trace["unload_reset"][unload] & 1).any()
        assert trace["unload_held"][unload][-1] == 60
        np.testing.assert_allclose(trace["q"] - trace["joint_target_rad"], .01)
        np.testing.assert_allclose(trace["sensor_proprio_travel_mm"],
                                   .2 - trace["joint_target_rad"][:, 2])
        np.testing.assert_allclose(trace["sensor_commanded_travel_mm"],
                                   -trace["joint_target_rad"][:, 2])
        np.testing.assert_allclose(trace["pad_wrench_tared_world_N_Nm"][-1],
                                   [[.25, .5, -3.1, 1, 2, 3], [-.25, -.5, 3.1, 4, 5, 6]])


def test_lifted_replay_preserves_holds_and_offsets():
    from hdmi_gates.fh_motion_replay import check_clearance, replay_commands, rotation_residuals

    class FakeBackend:
        def __init__(self):
            self.steps = []

        def advance(self, target, ticks, phase):
            check_clearance(target[2] * 1000., 0.)
            self.steps.extend((target.copy(), phase) for _ in range(ticks))

    a = [.001, .002, .003, 1., 0., 0., 0.]
    b = [.001, .002, -.010, 1., 0., 0., 0.]
    commands = [
        dict(step=71, steps=2, phase="approach", hand_end_m_wxyz=a),
        dict(step=73, steps=1, phase="insert", hand_end_m_wxyz=b),
        dict(step=74, steps=3, phase="hold", hand_end_m_wxyz=b),
    ]
    fake = FakeBackend()
    assert replay_commands(dict(commands=commands), [0., 0., 1.], fake.advance) == 6
    assert [phase for _, phase in fake.steps] == ["approach"] * 2 + ["insert"] + ["hold"] * 3
    np.testing.assert_allclose(fake.steps[2][0], [.001, .002, .006, 1., 0., 0., 0.])
    with pytest.raises(ValueError, match="invalid segment"):
        replay_commands(dict(commands=commands[::2]), [0., 0., 1.], fake.advance)
    with pytest.raises(ValueError, match="clearance"):
        check_clearance(1.99, 0.)
    with pytest.raises(ValueError, match="external plug contact"):
        check_clearance(3., 1e-6)

    air = [[0, 0, 10], [0, 0, 11], [0, 0, 12]]
    run = [[0, 0, 20], [0, 0, 21.6], [0, 0, 22.1]]
    assert rotation_residuals(run, air, [False, True, False]) == pytest.approx((.1, .6))
