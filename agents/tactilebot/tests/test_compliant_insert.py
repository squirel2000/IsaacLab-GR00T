"""CPU checks of the S1(d) continuous compliant insertion law; no Isaac imports.

Closed-loop tests run the real Controller (filter per sim step, command per
update) against simple linear contact models: axial gel+contact spring with a
free-air gap and wall friction, lateral wall springs with the clearance inside
the IPC barrier distance d_hat, and a rotational spring.
"""
import ast
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hdmi_gates'))
import compliant_insert as CI
from skill_policy import rotation

G = CI.Gains()
K_GEL_AX, K_GEL_LAT = 40., 24.  # N/mm, the estimated grasp stiffnesses


def run(c, sense, n, shear=None):
    """sense(state) -> (f_env_hole, m_env_hole); returns per-update commands."""
    out = []
    for _ in range(n):
        f, m = sense()
        for _ in range(G.substeps):
            c.observe(f, m)
        out.append(c.command(shear))
        yield out[-1]


# ---------------------------------------------------------------- gains / derivation
def test_gains_follow_loop_gain_derivation():
    T = G.period_s
    assert T == pytest.approx(.05) and G.dt == pytest.approx(1 / 120)
    assert CI.K_AX_N_PER_MM * G.kp_f * T == pytest.approx(.3)
    assert CI.K_LAT_N_PER_MM * G.k_f * T == pytest.approx(.3)
    assert CI.K_ROT_NMM_PER_DEG * G.k_m * T == pytest.approx(.3)
    assert G.f_ref_n == 3. and G.v_max_mm_s == 1.


def test_discrete_stability_margin():
    assert CI.stability_margin() < .7
    assert CI.stability_margin(stiffness_scale=3.) < .5
    assert CI.stability_margin(stiffness_scale=9.) < 1. < CI.stability_margin(stiffness_scale=10.)


# ---------------------------------------------------------------- saturation / clips
def test_smooth_saturation_is_continuous_and_bounded():
    xs = np.linspace(-5, 5, 2001)
    ys = np.array([CI.smooth_sat([x], 1.)[0] for x in xs])
    assert np.all(np.abs(ys) < 1.) and np.all(np.diff(ys) > 0)
    assert CI.smooth_sat([.01], 1.)[0] == pytest.approx(.01, rel=1e-3)
    v = CI.smooth_sat([3., 4.], 1.)
    assert np.allclose(v / np.linalg.norm(v), [.6, .8])


def test_total_safety_clips():
    cum = np.zeros(2)
    for _ in range(2000):
        cum += CI.total_clip([.01, .005], cum, .3)
    assert np.linalg.norm(cum) == pytest.approx(.3)
    assert np.allclose(CI.total_clip([.01, 0.], cum, .3), 0.)
    assert np.linalg.norm(cum + CI.total_clip([-.01, 0.], cum, .3)) < .3


def test_deadband_zero_inside_continuous_and_monotone_outside():
    w = .05
    for e in ([0., 0.], [.03, -.04], [.05, 0.]):
        assert np.allclose(CI.deadband(e, w), 0.)
    xs = np.linspace(0., .5, 5001)
    ys = np.array([np.linalg.norm(CI.deadband([x * .6, x * .8], w)) for x in xs])
    assert np.max(np.abs(np.diff(ys))) <= (xs[1] - xs[0]) + 1e-12  # 1-Lipschitz: continuous, edge included
    out = xs > w
    assert np.all(np.diff(ys[out]) > 0) and np.allclose(ys[out], xs[out] - w)
    v = CI.deadband([.3, .4], w)
    assert np.allclose(v / np.linalg.norm(v), [.6, .8])  # direction preserved
    edge = CI.deadband([w + 1e-9, 0.], w)
    assert 0 < edge[0] < 2e-9


def test_noise_inside_deadband_causes_no_motion():
    rng = np.random.default_rng(0)
    c = CI.Controller()
    for _ in range(200):  # 3 sigma of the in-contact fluctuation is 0.066 N; use sigma 0.01 N / 0.15 N*mm
        for _ in range(G.substeps):
            c.observe(np.r_[rng.normal(0, .01, 2), 3.], np.r_[rng.normal(0, .15, 2), 0.])
        cmd = c.command()
    assert np.allclose(c.cum_xy, 0.) and np.allclose(c.cum_rv, 0.)
    assert cmd['lat_deadband_fraction'] == 1. and cmd['mom_deadband_fraction'] == 1.


@pytest.mark.parametrize('k_lat', [24., 72.])
def test_lateral_loop_converges_into_deadband_without_limit_cycle(k_lat):
    x = {'v': .2 / k_lat}  # starts at 0.2 N
    c, fs = CI.Controller(), []
    for cmd in run(c, lambda: ([-k_lat * x['v'], 0., 3.], np.zeros(3)), 300):
        x['v'] += cmd['d_lateral_mm'][0]
        fs.append(k_lat * x['v'])
    fs = np.array(fs)
    assert G.lat_deadband_n * .5 <= fs[-1] <= G.lat_deadband_n + 1e-6  # stops at the tolerance, not at 0
    assert np.all(fs > 0)  # never crosses zero: no sign error
    assert np.ptp(fs[-150:]) < 1e-6 and np.all(np.diff(fs[-150:]) <= 0)  # settled, no limit cycle
    assert 0 <= cmd['lat_deadband_fraction'] <= 1


def test_rates_never_exceed_limits():
    c = CI.Controller()
    for cmd in run(c, lambda: ([50., 50., 50.], [500., 500., 0.]), 40):
        assert abs(cmd['v_axial_mm_s']) < G.v_max_mm_s
        assert np.linalg.norm(cmd['d_lateral_mm']) < G.v_lat_max_mm_s * G.period_s + 1e-12
        assert np.linalg.norm(cmd['d_rotvec_deg']) < cmd["angular_rate_cap_deg_s"] * G.period_s + 1e-12
    assert np.linalg.norm(c.cum_rv) <= G.rot_total_cap_deg and np.linalg.norm(c.cum_xy) <= G.lat_total_cap_mm


# ---------------------------------------------------------------- signs
def test_signs():
    c = CI.Controller()
    cmd = next(run(c, lambda: ([.4, 0., 0.], [0., 0., 0.]), 1))
    assert cmd['d_lateral_mm'][0] > 0  # +x wall push on the plug -> move +x (plug pushes wall -x)
    assert cmd['d_axial_into_mm'] > 0  # F_ax 0 < F_ref: feed
    c = CI.Controller()
    cmd = next(run(c, lambda: ([0., 0., 6.], [0., -3., 0.]), 1))
    assert cmd['d_axial_into_mm'] < 0  # above F_ref: retreat smoothly
    assert cmd['d_rotvec_deg'][1] < 0  # rotate with the environment moment


def test_axial_output_is_continuous_in_force():
    fs = np.linspace(0., 8., 401)
    vs = []
    for f in fs:
        pi = CI.AxialPI(G)
        vs.append(pi.update(f)[0])
    vs = np.array(vs)
    assert np.all(np.diff(vs) < 0) and np.max(np.abs(np.diff(vs))) < .01
    assert vs[np.argmin(np.abs(fs - 3.))] == pytest.approx(0., abs=1e-12)


# ---------------------------------------------------------------- closed loops on linear contact models
class Axial:
    """Arm z (into hole, mm) -> plug through the gel spring; contact at z_c, optional sliding friction.

    The plug slides deeper whenever the gel force exceeds f_slide, until the floor.
    """

    def __init__(self, z_arm=0., z_contact=0., floor=np.inf, f_slide=np.inf, k_contact=400.):
        self.z, self.plug, self.floor, self.f_slide = z_arm, z_contact, floor, f_slide
        self.k = K_GEL_AX * k_contact / (K_GEL_AX + k_contact)  # series gel/contact

    def force(self):
        f = self.k * max(0., self.z - self.plug)
        if f > self.f_slide and self.plug < self.floor:
            self.plug = min(self.floor, self.z - self.f_slide / self.k)
            f = self.k * max(0., self.z - self.plug)
        return f


def axial_loop(model, n):
    c = CI.Controller(replace(G, force_schedule="constant"))
    forces = []
    for cmd in run(c, lambda: ([0., 0., model.force()], np.zeros(3)), n):
        model.z += cmd['d_axial_into_mm']
        forces.append(model.force())
    return np.array(forces), c


def test_axial_tracks_reference_without_oscillation_from_contact():
    m = Axial(z_arm=1. / 36.36, z_contact=0.)  # starts at the 1 N contact stop
    f, _ = axial_loop(m, 200)
    assert abs(f[-1] - G.f_ref_n) < .01
    assert f.max() < G.f_ref_n * 1.05  # no overshoot beyond 5 %
    settled = np.argmax(np.abs(f - G.f_ref_n) < .05 * G.f_ref_n)
    assert settled < 40  # < 2 s
    assert np.sum(np.diff(np.sign(np.diff(f[:settled + 5]))) != 0) <= 1  # no ringing


def test_axial_from_free_air_gap():
    m = Axial(z_arm=0., z_contact=.2)  # 0.2 mm gap: feeds at <= 1 mm/s, then regulates
    f, c = axial_loop(m, 300)
    assert abs(f[-1] - G.f_ref_n) < .02 and f.max() < G.f_ref_n * 1.2
    assert abs(c.axial.integral) * G.ki_f <= G.v_int_max_mm_s + 1e-12  # anti-windup bound


def test_axial_inserts_through_friction_and_regulates_on_floor():
    m = Axial(z_arm=1. / 36.36, z_contact=0., floor=9., f_slide=2.5)  # wall friction below F_ref
    f, _ = axial_loop(m, 1500)
    assert m.plug == pytest.approx(9.)  # reached the floor by continuous feed
    assert abs(f[-1] - G.f_ref_n) < .02 and f.max() < 5.  # never a stiff push (stiff mode: 35-40 N)


def solve_plug(x_arm, k_wall, c, d_hat, k_gel=K_GEL_LAT):
    """Quasi-static plug x between two barrier walls, held by the gel spring at the arm position."""
    def wall(x):  # env force on the plug, +x pushes toward +x
        return k_wall * (max(0., d_hat - (c + x)) - max(0., d_hat - (c - x)))
    lo, hi = -c - d_hat, c + d_hat
    for _ in range(80):
        mid = .5 * (lo + hi)
        if k_gel * (x_arm - mid) + wall(mid) > 0:
            lo = mid
        else:
            hi = mid
    return .5 * (lo + hi), wall(.5 * (lo + hi))


@pytest.mark.parametrize('k_wall', [20., 200.])
def test_lateral_walls_inside_dhat_force_goes_to_zero(k_wall):
    clearance, d_hat = .36, .5  # S1(c): left-wall clearance 0.356 mm < d_hat 0.5 mm
    state = {'x': .08}  # arm offset 0.08 mm toward +x: the +x barrier is compressed more
    c = CI.Controller()
    forces = []

    def sense():
        _, f = solve_plug(state['x'], k_wall, clearance, d_hat)
        return [f, 0., 2.], np.zeros(3)
    for cmd in run(c, sense, 300):
        state['x'] += cmd['d_lateral_mm'][0]
        forces.append(sense()[0][0])
    forces = np.array(forces)
    assert forces[0] < 0  # wall pushes back toward -x
    assert abs(forces[-1]) <= G.lat_deadband_n + 1e-9  # toward zero, stops inside the tolerance
    assert np.all(np.diff(forces[-100:]) == 0)  # parked: no limit cycle / chatter inside the deadband
    assert np.all(forces <= 1e-9)  # never crosses zero: no overshoot / sign error
    assert np.all(np.diff(np.abs(forces)) <= 1e-9)


@pytest.mark.parametrize('scale', [1., 3.])
def test_rotational_spring_moment_goes_to_zero(scale):
    k_r = scale * CI.K_ROT_NMM_PER_DEG
    state = {'th': np.array([.02, -.015])}  # deg away from the zero-moment pose

    def sense():
        return [0., 0., 2.], np.r_[-k_r * state['th'], 0.]
    # This historical model has equal 320 N*mm/deg stiffness on both axes.
    c, ms = CI.Controller(replace(G, angular_mode='isotropic', force_schedule='constant')), []
    for cmd in run(c, sense, 400):
        state['th'] = state['th'] + cmd['d_rotvec_deg']
        ms.append(np.linalg.norm(sense()[1]))
    assert ms[-1] <= G.mom_deadband_nmm + 1e-9 and len(set(ms[-100:])) == 1
    if scale == 1.:
        assert np.all(np.diff(ms) <= 1e-9)  # monotone at the nominal stiffness


def env_moment_about_tip(theta_y_deg, h=6., wall=.05, k=509.):
    """Shaft from the tip to height h; +x wall at x=wall. k h^2 pi/180 ~ 320 N*mm/deg."""
    p = rotation([0., theta_y_deg, 0.]) @ [0., 0., h]
    f = np.array([-k * max(0., p[0] - wall), 0., 0.])
    return np.cross(p, f)


def test_wall_spring_through_arm_composition():
    """Full chain: hole-frame rotvec -> arm rotated about the tip (rotate_pose_about_point)."""
    R_hole = rotation([0., 0., 37.])
    tip_in_ee = np.array([0., 0., .13])
    p, R = np.array([0., 0., .2]), rotation([0., 180., 0.]) @ rotation([0., 0., 5.])
    shaft = R.T @ R_hole @ [0., 0., .006]

    def moment(p, R):
        tip = p + R @ tip_in_ee
        cpt = tip + R @ shaft
        local = R_hole.T @ (cpt - tip)
        f_world = R_hole @ np.array([-509000. * max(0., local[0] - .00001), 0., 0.])
        return CI.wrench_at_tip([f_world], [np.zeros(3)], [cpt], tip, R_hole)
    p, R = CI.compose_arm_update(p, R, tip_in_ee, R_hole @ [0., .3, 0.], np.zeros(3))
    f0, m0 = moment(p, R)
    assert m0[1] < -1.
    # This historical model has equal 320 N*mm/deg stiffness on both axes.
    c, ms = CI.Controller(replace(G, angular_mode='isotropic')), []
    for _ in range(600):
        f, m = moment(p, R)
        for _ in range(G.substeps):
            c.observe(np.zeros(3), m)
        cmd = c.command()
        p, R = CI.compose_arm_update(p, R, tip_in_ee, R_hole @ np.r_[cmd['d_rotvec_deg'], 0.], np.zeros(3))
        ms.append(np.linalg.norm(moment(p, R)[1][:2]))
    assert ms[-1] <= G.mom_deadband_nmm + 1e-4 and np.all(np.diff(ms) <= 1e-9)
    assert np.ptp(ms[-100:]) < 1e-4


def test_all_channels_simultaneously():
    ax = Axial(z_arm=1. / 36.36, z_contact=0., floor=9., f_slide=2.5)
    st = {'x': np.array([.05, -.03]), 'th': np.array([.01, .02])}

    def sense():
        fx = -60. * st['x']  # walls inside d_hat, linearised: 2 k_wall in series with the gel
        return np.r_[fx, ax.force()], np.r_[-CI.K_ROT_NMM_PER_DEG * st['th'], 0.]
    c = CI.Controller(replace(G, angular_mode="isotropic", force_schedule="constant"))
    for cmd in run(c, sense, 1500):
        ax.z += cmd['d_axial_into_mm']
        st['x'] = st['x'] + cmd['d_lateral_mm']
        st['th'] = st['th'] + cmd['d_rotvec_deg']
    f, m = sense()
    assert ax.plug == pytest.approx(9.) and abs(f[2] - G.f_ref_n) < .02
    assert np.linalg.norm(f[:2]) <= G.lat_deadband_n + 1e-9 and np.linalg.norm(m[:2]) <= G.mom_deadband_nmm + 1e-9
    assert c.slip.triggers == 0


def test_arm_rotation_about_tip_keeps_tip_and_rotates_arm():
    p, R = np.array([.1, -.2, .5]), rotation([10., -20., 30.])
    tip_in_ee = np.array([.003, -.002, .13])
    pivot = p + R @ tip_in_ee
    rv, dp = np.array([.3, -.2, 0.]), np.array([1e-5, -2e-5, -3e-5])
    p1, R1 = CI.compose_arm_update(p, R, tip_in_ee, rv, dp)
    np.testing.assert_allclose(p1 + R1 @ tip_in_ee, pivot + dp, atol=1e-12)
    np.testing.assert_allclose(R1, rotation(rv) @ R, atol=1e-12)


# ---------------------------------------------------------------- sensor transform and filter
def test_wrench_at_tip_moves_and_rotates():
    R_hole = rotation([0., 0., 90.])
    tip = np.array([.5, 0., .1])
    f1, o1, t1 = np.array([0., 1., 0.]), tip + [.01, 0., 0.], np.array([0., 0., .002])
    f2, o2, t2 = np.array([0., 0., 2.]), tip + [0., .01, 0.], np.zeros(3)
    f, m = CI.wrench_at_tip([f1, f2], [t1, t2], [o1, o2], tip, R_hole)
    m_world = t1 + np.cross(o1 - tip, f1) + np.cross(o2 - tip, f2)
    np.testing.assert_allclose(f, R_hole.T @ (f1 + f2))
    np.testing.assert_allclose(m, R_hole.T @ m_world * 1000)
    fb, mb = CI.wrench_at_tip([f1, f2], [t1, t2], [o1, o2], tip, R_hole, bias=(f, m))
    np.testing.assert_allclose(fb, 0., atol=1e-12)
    np.testing.assert_allclose(mb, 0., atol=1e-12)


def test_lowpass_step_response_and_init():
    lp = CI.LowPass(.025, 1 / 120)
    assert lp.a == pytest.approx(.25)
    np.testing.assert_allclose(lp.update([2., 0.]), [2., 0.])
    for n in range(1, 7):
        assert lp.update([3., 0.])[0] == pytest.approx(2. + (1 - .75 ** n))
    with pytest.raises(ValueError):
        lp.update([np.nan, 0.])
    assert CI.LowPass(0., .01).a == 1.


# ---------------------------------------------------------------- supervisory monitors
def test_slip_monitor_reports_without_changing_control():
    hold = G.updates(G.slip_hold_s)
    seq = [([0., 0., 2.], [0., 9., 0.])] * (hold + 5) + [([0., 0., 2.], [0., 1., 0.])] * 10 + \
          [([0., 0., 2.], [0., 9., 0.])] * (hold + 5)
    outs = {}
    for action in ('report', 'abort'):
        c = CI.Controller(replace(G, force_schedule="constant", slip_action=action, rot_total_cap_deg=10.))
        it = iter(seq)
        outs[action] = list(run(c, lambda: next(it), len(seq)))
    rep, ab = outs['report'], outs['abort']
    keys = ('d_axial_into_mm', 'd_lateral_mm', 'd_rotvec_deg')
    assert all(a[k] == b[k] for a, b in zip(rep, ab) for k in keys)  # control law identical
    assert [r['event'] for r in rep].count('slip_monitor') == 2 and rep[-1]['slip_triggers'] == 2
    assert not any(r['terminal'] for r in rep)
    first = next(i for i, r in enumerate(ab) if r['event'] == 'slip_monitor')
    assert ab[first]['terminal'] and first == hold  # sustained > 1 s
    assert not any(r['terminal'] for r in ab[:first])


def test_slip_monitor_ignores_short_spikes():
    c = CI.Controller()
    hold = G.updates(G.slip_hold_s)
    for _ in range(5):
        list(run(c, lambda: ([0., 0., 2.], [0., 9., 0.]), hold - 2))
        list(run(c, lambda: ([0., 0., 2.], [0., 0., 0.]), 3))
    assert c.slip.triggers == 0


def test_marker_signal_selection():
    mon = CI.SlipMonitor(replace(G, slip_signal='marker'))
    assert not any(mon.update(50., 0.) for _ in range(G.updates(G.slip_hold_s) + 2))
    assert any(mon.update(0., .5) for _ in range(G.updates(G.slip_hold_s) + 2))


def test_marker_trend_is_gated_on_constant_load():
    tr = CI.MarkerTrend(window_s=1., force_band_n=.3)
    rates = [tr.update(t, [.2 * t, 0.], 3.) for t in np.arange(0., 1.5, .05)]
    assert rates[-1] == pytest.approx(.2)
    tr = CI.MarkerTrend(window_s=1., force_band_n=.3)
    rates = [tr.update(t, [.2 * t, 0.], 3. + t) for t in np.arange(0., 1.5, .05)]
    assert rates[-1] is None
    assert tr.update(2., None, 3.) is None


def test_marker_shear_from_marker_arrays():
    base = np.zeros((10, 2))
    left, right = np.stack([base, base + [-1., 0.]]), np.stack([base, base + [1., 0.]])
    np.testing.assert_allclose(CI.marker_shear(left, right), [-1., 0.])
    np.testing.assert_allclose(CI.marker_shear(left[None], right[None]), [-1., 0.])
    assert CI.marker_shear(np.zeros((10, 2)), right) is None


def test_feed_stall_is_reported_when_no_axial_progress():
    c = CI.Controller(initial_depth_mm=2.)  # in-hole fallback; rim stalls now hand off earlier
    n = int(np.ceil(G.stall_s / G.period_s)) + 2
    events = [cmd['event'] for cmd in run(c, lambda: ([0., 0., 3.], np.zeros(3)), n)]  # F = F_ref: v = 0
    assert events[-1] == 'feed_stall' and 'feed_stall' not in events[:int(G.stall_s / G.period_s) - 2]


def test_no_stall_while_advancing():
    c = CI.Controller()
    assert not any(cmd['terminal'] for cmd in run(c, lambda: ([0., 0., 1.], np.zeros(3)), 400))


def test_gains_validation():
    with pytest.raises(ValueError):
        CI.Gains(contact_n=4.).validate()
    with pytest.raises(ValueError):
        CI.Gains(slip_signal='x').validate()
    with pytest.raises(ValueError):
        CI.Gains(rot_total_cap_deg=0.).validate()
    with pytest.raises(RuntimeError):
        CI.Controller().command()


def test_lab_flag_defaults_to_stiff():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'add_argument'
             and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value == '--skill-insert-mode']
    assert len(calls) == 1
    kw = {k.arg: ast.literal_eval(k.value) for k in calls[0].keywords if k.arg in ('default', 'choices')}
    assert kw == {'default': 'stiff', 'choices': ('stiff', 'compliant', 'fh')}


class RimEdgeModel:
    """Linear grasp springs on a flat top; a 0.3 mm lateral capture opening.

    Beyond capture the normal spring cannot advance the plug. The eccentric
    top support produces a moment; no lateral traction is assumed on the flat
    surface. Within capture, wall springs centre the plug and axial friction
    permits insertion to the floor. No model state is given to the controller.
    """
    def __init__(self, offset):
        self.x = offset
        self.ax = Axial(z_arm=1. / 36.36, floor=9.)

    def sense(self):
        captured = abs(self.x) <= .3
        self.ax.f_slide = 2.5 if captured else np.inf
        fz = self.ax.force()
        fx = -K_GEL_LAT * self.x if captured else 0.
        moment = -fz * 6. * max(abs(self.x) - .3, 0.)
        return [fx, 0., fz], [0., moment, 0.]

    def advance(self, cmd):
        self.x += cmd['d_lateral_mm'][0]
        self.ax.z += cmd['d_axial_into_mm']


@pytest.mark.parametrize('hi,motion_bound', [(.05, .1), (.3, .2)])
def test_flat_rim_one_mm_hands_off_within_three_seconds_without_tilting(hi, motion_bound):
    model, c, logs = RimEdgeModel(1.), CI.Controller(replace(G, angular_mode="isotropic", w_hi_deg_s=hi)), []
    for cmd in run(c, model.sense, 60):
        model.advance(cmd)
        logs.append(cmd)
        if cmd['terminal']:
            break
    assert logs[-1]['event'] == 'rim_edge'
    assert logs[-1]['t_s'] <= 3. + 1e-9
    assert sum(np.linalg.norm(r['d_rotvec_deg']) for r in logs) < motion_bound
    assert logs[-1]['moment_gain_weight'] < .05
    assert model.ax.plug == 0.  # still on the top; handover must correct XY


def test_point_two_mm_offset_enters_and_seats_with_continuous_control():
    model, c = RimEdgeModel(.2), CI.Controller(replace(G, force_schedule="constant"))
    for cmd in run(c, model.sense, 1500):
        model.advance(cmd)
        assert cmd['event'] != 'rim_edge'
        if model.ax.plug >= 9.:
            break
        assert not cmd['terminal']
    assert model.ax.plug == pytest.approx(9.)
    assert abs(model.x) < .01


@pytest.mark.parametrize('depth,force,moment', [(2., 3., 20.), (0., 2., 20.)])
def test_rim_requires_depth_and_force_evidence(depth, force, moment):
    c = CI.Controller(replace(G, force_schedule="constant"), initial_depth_mm=depth)
    logs = list(run(c, lambda: ([0., 0., force], [0., moment, 0.]), 60))
    assert not any(r['event'] == 'rim_edge' for r in logs)
    assert all(r['moment_gain_weight'] == 1. for r in logs)


def test_exhausted_lateral_capture_can_trigger_rim_without_large_moment():
    c = CI.Controller()
    c.cum_xy[:] = [.3, 0.]
    logs = list(run(c, lambda: ([1., 0., 3.], [0., 0., 0.]), 60))
    assert any(r['event'] == 'rim_edge' for r in logs)
    assert all(r['d_lateral_mm'] == [0., 0.] for r in logs)


def test_past_lateral_cap_without_current_outward_force_is_not_rim_evidence():
    # Flat-stall evidence now works without a cap. A past cap contributes no
    # additional evidence or gain change compared with an otherwise equal run.
    controllers = [CI.Controller(), CI.Controller()]
    controllers[1].cum_xy[:] = [.3, 0.]
    logs = [list(run(c, lambda: ([0., 0., 3.], [0., 0., 0.]), 60)) for c in controllers]
    assert [r['rim_confidence'] for r in logs[0]] == [r['rim_confidence'] for r in logs[1]]
    assert [r['moment_gain_weight'] for r in logs[0]] == [r['moment_gain_weight'] for r in logs[1]]


def test_angular_schedule_is_continuous_at_evidence_thresholds():
    def weight(force, moment, depth, progress):
        c = CI.Controller(initial_depth_mm=depth)
        c.t = .5
        c.cum_axial_mm = progress
        c.rim_schedule(np.array([0., 0., force]), np.array([0., moment, 0.]))
        return c.moment_weight
    for base in [(3., 3., 0., 0.), (3., 6., 0., 0.), (3.5, 8., 0., 0.),
                 (3., 8., .2, 0.), (3., 8., 0., .03)]:
        for i in range(4):
            x, y = list(base), list(base)
            x[i] -= 1e-7
            y[i] += 1e-7
            assert abs(weight(*x) - weight(*y)) < 1e-5


def test_rim_gain_recovers_smoothly_when_progress_resumes():
    c = CI.Controller()
    logs = list(run(c, lambda: ([0., 0., 3.], [0., 12., 0.]), 15))
    w = logs[-1]['moment_gain_weight']
    assert w < 1.
    cmd = next(run(c, lambda: ([0., 0., 0.], [0., 12., 0.]), 1))
    assert w < cmd['moment_gain_weight'] < 1.


# Matched control tests use CPU rows/mocks only; never import hdmi_lab/Isaac.
import skill_control as SC
import skill_verify as SV


def control_row(step, rot=(0., 0., 0.), offset=(0., 0., 0.), depth=-6., force=.1):
    return dict(step=step, truth_inhand_rotvec_deg=list(rot), truth_inhand_offset_mm=list(offset),
                truth_min_tip_depth_mm=depth, truth_force_N=force,
                Fw_left=[40., 0., .05], Fw_right=[-40., 0., .05])


def test_control_summary_uses_pre_push_baseline_and_identical_so3_metrics():
    rows = [control_row(500, rot=(10., 20., 30.), offset=(1., 2., 3.)),
            control_row(501, rot=(20., 10., 5.), offset=(2., 3., 4.)),
            control_row(620, rot=(10.1, 20.2, 30.3), offset=(1.1, 2.2, 3.3))]
    result = SC.hold_summary(rows, 1 / 120., 1.)
    expected = SV.withdraw_residual_metrics(rows[0], rows[-1], 1.)
    assert all(result[k] == v for k, v in expected.items())
    assert result['residual_axial_out_mm'] == pytest.approx(.3)
    assert result['baseline_step'] == 500 and result['elapsed_sim_s'] == 1.
    assert result['control_valid'] and result['control_min_clearance_mm'] == 6.


@pytest.mark.parametrize('duration', [.3, 1., 30.675, 64.96666666666667, 1.001])
def test_control_timing_with_mock_stepper(duration):
    from unittest.mock import Mock
    rows = [control_row(717)]
    step = Mock(side_effect=lambda: rows.append(control_row(rows[-1]['step'] + 1)))
    for _ in range(SC.hold_steps(duration, 1 / 120.)):
        step()
    result = SC.hold_summary(rows, 1 / 120., duration)
    assert step.call_count == SC.hold_steps(duration, 1 / 120.)
    assert duration - 1e-9 <= result['elapsed_sim_s'] < duration + 1 / 120. + 1e-9


@pytest.mark.parametrize('duration', [0., -.1, .2, np.nan, np.inf])
def test_control_rejects_invalid_duration(duration):
    with pytest.raises(ValueError):
        SC.hold_steps(duration, G.dt)


def test_control_rejects_clearance_breach_and_incomplete_duration():
    rows = [control_row(0), control_row(36, depth=-2.999)]
    with pytest.raises(RuntimeError, match='clearance'):
        SC.hold_summary(rows, G.dt, .3)
    rows[-1] = control_row(35)
    with pytest.raises(ValueError, match='duration'):
        SC.hold_summary(rows, G.dt, .3)


def test_control_marks_contact_invalid_even_when_end_is_unloaded():
    rows = [control_row(0), control_row(10, force=1.), control_row(36)]
    result = SC.hold_summary(rows, G.dt, .3)
    assert not result['control_valid'] and not result['control_no_contact']


@pytest.mark.parametrize('phase', ['skill_start_translate', 'skill_start_rotate', 'skill_start_recenter'])
def test_control_ignores_and_records_isolated_motion_transient(phase):
    rows = [dict(control_row(0, force=.57), phase=phase),
            dict(control_row(1), phase='skill_control_hold'),
            dict(control_row(36), phase='skill_control_hold')]
    result = SC.hold_summary(rows, G.dt, .3)
    assert result['control_valid'] and result['control_no_contact']
    assert result['control_clearance_valid'] and result['control_force_checked_rows'] == 2
    excluded, = result['control_force_excluded_rows']
    assert (excluded['row_index'], excluded['step'], excluded['phase']) == (0, 0, phase)
    assert excluded['truth_force_N'] == .57 and 'isolated' in excluded['reason']
    assert result['baseline_step'] == 0  # baseline is retained for residuals


@pytest.mark.parametrize('phase', ['skill_control_hold', 'unknown', None])
def test_control_does_not_exclude_force_spike_outside_named_motion(phase):
    rows = [dict(control_row(0, force=.57), phase=phase), control_row(1), control_row(36)]
    result = SC.hold_summary(rows, G.dt, .3)
    assert not result['control_valid'] and result['control_force_excluded_rows'] == []


@pytest.mark.parametrize('phase', ['skill_control_hold', 'skill_start_translate'])
def test_control_rejects_sustained_force(phase):
    rows = [control_row(0), dict(control_row(1, force=1.), phase=phase),
            dict(control_row(2, force=1.), phase=phase), control_row(36)]
    result = SC.hold_summary(rows, G.dt, .3)
    assert not result['control_no_contact'] and not result['control_valid']
    assert result['control_force_excluded_rows'] == []


@pytest.mark.parametrize('bad_index', [0, 1, 2])
def test_control_clearance_checked_even_on_excluded_motion_row(bad_index):
    rows = [dict(control_row(0, force=.57), phase='skill_start_translate'),
            control_row(1), control_row(36)]
    rows[bad_index]['truth_min_tip_depth_mm'] = -2.999
    with pytest.raises(RuntimeError, match='clearance'):
        SC.hold_summary(rows, G.dt, .3)


@pytest.mark.parametrize('force', [np.nan, np.inf])
def test_control_never_excludes_nonfinite_force(force):
    rows = [dict(control_row(0, force=force), phase='skill_start_translate'), control_row(36)]
    result = SC.hold_summary(rows, G.dt, .3)
    assert not result['control_valid'] and result['control_force_excluded_rows'] == []


@pytest.mark.parametrize('first_rc,first_error,second_error,expected_attempts', [
    (0, True, False, 2), (143, False, False, 2), (-15, False, False, 2),
    (0, True, True, 2), (0, False, False, 1), (1, False, False, 1),
])
def test_run_condition_retries_infrastructure_failure_once_with_mocks(
        tmp_path, monkeypatch, first_rc, first_error, second_error, expected_attempts):
    import json
    from unittest.mock import Mock
    import skill_s1b_run as runner
    source = tmp_path / 'hdmi_gates'
    source.mkdir()
    for name in ['hdmi_lab.py', 'skill_policy.py', 'skill_verify.py']:
        (source / name).write_text('# mock source\n')
    monkeypatch.setattr(runner, 'BASE', tmp_path)
    monkeypatch.setattr(runner, 'ps_snapshot', Mock(return_value=[{'stdout': ''}, {'stdout': ''}]))
    monkeypatch.setattr(runner, 'lab_pids', Mock(return_value=[]))
    forbidden = Mock(side_effect=AssertionError('real process checks and waits are forbidden'))
    monkeypatch.setattr(runner.subprocess, 'run', forbidden)
    monkeypatch.setattr(runner.time, 'sleep', forbidden)
    error = 'RuntimeError: Some marker points are outside the convex hull'
    calls = []
    def launch(cmd, **kwargs):
        out = Path(cmd[cmd.index('--out') + 1])
        index = len(calls)
        failed = first_error if index == 0 else second_error
        results = [dict(error=error)] if failed else [dict(status='ok', episodes=[])]
        (out / 'results.json').write_text(json.dumps(results))
        calls.append(cmd)
        rc = first_rc if index == 0 else 0
        return Mock(pid=12345, poll=Mock(return_value=rc), wait=Mock(return_value=rc))
    popen = Mock(side_effect=launch)
    monkeypatch.setattr(runner.subprocess, 'Popen', popen)
    directory = tmp_path / 'runs'
    out = runner.run_condition(directory, 'face', ('o1_d0_t0', 1., 0., 0., 0.),
                               extra_args=['--skill-control-hold'], video=2)
    assert popen.call_count == expected_attempts
    assert out == directory / f'attempt{expected_attempts}'
    original = json.loads((directory / 'attempt1/results.json').read_text())
    assert ('error' in original[0]) == first_error
    first = json.loads((directory / 'attempt1/launch.json').read_text())
    if expected_attempts == 2:
        assert first['infrastructure_failure']
        assert first['infrastructure_failure_reasons']
        if first_error:
            assert error in first['infrastructure_failure_reasons'][0]
        normalize = lambda cmd: cmd[:cmd.index('--out') + 1] + ['OUT'] + cmd[cmd.index('--out') + 2:]
        assert normalize(calls[0]) == normalize(calls[1])
    selected = json.loads((directory / 'selected_attempt.json').read_text())
    assert selected['attempt'] == expected_attempts
    assert selected.get('infrastructure_failure', False) == second_error
    assert not (directory / 'attempt3').exists()
    forbidden.assert_not_called()


def test_reference_reads_physics_duration_and_legacy_checkpoint(tmp_path):
    import json
    path = tmp_path / 'results.json'
    path.write_text(json.dumps([dict(status='ok', runtime_s=1000., episodes=[dict(verdict=dict(elapsed_sim_s=2.))])]))
    assert SC.reference_seconds(path) == 2.
    path.write_text(json.dumps([dict(status='ok', episodes=[dict(verdict={})])]))
    rows = [dict(control_row(900), time_s=7.5), dict(control_row(1020), time_s=8.5)]
    np.save(tmp_path / 'skill_recording_1.npy', [dict(collection_complete=True, trace=rows)])
    assert SC.reference_seconds(path) == pytest.approx(1.)
    path.write_text(json.dumps([dict(status='ok', episodes=[{}, {}])]))
    with pytest.raises(ValueError, match='exactly one'):
        SC.reference_seconds(path)


@pytest.mark.parametrize('with_control', [False, True])
def test_launcher_schedules_matched_control_immediately_after_each_insertion(tmp_path, monkeypatch, with_control):
    import json
    from unittest.mock import Mock
    import skill_s1d_compliant_run as launcher
    order = []
    def launch(directory, oracle, cond, extra_args):
        is_control = '--skill-control-hold' in extra_args
        order.append((cond[0], is_control))
        attempt = directory / 'attempt1'
        attempt.mkdir(parents=True)
        (attempt / 'run.log').write_text('')
        (attempt / 'launch.json').write_text('{}')
        (attempt / 'results.json').write_text(json.dumps([dict(status='ok', episodes=[dict(verdict=dict(elapsed_sim_s=2.))])]))
        if is_control:
            ref = Path(extra_args[extra_args.index('--skill-control-ref') + 1])
            assert ref.parent.parent == directory.parent
            assert SC.reference_seconds(ref) == 2.
        return attempt
    mock = Mock(side_effect=launch)
    monkeypatch.setattr(launcher, 'run_condition', mock)
    monkeypatch.setattr(launcher, 'summary', lambda p: {})
    monkeypatch.setattr(sys, 'argv', ['launcher', '--output-root', str(tmp_path)] +
                        (['--with-control'] if with_control else []))
    launcher.main()
    expected = [(name, control) for name in launcher.SMOKE
                for control in ([False, True] if with_control else [False])]
    assert order == expected


@pytest.mark.parametrize('status', ['setup_failed', 'aborted', 'ok'])
def test_launcher_skips_empty_reference_and_continues(tmp_path, monkeypatch, status):
    import json
    from unittest.mock import Mock
    import skill_s1d_compliant_run as launcher
    order = []
    def launch(directory, oracle, cond, extra_args):
        control = '--skill-control-hold' in extra_args
        order.append((cond[0], control))
        attempt = directory / 'attempt1'
        attempt.mkdir(parents=True)
        (attempt / 'run.log').write_text('')
        (attempt / 'launch.json').write_text('{}')
        failed = cond[0] == launcher.SMOKE[0]
        (attempt / 'results.json').write_text(json.dumps([
            dict(status=status if failed else 'ok',
                 episodes=[] if failed else [dict(elapsed_sim_s=2.)])]))
        return attempt
    monkeypatch.setattr(launcher, 'run_condition', Mock(side_effect=launch))
    monkeypatch.setattr(launcher, 'summary', lambda p: dict(episode_available=False))
    monkeypatch.setattr(sys, 'argv', ['launcher', '--with-control', '--output-root', str(tmp_path)])
    launcher.main()
    assert order == [(launcher.SMOKE[0], False), (launcher.SMOKE[1], False), (launcher.SMOKE[1], True)]
    ledger = json.loads((tmp_path / 'dhat_default/s1d_launches.json').read_text())
    assert len(ledger) == 2
    skipped = ledger[0]['control']
    assert skipped['status'] == 'skipped'
    assert 'exactly one completed episode' in skipped['reason']
    assert skipped['insertion_statuses'] == [status]
    assert skipped['insertion_episode_count'] == 0
    assert 'attempt' in ledger[1]['control']


def test_launcher_empty_episode_summary_keeps_failure_reason(tmp_path):
    import json
    import skill_s1d_compliant_run as launcher
    (tmp_path / 'results.json').write_text(json.dumps([dict(status='setup_failed', episodes=[])]))
    assert launcher.summary(tmp_path) == dict(episode_available=False, reason='no completed episode',
                                             insertion_statuses=['setup_failed'])


def test_lab_control_flag_default_off():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'add_argument'
                and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value == '--skill-control-hold')
    assert next(ast.literal_eval(k.value) for k in call.keywords if k.arg == 'action') == 'store_true'


@pytest.mark.parametrize('bad_clearance', [False, True])
def test_actual_hold_branch_with_mock_recorder_and_truth(bad_clearance):
    """Execute the real nested hold branch; only geometry/simulator calls are mocked."""
    import json
    import time
    from types import SimpleNamespace as NS
    from unittest.mock import Mock
    path = Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py'
    tree = ast.parse(path.read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'run_skill_episode')
    # Substitute the truth acquisition function only; keep the production control
    # timing, baseline capture, finally cleanup and summary/return code intact.
    i = next(i for i, n in enumerate(fn.body) if isinstance(n, ast.FunctionDef) and n.name == 'truth')
    fn.body[i] = ast.parse('def truth():\n    return mock_truth()').body[0]
    ast.fix_missing_locations(fn)
    task = NS(step_count=500, phase='setup', plan_success=True,
              _update_render=Mock(), uipc_sim=NS(cfg=NS(contact=NS(d_hat=.0005))))
    def mock_truth():
        delta = task.step_count - 500
        return control_row(task.step_count, rot=(.001 * delta, 0., 0.), offset=(0., 0., .002 * delta),
                           depth=-2.9 if bad_clearance and delta else -6.)
    rec = NS(rows=[])
    rec.start = Mock(side_effect=lambda: rec.rows.clear())
    rec.snapshot = Mock(side_effect=mock_truth)
    rec.stop = Mock(side_effect=lambda: rec.rows)
    def step(save):
        task.step_count += 1
        rec.rows.append(rec.snapshot())
    task._step = Mock(side_effect=step)
    robot = NS(get_gripper_center_pose=lambda: NS(p=np.zeros(3)))
    env = dict(np=np, time=time, json=json, SC=SC, SV=SV, task=task, rec=rec, robot=robot,
               hole_depth=.00991, dt=G.dt, control_lift=.0045, seed=1, grasp_rot=0., grip={'after_N': 40.},
               mock_truth=mock_truth,
               args=NS(skill_control_hold=True, skill_control_hold_s=1., skill_control_ref=None,
                       skill_oracle='face', eps_velocity=.001))
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<hold-branch>', 'exec'), env)
    if bad_clearance:
        with pytest.raises(RuntimeError, match='clearance'):
            env['run_skill_episode'](True)
    else:
        episode = env['run_skill_episode'](True)
        assert episode['outcome'] == 'control_hold'
        assert episode['control_valid'] and episode['grip']['after_N'] == 40.
        assert episode['residual_axial_out_mm'] == pytest.approx(.24)
        assert episode['residual_inhand_rot_out_deg'] == pytest.approx(.12)
        assert episode['baseline_step'] == 500 and episode['residual_end_step'] == 620
        assert len(episode['trace']) == 121 and task._step.call_count == 120
        assert all('Fw_left' in r and 'Fw_right' in r for r in episode['trace'])
        assert task.phase == 'skill_control_hold'
    rec.stop.assert_called_once()
    assert not hasattr(task, '_skill_truth')


@pytest.mark.parametrize('moment', [0., 1.7, 2.9])
def test_small_moment_flat_rim_hands_off_within_three_seconds(moment):
    c = CI.Controller(initial_depth_mm=-.5)
    for cmd in run(c, lambda: ([0., 0., 3.], [0., moment, 0.]), 60):
        if cmd['terminal']:
            break
    assert cmd['event'] == 'rim_edge' and cmd['t_s'] <= 3.
    assert np.linalg.norm(c.cum_xy) == 0.
    assert cmd['moment_gain_weight'] < .05


@pytest.mark.parametrize('depth', [-.5, 2.5])
@pytest.mark.parametrize('channel', ['lateral', 'rotation'])
def test_exhausted_authority_smoothly_unloads_before_handover(depth, channel):
    c = CI.Controller(initial_depth_mm=depth)
    if channel == 'lateral':
        c.cum_xy[:] = [.3, 0.]
    else:
        c.cum_rv[:] = [1., 0.]
    fz, logs = 2.7, []
    for _ in range(240):
        cmd = next(run(c, lambda: ([.2, 0., fz], [10., 0., 0.]), 1))
        logs.append(cmd)
        fz = max(0., fz + CI.K_AX_N_PER_MM * cmd['d_axial_into_mm'])
        if cmd['terminal']:
            break
    assert cmd['event'] == 'saturated_misalign'
    assert cmd['t_s'] >= G.saturated_hold_s
    assert np.linalg.norm(cmd['f_filt_N']) <= 1.
    assert any(r['unloading'] for r in logs)
    assert any(r['d_axial_into_mm'] < 0 for r in logs)
    assert all(not r['terminal'] for r in logs if np.linalg.norm(r['f_filt_N']) > 1.)
    refs = [G.f_ref_n] + [r['force_reference_N'] for r in logs]
    assert np.max(np.abs(np.diff(refs))) < .3  # scheduled reference, no step to unload target
    assert np.all(np.diff(refs) <= 1e-10)
    assert cmd['d_lateral_mm'] == [0., 0.] and cmd['d_rotvec_deg'] == [0., 0.]


@pytest.mark.parametrize('case', ['small_moment', 'progress', 'inward', 'transient'])
def test_saturation_requires_persistent_moment_blocked_request_and_slow_progress(case):
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    moment = 2.9 if case == 'small_moment' else 10.
    fx = -.2 if case == 'inward' else .2
    for i in range(100):
        if case == 'progress':
            c.cum_axial_mm += .025
        c.observe([fx, 0., 3.], [moment, 0., 0.])
        if case == 'transient' and i == 10:
            c.cum_xy[:] = 0.
            fx = 0.
        cmd = c.command()
        assert not cmd['unloading'] and cmd['event'] != 'saturated_misalign'


def test_saturation_waits_for_real_unloading_and_cannot_fall_through_to_feed_stall():
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    logs = list(run(c, lambda: ([.2, 0., 3.], [10., 0., 0.]), 240))
    assert logs[-1]['event'] == 'saturation_unload' and not logs[-1]['terminal']
    assert logs[-1]['force_reference_N'] == pytest.approx(.5)
    assert not any(r['event'] == 'feed_stall' for r in logs)


def test_saturation_preserves_explicit_slip_abort():
    c = CI.Controller(replace(G, slip_action='abort'), initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    for cmd in run(c, lambda: ([.2, 0., 3.], [10., 0., 0.]), 60):
        if cmd['terminal']:
            break
    assert cmd['event'] == 'slip_monitor' and cmd['terminal']


def test_saturation_handover_uses_existing_oracle_depth_routing():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and
                any(isinstance(t, ast.Name) and t.id == 'kind' for t in n.targets) and
                isinstance(n.value, ast.IfExp) and 'rim_edge' in ast.unparse(n.value))
    for outcome, depth, expected in [('saturated_misalign', -.3, 'edge'),
                                     ('saturated_misalign', .01, 'in_hole'),
                                     ('saturated_misalign', 2.3, 'in_hole'),
                                     ('rim_edge', 2.3, 'edge')]:
        env = dict(out=outcome, saturated_handover=outcome == 'saturated_misalign',
                   before={'truth_depth_mm': depth, 'truth_min_tip_depth_mm': depth}, SV=SV)
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<actual-routing>', 'exec'), env)
        assert env['kind'] == expected


@pytest.mark.parametrize('condition,expected,limit', [('o0.5_d270_t0', 'saturated_misalign_pending_unload', 8.),
                                                    ('o1.5_d0_t0', 'rim_edge', 3.)])
def test_saved_s1e_first_push_replay(condition, expected, limit):
    import skill_s1i_replay as replay
    grid = replay.GRID
    if not grid.exists():
        from skill_s1j_replay import RUNS
        grid = RUNS / 's1e_compliant/dhat_default'
    paths = list((grid / condition / 'attempt1').glob('g2b_*.npy'))
    if not paths:
        pytest.skip('saved S1(e) episode is not installed')
    episode = np.load(paths[0], allow_pickle=True)[0]
    result = replay.replay(replay.first_push(episode))
    assert result['detection']['event'] == expected
    assert result['detection']['t_s'] <= limit
    if condition == 'o0.5_d270_t0':
        assert not result['terminal']  # fixed saved forces cannot show the new unloading response


@pytest.mark.parametrize('axial,expected', [(1.01, 'waiting'), (.99, 'saturated_misalign'),
                                                    (-1.01, 'waiting')])
def test_actual_saturation_terminal_branch_confirms_axial_and_logs_lateral(axial, expected):
    """Execute production branch with wall reaction >1 N and axial samples only."""
    from types import SimpleNamespace
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    push = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'compliant_push')
    terminal = next(n for n in ast.walk(push) if isinstance(n, ast.If) and
                    ast.unparse(n.test) == "cmd['terminal']")
    fn = ast.parse('def check(samples):\n    for cmd in samples:\n        pass\n    return "waiting"').body[0]
    fn.body[0].body = [terminal]
    ast.fix_missing_locations(fn)
    call, log = dict(events=[]), {}
    env = dict(finish=lambda event: event, np=np, sensed=lambda p, R: (np.array([0., 1.8, axial]), None),
               p_t=None, R_t=None, task=SimpleNamespace(step_count=42), call=call, log=log)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<actual-terminal>', 'exec'), env)
    cmd = dict(event='saturated_misalign', terminal=True, f_filt_N=[0., 1.8, .5], lateral_force_N=1.8)
    assert env['check']([cmd]) == expected
    if expected == 'saturated_misalign':
        assert log['handover'] == call['events'][-1]
        assert log['handover']['lateral_force_N'] == pytest.approx(1.8)
        assert log['handover']['axial_force_N'] == pytest.approx(axial)
    else:
        assert call['events'] == []


def test_saturation_schedule_is_continuous_at_authority_moment_and_progress_boundaries():
    def confidence(cap_fraction, moment, advance):
        c = CI.Controller(initial_depth_mm=3.)
        c.cum_xy[:] = [G.lat_total_cap_mm * cap_fraction, 0.]
        c.observe([.2, 0., 3.], [moment, 0., 0.])
        return c.saturation_schedule(np.array([.15, 0.]), np.array([moment - 1., 0.]), advance)[0]
    for base in [(.98, 10., 0.), (1., 10., 0.), (1., 3., 0.), (1., 4., 0.),
                 (1., 10., .075), (1., 10., .15)]:
        for i in range(3):
            low, high = list(base), list(base)
            low[i] -= 1e-7
            high[i] += 1e-7
            assert abs(confidence(*low) - confidence(*high)) < 1e-5


def test_saturation_handover_cannot_bypass_correction_via_seated_callback():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and
                ast.unparse(n.test).startswith("out != 'saturated_misalign'"))
    from types import SimpleNamespace
    for outcome in ['saturated_misalign', 'clear']:
        for seated in [False, True]:
            env = dict(out=outcome, event=['seated' if seated else None],
                       rec=SimpleNamespace(rows=[dict(truth_seated=seated)]),
                       control_seated=lambda: seated)
            value = eval(compile(ast.Expression(node.test), '<actual-seated-gate>', 'eval'), env)
            assert value == (outcome != 'saturated_misalign' and seated)


@pytest.mark.parametrize('load', [.5, 1., 2., 3.])
def test_saturation_eccentricity_survives_proportional_unloading(load):
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    c.observe([.2, 0., load], [1.5 * load, 0., 0.])
    confidence, _ = c.saturation_schedule(np.array([.15, 0.]), np.array([1., 0.]), 0.)
    assert confidence == pytest.approx(1.)


def test_saturation_self_unloading_latches_with_large_lateral_reaction():
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    fz, logs = 3., []
    for _ in range(200):
        # Quasi-static eccentric contact: moment follows axial load. The old
        # absolute moment detector loses evidence during its own unload ramp.
        cmd = next(run(c, lambda: ([1.8, 0., fz], [1.5 * fz, 0., 0.]), 1))
        logs.append(cmd)
        fz = max(0., fz + CI.K_AX_N_PER_MM * cmd['d_axial_into_mm'])
        if cmd['terminal']:
            break
    assert cmd['event'] == 'saturated_misalign' and cmd['t_s'] < 10.
    assert cmd['f_filt_N'][2] <= 1. and cmd['lateral_force_N'] == pytest.approx(1.8)
    assert np.linalg.norm(cmd['f_filt_N']) > 1.
    refs = [G.f_ref_n] + [r['force_reference_N'] for r in logs]
    assert max(abs(np.diff(refs))) < .3


def test_saturation_signature_floor_is_continuous_and_small_moment_noise_does_not_latch():
    values = []
    for load in [.5 - 1e-8, .5, .5 + 1e-8]:
        c = CI.Controller(initial_depth_mm=3.)
        c.cum_xy[:] = [.3, 0.]
        c.observe([1.8, 0., load], [.6, 0., 0.])
        values.append(c.saturation_schedule(np.array([1.75, 0.]), np.zeros(2), 0.)[0])
    assert max(values) - min(values) < 1e-6
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    for cmd in run(c, lambda: ([1.8, 0., 0.], [.1, 0., 0.]), 200):
        assert not cmd['unloading']
    assert np.isfinite(cmd['saturation_lever_arm_mm'])


@pytest.mark.parametrize('mode', ['commands', 'recorded_motion'])
def test_s1j_failed_recording_replay_latches_promptly(mode):
    import skill_s1j_replay as replay
    if not replay.FAILED.exists():
        pytest.skip('saved S1I episode is not installed')
    rows = replay.pushes(np.load(replay.FAILED, allow_pickle=True)[0])[0]
    result = replay.replay(rows, mode)
    assert 5. <= result['evidence_onset_s'] <= 7.
    assert result['latch_s'] <= 16.
    assert result['onset_to_latch_s'] <= 10.
    unloaded = result['axial_unload_on_saved_inputs']
    assert unloaded['filtered_axial_N'] <= 1.
    assert unloaded['filtered_lateral_N'] > 1.


def test_s1j_healthy_selected_recordings_do_not_latch():
    import json
    import skill_s1j_replay as replay
    selected = sorted((replay.RUNS / 's1e_compliant/dhat_default').glob('*/selected_attempt.json'))
    if not selected:
        pytest.skip('saved S1E episodes are not installed')
    checked = 0
    for path in selected:
        if path.parent.name in replay.EXCLUDED:
            continue
        attempt = json.loads(path.read_text())['attempt']
        episode = np.load(path.parent / f'attempt{attempt}/skill_recording_1.npy', allow_pickle=True)[0]
        for rows in replay.pushes(episode):
            for mode in ('commands', 'recorded_motion'):
                assert replay.replay(rows, mode)['latch_s'] is None, (path.parent.name, mode)
        checked += 1
    assert checked == 16


# S1K: scheduled angular authority, with the old constant-cap mode preserved.
def test_angular_cap_is_monotone_c1_and_old_mode_exact():
    g = replace(G, angular_mode="isotropic", w_hi_deg_s=.30)
    x = np.linspace(0., 30., 3001)
    caps = np.array([g.angular_rate_cap(m) for m in x])
    assert caps.min() == .05 and caps.max() == .3
    assert np.all(np.diff(caps) >= 0)
    for boundary in [G.w_m_lo_nmm, G.w_m_hi_nmm]:
        assert abs(g.angular_rate_cap(boundary+1e-5)-g.angular_rate_cap(boundary-1e-5)) < 1e-10
    old = replace(g, w_hi_deg_s=.05)
    assert all(old.angular_rate_cap(m) == .05 for m in x)
    c = CI.Controller(old)
    c.observe([0., 0., 0.], [19., 0., 0.])
    out = c.command()
    np.testing.assert_allclose(out['d_rotvec_deg'], CI.smooth_sat([G.k_m*18., 0.], .05)*G.period_s)


def test_scheduled_default_differential_and_secant_loop_gain_are_bounded():
    # Radial derivative + tangential (speed/M) eigenvalues of the vector law.
    m = np.linspace(0., 200., 20001)
    speed = np.array([CI.smooth_sat([G.k_m*max(x-G.mom_deadband_nmm, 0.)],
                                 G.angular_rate_cap(x))[0] for x in m])
    factor = CI.K_ROT_NMM_PER_DEG*G.period_s
    assert np.min(np.diff(speed)) >= -1e-14
    assert np.max(np.diff(speed)/np.diff(m))*factor <= .3+1e-8
    assert np.max(speed[1:]/m[1:])*factor <= .3
    assert CI.stability_margin() < .7


@pytest.mark.parametrize('kwargs', [dict(w_hi_deg_s=.01), dict(w_m_lo_nmm=-1),
                                   dict(w_m_hi_nmm=3), dict(w_hi_deg_s=float('nan'))])
def test_invalid_angular_schedule(kwargs):
    with pytest.raises(ValueError):
        replace(G, **kwargs).validate()


@pytest.mark.parametrize('initial_moment', [3., 7., 12., 19., 40.])
def test_scheduled_rotational_spring_at_rim_moments(initial_moment):
    c = CI.Controller()
    x = initial_moment/CI.K_ROT_NMM_PER_DEG
    for _ in range(250):
        for _ in range(G.substeps):
            c.observe([0., 0., 0.], [-CI.K_ROT_NMM_PER_DEG*x, 0., 0.])
        x += c.command()['d_rotvec_deg'][0]
        assert x >= -1e-10
    assert CI.K_ROT_NMM_PER_DEG*x <= G.mom_deadband_nmm+1e-5


def test_video_passthrough_and_phase_labels():
    import skill_s1d_compliant_run as launcher
    import skill_video_compliant as video
    assert launcher.extra_args(more=['--video-every', '4'])[-2:] == ['--video-every', '4']
    for event in ['rim_edge', 'saturation_unload']:
        assert video.phase_label(dict(phase='push', compliant=dict(event=event))).startswith(event)
    for phase, label in [('skill_face_rotate','correction'), ('skill_seat_confirm','seat_confirm'),
                         ('skill_withdraw_residual_hold','withdraw'), ('push','push')]:
        assert video.phase_label(dict(phase=phase)).startswith(label)



def test_video_decode_preserves_rgb_and_aspect():
    import cv2
    from skill_video_compliant import decode_rgb
    bgr = np.zeros((20, 40, 3), np.uint8)
    bgr[:, :, 2] = 255
    ok, buf = cv2.imencode('.jpg', bgr)
    assert ok
    out = decode_rgb(buf, (80, 80))
    assert out.shape == (80, 80, 3)
    assert out[40, 40, 0] > 240 and out[40, 40, 2] < 10
    assert np.all(out[0] == 245)  # letterbox, never stretch the recorded view

# S1L: actual grip projection, independent admittance, shared norm budget.
def test_grip_projection_rotates_covariantly_and_preserves_torque_sign():
    g = CI.Gains(angular_mode='grip')
    m = np.array([5., -2.])
    v, mg, caps, B = CI.angular_velocity(g, m)
    np.testing.assert_allclose(B, np.eye(2))
    assert v[0] > 0 > v[1] and abs(v[1]) > abs(v[0])
    for yaw in np.linspace(-180, 180, 19):
        Q = rotation([0., 0., yaw])[:2, :2]
        weak = np.r_[Q @ [0., 1.], .1]
        vr, mr, cr, Br = CI.angular_velocity(g, Q @ m, weak)
        np.testing.assert_allclose(vr, Q @ v, atol=1e-14)
        np.testing.assert_allclose(mr, mg, atol=1e-14)
        np.testing.assert_allclose(Br.T @ Br, np.eye(2), atol=1e-14)
        np.testing.assert_allclose(cr, caps)
        assert np.dot(Q @ m, vr) > 0  # positive work: follows environmental torque


@pytest.mark.parametrize('period', [.025, .05, .1])
def test_grip_per_axis_loop_bound_and_continuity(period):
    g = replace(G, angular_mode='grip', dt=period/6).validate()
    k = np.array([g.k_rot_stiff_nmm_deg, g.k_rot_weak_nmm_deg])
    np.testing.assert_allclose(k*g.grip_k_m*g.period_s, [.3, .3])
    for axis, db in enumerate([g.mom_deadband_nmm, g.weak_deadband_nmm]):
        for x in np.linspace(-40, 40, 801):
            m = np.zeros(2); m[axis] = x
            v, _, cap, _ = CI.angular_velocity(g, m)
            assert abs(v[axis]) <= cap[axis]+1e-14
            assert abs(v[axis])*k[axis]*g.period_s <= .3*max(abs(x)-db, 0.)+1e-13
        for x in [-db, db, g.weak_m_lo_nmm, g.weak_m_hi_nmm, g.w_m_lo_nmm, g.w_m_hi_nmm]:
            m = np.zeros(2); m[axis] = x
            eps = np.eye(2)[axis]*1e-8
            lo = CI.angular_velocity(g, m-eps)[0]
            hi = CI.angular_velocity(g, m+eps)[0]
            assert np.linalg.norm(hi-lo) < 2e-8
    for boundary in [g.weak_m_lo_nmm, g.weak_m_hi_nmm]:
        assert abs(g.weak_rate_cap(boundary+1e-5)-g.weak_rate_cap(boundary-1e-5)) < 1e-10


@pytest.mark.parametrize('hi', [.05, .30])
def test_isotropic_reproduces_s1j_s1k_for_oblique_moments(hi):
    assert G.angular_mode == 'isotropic' and G.w_hi_deg_s == .05
    g = replace(G, angular_mode='isotropic', w_hi_deg_s=hi)
    for m in ([0., 0.], [.6, .8], [-2., 3.], [19., -3.], [-50., -90.]):
        expected = CI.smooth_sat(g.k_m*CI.deadband(m, g.mom_deadband_nmm),
                                 g.angular_rate_cap(np.linalg.norm(m)))
        np.testing.assert_array_equal(CI.angular_velocity(g, m, [1., 0., .1])[0], expected)
        c = CI.Controller(g, initial_depth_mm=3.)
        c.observe([0., 0., 0.], np.r_[m, 0.])
        np.testing.assert_array_equal(c.command()['d_rotvec_deg'], expected*g.period_s)


@pytest.mark.parametrize('kwargs', [dict(k_rot_weak_nmm_deg=0), dict(k_rot_weak_nmm_deg=float('nan')),
    dict(k_rot_stiff_nmm_deg=-1), dict(weak_deadband_nmm=-.1), dict(weak_w_lo_deg_s=0),
    dict(weak_w_hi_deg_s=.01), dict(weak_w_hi_deg_s=float('inf')), dict(weak_m_lo_nmm=-1),
    dict(weak_m_hi_nmm=.5), dict(angular_mode='bad'), dict(dt=float('inf')), dict(substeps=1.5)])
def test_invalid_grip_settings(kwargs):
    with pytest.raises(ValueError):
        replace(G, **kwargs).validate()


@pytest.mark.parametrize('axis', [[0., 0., 1.], [float('nan'), 1., 0.], [1., 0.]])
def test_invalid_grip_projection(axis):
    with pytest.raises(ValueError):
        CI.grip_basis(axis)


def test_anisotropic_linear_spring_converges_without_pivot_reversal():
    g = CI.Gains(angular_mode='grip')
    k = np.array([g.k_rot_stiff_nmm_deg, g.k_rot_weak_nmm_deg])
    theta = np.array([.06, -.15])
    c = CI.Controller(g, initial_depth_mm=3.)
    for _ in range(400):
        for _ in range(g.substeps):
            c.observe([0., 0., 0.], np.r_[-k*theta, 0.])
        cmd = c.command()
        theta += cmd['d_rotvec_deg']
        assert theta[0] >= -1e-10 and theta[1] <= 1e-10
        assert np.linalg.norm(cmd['cum_rotvec_deg']) <= 1.+1e-12
    assert np.all(np.abs(k*theta) <= [g.mom_deadband_nmm+1e-8, g.weak_deadband_nmm+1e-8])


def test_grip_rate_norm_clip_and_deadband_reporting():
    c = CI.Controller(CI.Gains(angular_mode='grip'), initial_depth_mm=3.)
    c.observe([0., 0., 0.], [0., .75, 0.])
    cmd = c.command()
    assert not cmd['mom_in_deadband'] and cmd['d_rotvec_deg'][1] > 0
    for _ in range(200):
        c.observe([0., 0., 0.], [100., 100., 0.])
        cmd = c.command()
        assert np.linalg.norm(cmd['cum_rotvec_deg']) <= 1.+1e-12


def test_lab_cli_constructs_grip_gains_and_legacy_modes_without_isaac():
    import argparse
    tree = ast.parse((Path(__file__).resolve().parents[1]/'hdmi_gates/hdmi_lab.py').read_text())
    parser = argparse.ArgumentParser()
    env = dict(parser=parser, CI=CI, dt=CI.DT)
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if (getattr(call.func, 'attr', '') == 'add_argument' and call.args
                    and isinstance(call.args[0], ast.Constant)
                    and call.args[0].value.startswith(('--compliant-', '--skill-compliant-'))):
                exec(compile(ast.Module(body=[node], type_ignores=[]), '<cli>', 'exec'), env)
    push = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'compliant_push')
    gain_stmt = next(n for n in push.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'g' for t in n.targets))
    for flags, weak, mode, hi in [([], 40., 'isotropic', .05),
            (['--compliant-angular-mode', 'grip', '--compliant-k-rot-weak-nmm-deg', '20'], 20., 'grip', .05),
            (['--compliant-force-schedule', 'constant'], 40., 'isotropic', .05),
            (['--compliant-f-lo-n', '1.5', '--compliant-f-tau-s', '1',
              '--compliant-f-progress-scale-mm-s', '.2'], 40., 'isotropic', .05),
            (['--compliant-angular-mode', 'isotropic', '--compliant-w-hi-deg-s', '.30'], 40., 'isotropic', .30)]:
        env['args'] = parser.parse_args(flags)
        exec(compile(ast.Module(body=[gain_stmt], type_ignores=[]), '<gains>', 'exec'), env)
        g = env['g']
        assert g.k_rot_weak_nmm_deg == weak and g.angular_mode == mode and g.w_hi_deg_s == hi
        assert g.force_schedule == env['args'].compliant_force_schedule
        assert g.f_lo_n == env['args'].compliant_f_lo_n
        assert g.f_tau_s == env['args'].compliant_f_tau_s
        assert g.f_progress_scale_mm_s == env['args'].compliant_f_progress_scale_mm_s


def test_launcher_cli_passes_new_flags_without_launch(monkeypatch, capsys):
    import json
    import skill_s1d_compliant_run as launcher
    monkeypatch.setattr(launcher, 'run_condition', lambda *a, **kw: pytest.fail('dry run launched a process'))
    monkeypatch.setattr(sys, 'argv', ['launcher', '--dry-run', '--conditions', 'o0.5_d270_t0',
        '--video-every', '4', '--output-root', 'var/hdmi_gates/skill/s1b_runs/s1l_compliant',
        '--extra-lab-args', '--compliant-k-rot-weak-nmm-deg', '20', '--compliant-angular-mode', 'grip'])
    launcher.main()
    row = json.loads(capsys.readouterr().out)
    assert row['directory'].endswith('s1l_compliant/dhat_default/o0.5_d270_t0')
    assert row['extra_args'][-6:] == ['--video-every', '4', '--compliant-k-rot-weak-nmm-deg', '20',
                                     '--compliant-angular-mode', 'grip']

# S1M: progress-scheduled force, with exact fixed-reference compatibility.
def test_progress_force_reference_decays_recovers_and_is_slew_bounded():
    c = CI.Controller()
    assert c.g.force_schedule == 'progress'
    assert c.g.angular_mode == 'isotropic' and c.g.w_hi_deg_s == .05
    refs = [c.progress_force_reference_n]
    for _ in range(160):
        c.progress_force_schedule(3., 0., c.g.rim_window_s)
        refs.append(c.progress_force_reference_n)
    assert np.all(np.diff(refs) < 0) and refs[-1] == pytest.approx(c.g.f_lo_n, abs=.001)
    assert refs[20] < 2.
    for _ in range(160):
        c.progress_force_schedule(3., .3, c.g.rim_window_s)
        refs.append(c.progress_force_reference_n)
    assert np.all(np.diff(refs[160:]) > 0) and refs[-1] == pytest.approx(3., abs=.001)
    assert max(abs(np.diff(refs))) <= c.g.f_rate_n_s*c.g.period_s
    assert min(refs) > 1. and max(refs) <= 3.


def test_force_schedule_preserves_free_air_and_requires_a_progress_window():
    c = CI.Controller()
    for _ in range(100):
        c.progress_force_schedule(0., 0., .5)
    assert c.progress_force_reference_n == 3. and c.progress_force_weight == 0.
    c.progress_force_schedule(3., 0., 0.)
    assert c.progress_force_reference_n == 3.
    c.progress_force_schedule(3., 0., .25)
    assert 0 < c.progress_force_weight < 1.


@pytest.mark.parametrize('rate,load,span', [(0., 0., .5), (.1, 3., .5), (.15, 3., .5),
                                          (0., 1.25, .5), (0., 3., 0.), (0., 3., .5)])
def test_force_schedule_continuity_at_progress_load_and_window_boundaries(rate, load, span):
    for axis in range(3):
        outs = []
        for sign in [-1, 1]:
            values = [rate, load, span]
            values[axis] += sign*1e-8
            r, f, t = values
            c = CI.Controller()
            c.progress_force_schedule(f, r*max(t, c.g.period_s), t)
            outs.append([c.progress_force_reference_n, c.progress_force_weight])
        assert np.max(np.abs(np.diff(outs, axis=0))) < 1e-6


@pytest.mark.parametrize('settings', [dict(force_schedule='bad'), dict(f_lo_n=1.), dict(f_lo_n=.5),
    dict(f_lo_n=3.1), dict(f_lo_n=float('nan')), dict(f_tau_s=0.), dict(f_tau_s=float('inf')),
    dict(f_rate_n_s=-1.), dict(f_rate_n_s=float('nan')), dict(f_progress_lo_mm_s=-.01),
    dict(f_progress_lo_mm_s=float('inf')), dict(f_progress_scale_mm_s=0.),
    dict(f_progress_scale_mm_s=float('nan'))])
def test_invalid_progress_force_settings(settings):
    with pytest.raises(ValueError):
        replace(G, **settings).validate()


def test_reduced_working_load_keeps_rim_moment_evidence_and_unload_distinct():
    def rim_confidence(load):
        c = CI.Controller(initial_depth_mm=-.5)
        c.t = .5
        c.cum_axial_mm = .025
        c.rim_progress = [(t, .025*(t/.5)) for t in np.arange(0., .5, G.period_s)]
        c.progress_force_reference_n = load
        return c.rim_schedule(np.array([0., 0., load]), np.array([2.*load, 0., 0.]))[2]
    assert rim_confidence(G.f_lo_n) == pytest.approx(rim_confidence(3.))
    assert rim_confidence(G.f_lo_n) > 0
    c = CI.Controller(initial_depth_mm=-.5)
    c.progress_force_reference_n = c.force_reference_n = G.f_lo_n
    c.t = .5
    c.rim_progress = [(t, 0.) for t in np.arange(0., .55, G.period_s)]
    for cmd in run(c, lambda: ([0., 0., G.f_lo_n], [0., 0., 0.]), 60):
        if cmd['terminal']:
            break
    assert cmd['event'] == 'rim_edge' and not cmd['unloading']
    assert cmd['force_reference_N'] > 1. > G.unload_ref_n


def test_default_force_relaxes_real_spring_with_stored_integral_without_unload_latch():
    c = CI.Controller(initial_depth_mm=3.)
    c.axial.integral = G.v_int_max_mm_s/G.ki_f  # worst stored preload
    fz, forces = 3., []
    for _ in range(240):
        cmd = next(run(c, lambda: ([0., 0., fz], [0., 0., 0.]), 1))
        fz = max(0., fz+CI.K_AX_N_PER_MM*cmd['d_axial_into_mm'])
        forces.append(fz)
        assert not cmd['unloading'] and cmd['event'] != 'saturated_misalign'
    assert forces[100] < 1.5 and forces[-1] == pytest.approx(G.f_lo_n, abs=.01)
    assert cmd['force_reference_N'] > 1.


def test_default_reduced_force_does_not_mask_saturation_or_recharge_after_latch():
    c = CI.Controller(initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    c.progress_force_reference_n = c.force_reference_n = G.f_lo_n
    fz = G.f_lo_n
    for _ in range(160):
        cmd = next(run(c, lambda: ([1.8, 0., fz], [1.5*fz, 0., 0.]), 1))
        fz = max(0., fz+CI.K_AX_N_PER_MM*cmd['d_axial_into_mm'])
        if cmd['terminal']:
            break
    assert cmd['event'] == 'saturated_misalign' and cmd['f_filt_N'][2] <= 1.
    assert cmd['force_reference_N'] < G.f_lo_n and cmd['lateral_force_N'] > 1.
    for _ in range(100):
        c.progress_force_schedule(0., .5, .5)  # recovery request cannot overrule latched unload
        c.observe([0., 0., .5], [0., 0., 0.])
        cmd = c.command()
    assert cmd['unloading'] and cmd['force_reference_N'] == pytest.approx(.5, abs=1e-6)


def test_default_can_advance_through_low_friction_and_recovers_high_reference():
    model = Axial(z_arm=1./36.36, floor=9., f_slide=1.)
    c = CI.Controller(initial_depth_mm=3.)
    advancing_refs = []
    for cmd in run(c, lambda: ([0., 0., model.force()], np.zeros(3)), 800):
        model.z += cmd['d_axial_into_mm']
        model.force()
        if 2. < model.plug < 8.:
            advancing_refs.append(cmd['force_reference_N'])
        if model.plug >= 9.:
            break
    assert model.plug == pytest.approx(9.) and min(advancing_refs) > 2.99


def test_default_reports_handover_for_friction_above_reduced_working_force():
    # A deliberate model limitation: 2.5 N static friction exceeds F_lo.
    # The former constant-reference model still seats (historical test above).
    model, c = RimEdgeModel(.2), CI.Controller()
    for cmd in run(c, model.sense, 200):
        model.advance(cmd)
        if cmd['terminal']:
            break
    assert cmd['event'] == 'rim_edge' and model.ax.plug < 9.


def test_constant_force_mode_matches_pre_s1m_golden_unload_trajectory():
    c = CI.Controller(replace(G, force_schedule='constant'), initial_depth_mm=3.)
    c.cum_xy[:] = [.3, 0.]
    # Captured from the pre-S1M Controller; each row is reference, integral,
    # cumulative advance, saturation evidence, rim evidence and event.
    golden = {
        0: ([2.9976902551231936, -.00011548724384031762, -.000017539624438799855, .05, 0.], None),
        19: ([1.4462069707140757, -.2977261636723867, -.09184201280871807, 1., 0.], None),
        39: ([.5036404863282558, -.43789345189171347, -.4339805856038509, 2., 0.], 'saturation_unload'),
        79: ([.5000000058961199, -.03529739160480024, -.6730172546880994, 4., 0.], 'saturated_misalign')}
    for i in range(80):
        for _ in range(G.substeps):
            c.observe([.2, 0., 3. if i < 50 else .7], [10., 0., 0.])
        cmd = c.command()
        if i in golden:
            expected, event = golden[i]
            np.testing.assert_allclose([cmd[k] for k in ('force_reference_N', 'axial_integral_Ns',
                'cum_axial_into_mm', 'saturated_evidence_s', 'rim_evidence_s')], expected, rtol=0, atol=1e-14)
            assert cmd['event'] == event and cmd['progress_force_reference_N'] == 3.


def s1m_saved_rows(duration_s=4.):
    rows = []
    for index, t in enumerate(np.arange(0., duration_s+.001, G.period_s)):
        rows.append(dict(time_s=100.+t, step=6000+index*6, phase='push',
            truth_inhand_rotvec_deg=[0., -.05*t, 0.], truth_min_tip_depth_mm=-.5+.02*t,
            compliant=dict(update=index+1, tip_depth_est_mm=-.5+.02*t,
                f_filt_N=[0., 0., 3.], m_filt_Nmm=[0., 0., 0.],
                cum_axial_into_mm=.02*(t+G.period_s), d_axial_into_mm=.02*G.period_s,
                cum_lateral_mm=[0., 0.], d_lateral_mm=[0., 0.],
                cum_rotvec_deg=[0., 0.], d_rotvec_deg=[0., 0.])))
    return rows


def test_s1m_evidence_measures_rates_and_separates_pushes():
    import skill_s1m_replay as replay
    rows = s1m_saved_rows(2.)
    episode = dict(trace=rows+[{**r, 'time_s': r['time_s']+10., 'step': r['step']+1200} for r in rows])
    windows = replay.push_windows(episode)
    assert len(windows) == 4 and {w['push'] for w in windows} == {0, 1}
    for w in windows:
        assert w['region'] == 'rim' and w['force_n'] == 3.
        assert w['pivot_y_deg_s'] == pytest.approx(-.05)
        assert w['depth_progress_mm_s'] == pytest.approx(.02)
        assert w['command_progress_mm_s'] == pytest.approx(.02)


@pytest.mark.parametrize('mode', ['commands', 'recorded_motion'])
def test_s1m_open_loop_records_reference_and_supervisor_timing_without_simulator(mode):
    import skill_s1m_replay as replay
    rows = s1m_saved_rows()
    old = replay.replay(rows, replace(G, force_schedule='constant'), mode)
    new = replay.replay(rows, G, mode)
    assert len(new['trajectory']) == len(rows)
    assert old['min_progress_reference_N'] == 3.
    assert G.f_lo_n <= new['min_progress_reference_N'] < 1.5
    assert new['end_reference_N'] > 1.  # no real unloading on frozen high-force samples
    assert replay.timing_delta(old, old)['terminal_s']['comparison'] in ('same', 'absent in both')
