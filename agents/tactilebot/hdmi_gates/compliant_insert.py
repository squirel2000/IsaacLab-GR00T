"""Pure control law for the S1(d) force/torque-compliant HDMI insertion.

No simulator imports; hdmi_lab.py wires it behind ``--skill-insert-mode compliant``
(default ``stiff`` keeps the old straight push). Units: mm, N, N*mm, deg, s.

Continuous hybrid force/position (admittance) control
------------------------------------------------------
Every control update all three channels run simultaneously; there are no
feed/hold/back-off modes in the normal path:

  axial    v_ax  = sat(Kp_F e + Ki_F I, v_max),  e = F_ref - F_ax,  I = int e dt (anti-windup)
  lateral  v_lat = sat(-K_f F_tool_xy) = sat(+K_f f_env_xy)
  angular  w     = w_m * sat(+K_m m_env_xy), about the plug tip

S1(e): w_m smoothly fades near a loaded, stalled rim with exhausted lateral
capture or a persistent eccentric moment. Depth is a fixed free-air calibration
plus commanded travel, never live plug truth. Axial/lateral admittance stays
active; sustained evidence hands over as ``rim_edge`` to the existing oracle.

The lateral force and tip moment go TOWARD zero, not exactly to zero: both
pass through a continuous deadband (``deadband``: zero inside, |e| - delta
outside), so the arm stops correcting once inside the tolerance.
  delta_F = 0.05 N, delta_M = 1.0 N*mm. Free-space noise of the filtered pad
  wrench (18 hold segments, S1(b) withdraw + tiltfix traces, linear detrend):
  sigma_F <= 0.001 N, sigma_M <= 0.032 N*mm per axis -> 3 sigma = 0.003 N /
  0.095 N*mm (the floor). In contact during the stiff 1 mm/s descent
  (depth 3-8 mm, 18 segments, minus a 0.25 s moving mean) the fast
  fluctuation is larger: median per-axis sigma_F (0.004, 0.022) N, sigma_M
  (0.55, 0.15) N*mm, vector 0.022 N / 0.57 N*mm. The defaults sit >= 15x
  above the free-space 3 sigma and ~2 sigma of the in-contact fluctuation
  (which the slower compliant feed should reduce). CLI-tunable.
The axial loop has no deadband (it tracks F_ref).

``sat`` is a smooth, direction-preserving tanh saturation; the per-run totals
(0.3 mm lateral, 1 deg rotation) are hard SAFETY clips only. The arm update is
composed each step with ``rotate_pose_about_point`` (pivot = current tip):
p_goal = pivot + R_d (p_cmd - pivot), R_goal = R_d R_cmd, then the translation.

The slip monitor only reports (or explicitly aborts). S1(i) adds a sustained
authority-exhaustion supervisor that smoothly reduces feed and unloads before
handover, independently of estimated depth. A flat rim stall can now supply
rim evidence even when its moment is small.

S1(k): the tanh angular rate cap is C1-scheduled on filtered |M_xy|,
0.05 -> 0.30 deg/s over 3 -> 14 N*mm. The 1 deg total safety clip and
supervisors remain unchanged. K_m = 0.01875 and T = 0.05 retain the nominal
0.3 error-fraction bound; a dense derivative check also bounds the default
scheduled law by 0.3 (3 -> 12 slightly exceeds it). This is a linear-grasp
model check, not a stability guarantee for changing wall contacts. Equal
low/high caps reproduce the old constant-rate law exactly.

S1(l): optional grip angular feedback is per grip axis (commanded nominal plug-y
is weak). Project hole-xy moment into [stiff, weak], apply scalar continuous
deadbands and tanh caps, then project back. Gains use the actual command period
and effective stiffness [320, 40] N*mm/deg, so each k*K*T = 0.3. Weak cap uses
the S1K smoothstep shape over 0.5..3.5 N*mm, 0.05..0.30 deg/s; stiff cap defaults
to S1J's constant 0.05. The shared 1 deg norm clip and supervisors are unchanged.
The bound is nominal/secant, not a contact stability guarantee or a universal
differential bound for user-selected schedules. Isotropic mode plus high cap
0.30 reproduces S1K; high cap 0.05 reproduces S1J. S1L-revert restores the
default to isotropic with a constant 0.05 deg/s cap (S1J); grip remains opt-in.

S1(m): the default axial reference is progress-scheduled. A mature 0.5 s
commanded-progress window below 0.10 mm/s under load smoothly lowers it toward
1.25 N; progress above 0.15 mm/s restores 3 N. The reference has a 0.75 s time
constant and smooth 2 N/s slew limit. Stored integral authority fades during a
loaded stall. Rim evidence follows the working reference (excess load still
counts) and uses the same force-normalized eccentric signature as saturation.
The latched unload retains priority and targets 0.5 N; the working floor stays
above its existing <=1 N completion threshold. ``force_schedule='constant'``
bypasses all S1M changes and exactly reproduces S1J. Commanded advance includes
grasp deformation, so this signal cannot prove actual plug progress. Reducing
force can stall sliding against friction above the new working floor.

Sensor model and sign convention
--------------------------------
The only control input is the SUMMED attachment wrench of both gel pads
(``get_attachment_wrench``: contact force/torque ON the gel, world frame, torque
about each gel's attachment origin), i.e. what a wrist F/T plus tactile pads
would give. ``wrench_at_tip`` moves it to the estimated plug tip and rotates it
into the hole frame. For a quasi-static plug (gel inertia neglected, weight
tared) the wrench the plug puts on the gels equals the wrench the ENVIRONMENT
puts on the plug, so the inputs are ``f_env`` [N] / ``m_env`` [N*mm about the
tip]. Checked on saved S1(c) traces: near the hole's -x wall the pads read +x;
pushing down reads +z (hole z points out of the hole), so F_ax = f_env_z is the
compressive axial force. F_tool = -f_env is the force the plug exerts on the
wall; the lateral/angular laws above are the same in either convention.

Gain derivation (``var/hdmi_gates/skill/s1d_compliant_design.md``)
-------------------------------------------------------------------
Quasi-static stiffness seen through the grasp, from the 51 traces in
``s1c_entry_evidence.json`` (snapshots first_5N/7N/10N/20N vs the entry
reference = ELASTIC loading on the rim, before the in-hole creep):
  lateral  |dF_xy| / |d inhand_xy|   medians 23.2 / 24.5 / 24.5 / 23.1 -> k_lat = 24 N/mm
  rotation |dM_xy| / |d inhand_rot|  medians 280 / 334 / 334 / 318      -> k_rot = 320 N*mm/deg
  axial    dF_z / d inhand_z         medians 41.3 / 41.0 / 40.6 / 39.7  -> k_ax  = 40 N/mm
(The in-hole ratios, 5-9 N/mm and 40-80 N*mm/deg, include irreversible creep;
using the higher elastic values is the conservative choice for stability.)
dt = 1/120 s (clean51_force: physical 120 Hz, one control step per physics
step); one update every 6 steps, T = 0.05 s; EMA tau = 0.025 s.
Loop gain per update lambda = k * K * T = 0.3 for every channel:
  Kp_F = 0.3 / (40 * 0.05) = 0.15 mm/s/N     Ki_F = Kp_F / 4 s, |Ki_F I| <= 0.3 mm/s
  K_f  = 0.3 / (24 * 0.05) = 0.25 mm/s/N     K_m  = 0.3 / (320 * 0.05) = 0.01875 deg/s/(N*mm)
Sampled loop (EMA per sim step, command per update) on a linear spring,
``stability_margin``: nominal poles 0.27 / 0.66 (real -> monotone, no
overshoot); poles turn complex (|p| = 0.42, still well damped) above 1.4x the
estimated stiffness; unstable only above 9.5x. The axial integral (time 4 s,
authority 0.3 mm/s) only lets the feed keep moving against wall friction
below F_ref (P alone would crawl at Kp (F_ref - F_fric)); on a linear contact
model it overshoots F_ref by 3 % from the 1 N contact start, 14 % from a
0.2 mm free-air gap, and to 4.8 N when the plug slides onto the floor (tests).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

try:
    from . import skill_policy as SP
except ImportError:  # pragma: no cover - script/test import path
    import skill_policy as SP

DT = 1. / 120.  # [s] task_config/clean51_force.yml: physical 120 Hz; hdmi_lab steps once per control step
K_LAT_N_PER_MM = 24.  # elastic, see module docstring
K_ROT_NMM_PER_DEG = 320.
K_AX_N_PER_MM = 40.
LOOP_GAIN = .3  # fraction of the error removed per update at the estimated stiffness
PERIOD_S = 6 * DT


@dataclass(frozen=True)
class Gains:
    dt: float = DT
    substeps: int = 6  # sim steps per control update (0.05 s)
    filter_tau_s: float = .025
    contact_n: float = 1.  # approach stops here (first rim contact); handled by the caller
    f_ref_n: float = 3.
    force_schedule: str = "progress"  # progress | constant (exact S1J axial reference)
    f_lo_n: float = 1.25  # above the existing <=1 N unloaded threshold
    f_tau_s: float = .75
    f_rate_n_s: float = 2.  # smooth reference slew bound, including recovery
    f_progress_lo_mm_s: float = .1
    f_progress_scale_mm_s: float = .05  # full recovery at .1 + .05 mm/s
    kp_f: float = LOOP_GAIN / (K_AX_N_PER_MM * PERIOD_S)  # [mm/s per N]
    ki_f: float = LOOP_GAIN / (K_AX_N_PER_MM * PERIOD_S) / 4.  # [mm/s per N*s], integral time 4 s
    v_max_mm_s: float = 1.
    v_int_max_mm_s: float = .3  # integrator authority |Ki I| (anti-windup clamp)
    k_f: float = LOOP_GAIN / (K_LAT_N_PER_MM * PERIOD_S)  # [mm/s per N]
    lat_deadband_n: float = .05  # continuous deadband on |F_xy|; >> 3 sigma free-space noise, see docstring
    v_lat_max_mm_s: float = .06
    lat_total_cap_mm: float = .3
    k_m: float = LOOP_GAIN / (K_ROT_NMM_PER_DEG * PERIOD_S)  # [deg/s per N*mm]
    mom_deadband_nmm: float = 1.  # continuous deadband on |M_xy|
    w_max_deg_s: float = .05  # low-moment cap; retained for old callers
    w_hi_deg_s: float = .05
    w_m_lo_nmm: float = 3.
    w_m_hi_nmm: float = 14.
    angular_mode: str = "isotropic"  # S1J default; grip remains opt-in
    k_rot_weak_nmm_deg: float = 40.  # saved loading upper envelope ~36, rounded up
    k_rot_stiff_nmm_deg: float = 320.
    weak_deadband_nmm: float = .5
    weak_w_lo_deg_s: float = .05
    weak_w_hi_deg_s: float = .30
    weak_m_lo_nmm: float = .5
    weak_m_hi_nmm: float = 3.5
    rot_total_cap_deg: float = 1.
    # supervisory monitors (report or abort; never part of the control law)
    slip_signal: str = "moment"  # moment | marker | both
    slip_action: str = "report"  # report | abort
    slip_moment_nmm: float = 6.
    slip_hold_s: float = 1.
    slip_marker_px_s: float = .15
    stall_s: float = 8.  # axial progress < stall_mm over this window -> 'feed_stall' (terminal)
    stall_mm: float = .05
    rim_window_s: float = .5
    rim_progress_mm: float = .03  # commanded advance over the short window
    rim_force_band_n: float = .5
    rim_depth_mm: float = .2  # estimated depth below the top; excludes in-hole contact
    rim_moment_nmm: float = 3.  # confidence ramps from this to twice this moment
    rim_hold_s: float = 1.  # integrated confidence before handing off
    rim_gain_tau_s: float = .15
    rim_stall_mm: float = .02  # strong no-progress evidence even with small/zero moment
    saturated_hold_s: float = 1.5
    saturated_progress_mm: float = .15  # slow advance over rim_window_s, independent of depth
    unload_ref_n: float = .5

    @property
    def period_s(self):
        return self.dt * self.substeps

    def updates(self, seconds):
        return max(1, int(round(seconds / self.period_s)))

    def validate(self):
        if not (np.isfinite(self.dt) and self.dt > 0 and isinstance(self.substeps, int)
                and self.substeps >= 1 and np.isfinite(self.filter_tau_s) and self.filter_tau_s >= 0):
            raise ValueError("need dt > 0, substeps >= 1, tau >= 0")
        if not 0 < self.contact_n <= self.f_ref_n:
            raise ValueError("need 0 < contact <= F_ref")
        if self.slip_signal not in ("moment", "marker", "both") or self.slip_action not in ("report", "abort"):
            raise ValueError("slip_signal moment|marker|both, slip_action report|abort")
        pos = [self.kp_f, self.v_max_mm_s, self.k_f, self.v_lat_max_mm_s, self.lat_total_cap_mm, self.k_m,
               self.w_max_deg_s, self.rot_total_cap_deg, self.slip_moment_nmm, self.slip_hold_s, self.stall_s,
               self.stall_mm, self.rim_window_s, self.rim_progress_mm, self.rim_force_band_n,
               self.rim_depth_mm, self.rim_moment_nmm, self.rim_hold_s, self.rim_gain_tau_s,
               self.rim_stall_mm, self.saturated_hold_s, self.saturated_progress_mm, self.unload_ref_n]
        if not all(np.isfinite(c) and c > 0 for c in pos) or not (np.isfinite(self.ki_f) and self.ki_f >= 0):
            raise ValueError("gains, limits and thresholds must be finite and positive (Ki >= 0)")
        if not all(np.isfinite(d) and d >= 0 for d in (self.lat_deadband_n, self.mom_deadband_nmm)):
            raise ValueError("deadbands must be finite and nonnegative")
        if not self.unload_ref_n < min(1., self.f_ref_n):
            raise ValueError("unload reference must be below 1 N and F_ref")
        if self.force_schedule not in ("progress", "constant"):
            raise ValueError("force_schedule must be progress|constant")
        if not (np.isfinite(self.f_lo_n) and 1. < self.f_lo_n <= self.f_ref_n
                and all(np.isfinite(v) and v > 0 for v in
                        (self.f_tau_s, self.f_rate_n_s, self.f_progress_scale_mm_s))
                and np.isfinite(self.f_progress_lo_mm_s) and self.f_progress_lo_mm_s >= 0):
            raise ValueError("need 1 N < F_lo <= F_ref, positive finite tau/rate/progress scale and progress low >= 0")
        if not (np.isfinite(self.w_hi_deg_s) and self.w_hi_deg_s >= self.w_max_deg_s
                and np.isfinite(self.w_m_lo_nmm) and self.w_m_lo_nmm >= 0
                and np.isfinite(self.w_m_hi_nmm) and self.w_m_hi_nmm > self.w_m_lo_nmm):
            raise ValueError("need finite w_hi >= w_lo > 0 and M_hi > M_lo >= 0")
        if self.angular_mode not in ("grip", "isotropic"):
            raise ValueError("angular_mode must be grip|isotropic")
        values = (self.k_rot_weak_nmm_deg, self.k_rot_stiff_nmm_deg, self.weak_w_lo_deg_s)
        if not all(np.isfinite(v) and v > 0 for v in values):
            raise ValueError("grip stiffnesses and low rate cap must be finite and positive")
        if not (np.isfinite(self.weak_deadband_nmm) and self.weak_deadband_nmm >= 0
                and np.isfinite(self.weak_w_hi_deg_s) and self.weak_w_hi_deg_s >= self.weak_w_lo_deg_s
                and np.isfinite(self.weak_m_lo_nmm) and self.weak_m_lo_nmm >= 0
                and np.isfinite(self.weak_m_hi_nmm) and self.weak_m_hi_nmm > self.weak_m_lo_nmm):
            raise ValueError("invalid weak-axis deadband or rate schedule")
        return self

    @property
    def grip_k_m(self):
        """[stiff, weak] gains: k_axis * K_axis * actual update period = 0.3."""
        return LOOP_GAIN / (np.array([self.k_rot_stiff_nmm_deg, self.k_rot_weak_nmm_deg]) * self.period_s)

    def weak_rate_cap(self, moment_nmm):
        u = np.clip((moment_nmm - self.weak_m_lo_nmm) /
                    (self.weak_m_hi_nmm - self.weak_m_lo_nmm), 0., 1.)
        return float(self.weak_w_lo_deg_s + (self.weak_w_hi_deg_s - self.weak_w_lo_deg_s) * u*u*(3.-2.*u))

    def angular_rate_cap(self, moment_nmm):
        """C1 monotone cap on the filtered pre-deadband |M_xy|.

        K_m is unchanged: |delta theta|/|M_eff| <= K_m*T, hence the
        nominal error-fraction bound remains 0.3. This is a secant bound,
        not a bound on the derivative of the scheduled nonlinear law.
        """
        u = np.clip((moment_nmm - self.w_m_lo_nmm) /
                    (self.w_m_hi_nmm - self.w_m_lo_nmm), 0., 1.)
        return float(self.w_max_deg_s + (self.w_hi_deg_s - self.w_max_deg_s) * u*u*(3.-2.*u))


class LowPass:
    """First-order EMA per sample: y += a (x - y), a = dt / (tau + dt); first sample initialises."""

    def __init__(self, tau_s, dt):
        self.a = 1. if tau_s <= 0 else dt / (tau_s + dt)
        self.y = None

    def update(self, x):
        x = np.asarray(x, dtype=float)
        if not np.all(np.isfinite(x)):
            raise ValueError("non-finite sensor sample")
        self.y = x.copy() if self.y is None else self.y + self.a * (x - self.y)
        return self.y.copy()


def wrench_at_tip(forces_w, torques_w, origins_w, tip_w, R_hole, bias=None):
    """Sum pad wrenches, move them to the tip, express them in the hole frame.

    forces_w [N], torques_w [N*m] about origins_w [m] (world); tip_w [m]; R_hole
    world-from-hole. Returns (f_hole [N], m_hole [N*mm] about the tip), minus an
    optional (f, m) bias taken in free air in the same units/frame.
    """
    tip_w = np.asarray(tip_w, dtype=float)
    f, m = np.zeros(3), np.zeros(3)
    for fi, ti, oi in zip(forces_w, torques_w, origins_w):
        fi = np.asarray(fi, dtype=float)
        f += fi
        m += np.asarray(ti, dtype=float) + np.cross(np.asarray(oi, dtype=float) - tip_w, fi)
    R = np.asarray(R_hole, dtype=float)
    fh, mh = R.T @ f, R.T @ m * 1000.
    if bias is not None:
        fh, mh = fh - bias[0], mh - bias[1]
    return fh, mh


def smooth_sat(v, limit):
    """Direction-preserving tanh saturation: ~identity for |v| << limit, |out| < limit, C-infinity."""
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v * 0. if n < 1e-15 else v * (limit * np.tanh(n / limit) / n)


def deadband(e, width):
    """Continuous vector deadband: e_eff = e * max(|e| - width, 0) / |e|.

    Zero inside the tolerance (no correction on noise, no chatter), continuous
    at the edge, and |e_eff| = |e| - width grows monotonically outside it.
    """
    e = np.asarray(e, dtype=float)
    n = np.linalg.norm(e)
    return e * 0. if n <= width else e * ((n - width) / n)


def total_clip(delta, cumulative, cap):
    """Safety clip: largest part of delta with |cumulative + delta| <= cap (moving back inside is free)."""
    cumulative, delta = np.asarray(cumulative, dtype=float), np.asarray(delta, dtype=float)
    target = cumulative + delta
    n = np.linalg.norm(target)
    if n <= cap or n <= np.linalg.norm(cumulative):
        return delta
    if np.linalg.norm(cumulative) >= cap:
        return np.zeros_like(delta)
    return target * (cap / n) - cumulative


def grip_basis(weak_hole):
    """Orthonormal hole-xy columns [stiff, weak], from commanded plug-y.

    Discard the axial projection: this controller only commands hole-xy tilt.
    A nearly vertical pivot axis cannot define horizontal grip admittance.
    """
    weak = np.asarray(weak_hole, dtype=float)
    if weak.shape != (3,) or not np.all(np.isfinite(weak)) or np.linalg.norm(weak[:2]) < 1e-6:
        raise ValueError("weak grip axis needs a finite nonzero horizontal projection")
    w = weak[:2] / np.linalg.norm(weak[:2])
    return np.column_stack(([w[1], -w[0]], w))


def angular_velocity(g, moment_xy, weak_hole=(0., 1., 0.)):
    """Continuous angular law; returns hole-xy velocity and per-axis diagnostics.

    Isotropic mode exactly retains S1J/K vector deadband and vector tanh cap.
    Grip mode projects BEFORE scalar deadbands, gains, and scheduled tanh caps.
    """
    m = np.asarray(moment_xy, dtype=float)
    B = grip_basis(weak_hole)
    mg = B.T @ m
    if g.angular_mode == "isotropic":
        caps = np.repeat(g.angular_rate_cap(np.linalg.norm(m)), 2)
        v = smooth_sat(g.k_m * deadband(m, g.mom_deadband_nmm), caps[0])
    else:
        caps = np.array([g.angular_rate_cap(abs(mg[0])), g.weak_rate_cap(abs(mg[1]))])
        eff = np.sign(mg) * np.maximum(np.abs(mg) - [g.mom_deadband_nmm, g.weak_deadband_nmm], 0.)
        v = B @ (caps * np.tanh(g.grip_k_m * eff / caps))
    return v, mg, caps, B


class AxialPI:
    """v = sat(Kp e + Ki I, v_max), e = F_ref - F_ax; conditional-integration anti-windup.

    The integrator only accumulates while the unsaturated output is inside the
    linear range or the error drives it back inward, and |Ki I| <= v_int_max.
    """

    def __init__(self, g: Gains):
        self.g, self.integral = g, 0.

    def update(self, f_axial, reference=None):
        g = self.g
        e = (g.f_ref_n if reference is None else reference) - f_axial
        raw = g.kp_f * e + g.ki_f * self.integral
        if abs(raw) < .9 * g.v_max_mm_s or np.sign(e) != np.sign(raw):
            self.integral += e * g.period_s
            if g.ki_f > 0:
                lim = min(g.v_int_max_mm_s, g.v_max_mm_s) / g.ki_f
                self.integral = float(np.clip(self.integral, -lim, lim))
            raw = g.kp_f * e + g.ki_f * self.integral
        return float(smooth_sat([raw], g.v_max_mm_s)[0]), e


def compose_arm_update(p_cmd, R_cmd, tip_in_ee, d_rotvec_deg, d_pos):
    """New arm command: rotate about the current tip, then translate (all in one frame).

    pivot = p_cmd + R_cmd tip_in_ee (rigid-grasp estimate, never re-measured).
    """
    p_cmd, R_cmd = np.asarray(p_cmd, dtype=float), np.asarray(R_cmd, dtype=float)
    pivot = p_cmd + R_cmd @ np.asarray(tip_in_ee, dtype=float)
    p, R = SP.rotate_pose_about_point(p_cmd, R_cmd, pivot, d_rotvec_deg)
    return p + np.asarray(d_pos, dtype=float), R


def stability_margin(loop_gain=LOOP_GAIN, substeps=6, tau_s=.025, dt=DT, stiffness_scale=1.):
    """Spectral radius of the sampled P loop (EMA per sim step, command per update) on a linear spring.

    State [filtered force y, position x]; force F = F0 - k x. Returns rho (< 1 = stable).
    """
    a = 1. if tau_s <= 0 else dt / (tau_s + dt)
    lam = loop_gain * stiffness_scale  # k*K*T in units of the force error
    # one sim step of the filter on e = F0 - kx (F0 irrelevant for stability): y' = (1-a) y + a(-k x)
    # normalise x by k: z = k x. Filter step: y' = (1-a) y - a z. Update: z' = z + lam_y with y the filtered error.
    A = np.array([[1 - a, -a], [0., 1.]])
    Am = np.linalg.matrix_power(A, substeps)
    B = np.array([[1., 0.], [lam, 1.]])  # z += lam * y (moving with the push reduces the force)
    return float(max(abs(np.linalg.eigvals(B @ Am))))


def trend_slope(t, y):
    """Least-squares slope dy/dt."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    if len(t) < 2 or np.ptp(t) <= 0:
        return 0.
    tc = t - t.mean()
    return float(tc @ (y - y.mean()) / (tc @ tc))


class MarkerTrend:
    """Growth rate [px/s] of the mean pad shear while the load is quasi-constant.

    S1(c) shows ~0.27 px per N of ELASTIC shear, so samples are only trended
    when the filtered force stayed within force_band_n over the window.
    """

    def __init__(self, window_s=1., force_band_n=.3):
        self.window_s, self.force_band_n = window_s, force_band_n
        self.samples = []

    def update(self, t, shear_px, force_n):
        if shear_px is None:
            return None
        self.samples.append((t, float(np.linalg.norm(shear_px)), float(force_n)))
        self.samples = [s for s in self.samples if t - s[0] <= self.window_s + 1e-9]
        if len(self.samples) < 3 or t - self.samples[0][0] < .5 * self.window_s:
            return None
        forces = [s[2] for s in self.samples]
        if max(forces) - min(forces) > self.force_band_n:
            return None
        return trend_slope([s[0] for s in self.samples], [s[1] for s in self.samples])


def marker_shear(left_marker, right_marker):
    """Mean shear [px] from two (2, N, 2) marker arrays [initial, current]; None if unusable."""
    shifts = []
    for m in (left_marker, right_marker):
        m = np.asarray(m, dtype=float)
        if m.ndim == 4 and m.shape[0] == 1:
            m = m[0]
        if m.ndim != 3 or m.shape[0] != 2 or m.shape[-1] != 2:
            return None
        shifts.append(np.mean(m[1] - m[0], axis=0))
    return .5 * (shifts[0] - shifts[1])


@dataclass
class SlipMonitor:
    """Supervisory only: counts sustained in-hand-change signals; never alters the control output."""
    g: Gains
    held: int = 0
    triggers: int = 0
    active: bool = False

    def update(self, moment_nmm, marker_rate=None):
        moment = moment_nmm > self.g.slip_moment_nmm
        marker = marker_rate is not None and marker_rate > self.g.slip_marker_px_s
        on = {"moment": moment, "marker": marker, "both": moment or marker}[self.g.slip_signal]
        self.held = self.held + 1 if on else 0
        fired = self.held > self.g.updates(self.g.slip_hold_s) and not self.active
        if fired:
            self.triggers += 1
        self.active = self.held > self.g.updates(self.g.slip_hold_s)
        return fired


class Controller:
    """Call ``observe`` every sim step and ``command`` every ``g.substeps`` steps."""

    def __init__(self, gains: Gains | None = None, initial_depth_mm=0.):
        self.g = (gains or Gains()).validate()
        self.filter = LowPass(self.g.filter_tau_s, self.g.dt)
        self.axial = AxialPI(self.g)
        self.slip = SlipMonitor(self.g)
        self.marker = MarkerTrend()
        self.cum_xy, self.cum_rv = np.zeros(2), np.zeros(2)
        self.cum_axial_mm = 0.
        self.t = 0.
        self.updates = 0
        self.progress = [(0., 0.)]
        self.filtered = None
        self.in_deadband = np.zeros(2, dtype=int)  # updates with lateral / moment inside the deadband
        # Fixed free-air tip calibration + commanded travel only; never plug truth feedback.
        if not np.isfinite(initial_depth_mm):
            raise ValueError("initial estimated depth must be finite")
        self.initial_depth_mm = float(initial_depth_mm)
        self.rim_progress = [(0., 0.)]
        self.rim_evidence_s = 0.
        self.moment_weight = 1.
        self.saturated_evidence_s = 0.
        self.unloading = False
        self.force_reference_n = self.g.f_ref_n
        self.progress_force_reference_n = self.g.f_ref_n
        self.progress_force_weight = 0.
        self.axial_progress_rate_mm_s = 0.

    def progress_force_schedule(self, axial_n, advance_mm, span_s):
        """Smooth reference from the existing commanded-progress window, no truth.

        A mature, loaded, slow window lowers the reference. Free air and resumed
        progress restore it. Tanh slew bounds both decay and recovery; the
        exponential update is monotone for any positive tau/update period.
        Bleed stored PI authority smoothly during stalls so preload cannot mask
        the falling reference. Constant mode bypasses all S1M behavior exactly.
        """
        g, T = self.g, self.g.period_s
        if g.force_schedule == "constant":  # static compatibility flag, not a control switch
            return
        def ramp(x):
            u = float(np.clip(x, 0., 1.))
            return u*u*(3.-2.*u)
        rate = advance_mm / max(span_s, T)
        self.axial_progress_rate_mm_s = rate
        moving = ramp((rate - g.f_progress_lo_mm_s) / g.f_progress_scale_mm_s)
        weight = ramp(span_s/g.rim_window_s) * ramp(axial_n/g.f_lo_n) * (1.-moving)
        target = g.f_ref_n - (g.f_ref_n-g.f_lo_n)*weight
        alpha = 1.-np.exp(-T/g.f_tau_s)
        step = g.f_rate_n_s*T
        self.progress_force_reference_n += step*np.tanh(
            alpha*(target-self.progress_force_reference_n)/step)
        self.progress_force_weight = weight
        self.axial.integral *= np.exp(-T*weight/g.f_tau_s)

    def rim_schedule(self, f, m):
        """Continuous angular gain scheduling; terminal decision is supervisory.

        Near F_ref, little commanded advance near the rim, plus nearly exhausted
        lateral authority, a persistent moment, or stronger flat-stall evidence. Lateral
        admittance remains active so offsets within capture can still slide in.
        """
        g = self.g
        self.rim_progress.append((self.t, self.cum_axial_mm))
        self.rim_progress = [p for p in self.rim_progress if self.t - p[0] <= g.rim_window_s + 1e-9]
        span = self.t - self.rim_progress[0][0]
        advance = self.cum_axial_mm - min(p[1] for p in self.rim_progress)
        self.progress_force_schedule(f[2], advance, span)

        def ramp(x):
            x = float(np.clip(x, 0., 1.))
            return x * x * (3. - 2. * x)

        depth = self.initial_depth_mm + self.cum_axial_mm
        near_force = ramp(1. - abs(f[2] - g.f_ref_n) / g.rim_force_band_n)
        if g.force_schedule == "progress":
            # A loaded stall remains evidence while force is above a falling
            # reference, and after it settles at the lower working reference.
            near_force = ramp(1. - max(self.progress_force_reference_n-f[2], 0.) / g.rim_force_band_n)
        no_progress = ramp(1. - advance / g.rim_progress_mm) * ramp(span / g.rim_window_s)
        at_rim = ramp((g.rim_depth_mm - depth) / (.5 * g.rim_depth_mm))
        lateral_limit = ramp((np.linalg.norm(self.cum_xy) / g.lat_total_cap_mm - .8) / .2)
        # A past visit to the cap alone is not evidence: the current wrench must
        # still request motion outward against the exhausted lateral authority.
        lateral_limit *= ramp(float(np.dot(f[:2], self.cum_xy)) /
                              (g.lat_total_cap_mm * max(g.lat_deadband_n, .05)))
        eccentric = ramp((np.linalg.norm(m[:2]) - g.rim_moment_nmm) / g.rim_moment_nmm)
        if g.force_schedule == "progress":
            equivalent_moment = np.linalg.norm(m[:2])*g.f_ref_n/max(float(f[2]), g.unload_ref_n)
            eccentric = ramp((equivalent_moment-g.rim_moment_nmm)/g.rim_moment_nmm)
        # A flat rim may have a short lever arm and useful lateral authority
        # remaining. Stronger no-progress evidence needs neither moment nor cap.
        flat_stall = ramp(1. - advance / g.rim_stall_mm)
        confidence = near_force * no_progress * at_rim * max(lateral_limit, eccentric, flat_stall)
        self.moment_weight += (1. - confidence - self.moment_weight) * (
            1. - np.exp(-g.period_s / g.rim_gain_tau_s))
        self.rim_evidence_s = max(0., self.rim_evidence_s + g.period_s * (2. * confidence - 1.))
        return depth, advance, confidence, self.rim_evidence_s >= g.rim_hold_s - 1e-9

    def saturation_schedule(self, f_eff, m_eff, advance):
        """Depth-independent exhausted-authority supervisor with smooth unloading.

        Count only a cap that still blocks an outward request, eccentric load,
        and slow commanded advance. Latch after sustained evidence; a saved
        sensor replay can detect the latch but cannot establish unloading.
        """
        g, T = self.g, self.g.period_s
        # M_xy / F_ax is an effective eccentricity [mm] for a quasi-static
        # axial contact. Preserve the original 3..4 N*mm transition at F_ref
        # (default lever arm 1..4/3 mm), but do not erase it by reducing push.
        # Floor at the unload target to bound noise amplification near zero.
        # This is a misalignment signature, not a contact-location estimate:
        # lateral wall reactions can also contribute to the tip moment.
        axial_load = max(float(self.filtered[2]), g.unload_ref_n)
        moment = np.linalg.norm(self.filtered[3:5]) * g.f_ref_n / axial_load
        # Smooth confidence, with full confidence below 0.15 mm/s by default.
        def ramp(x):
            u = float(np.clip(x, 0., 1.))
            return u * u * (3. - 2. * u)
        def blocked(cumulative, effort, cap, deadband):
            return (ramp((np.linalg.norm(cumulative) / cap - .98) / .02) *
                    ramp(np.dot(cumulative, effort) / (cap * max(deadband, .05))))
        exhausted = max(blocked(self.cum_xy, f_eff, g.lat_total_cap_mm, g.lat_deadband_n),
                        blocked(self.cum_rv, m_eff, g.rot_total_cap_deg, g.mom_deadband_nmm))
        confidence = (exhausted * ramp((moment - 3. * g.mom_deadband_nmm) /
                                            max(g.mom_deadband_nmm, 1e-6)) *
                      ramp((g.saturated_progress_mm - advance) / (.5 * g.saturated_progress_mm)))
        self.saturated_evidence_s = max(0., self.saturated_evidence_s + T * (2. * confidence - 1.))
        self.unloading |= self.saturated_evidence_s >= g.saturated_hold_s - 1e-9
        weight = 1. if self.unloading else ramp(self.saturated_evidence_s / g.saturated_hold_s)
        alpha = 1. - np.exp(-T / g.rim_gain_tau_s)
        target = self.progress_force_reference_n * (1. - weight) + g.unload_ref_n * weight
        self.force_reference_n += alpha * (target - self.force_reference_n)
        self.axial.integral *= 1. - alpha * weight
        return confidence, weight

    def observe(self, f_env_hole, m_env_hole_nmm):
        self.filtered = self.filter.update(np.r_[f_env_hole, m_env_hole_nmm])
        return self.filtered

    def command(self, shear_px=None, grip_weak_hole=(0., 1., 0.)):
        if self.filtered is None:
            raise RuntimeError("observe() before command()")
        g, T = self.g, self.g.period_s
        f, m = self.filtered[:3], self.filtered[3:]
        self.updates += 1
        self.t += T
        f_eff, m_eff = deadband(f[:2], g.lat_deadband_n), deadband(m[:2], g.mom_deadband_nmm)
        velocity, grip_m, grip_caps, grip_B = angular_velocity(g, m[:2], grip_weak_hole)
        lat_in, mom_in = not np.any(f_eff), not np.any(m_eff)
        if g.angular_mode == "grip":
            mom_in = bool(np.all(np.abs(grip_m) <= [g.mom_deadband_nmm, g.weak_deadband_nmm]))
        self.in_deadband += np.array([lat_in, mom_in], dtype=int)
        d_xy = total_clip(smooth_sat(g.k_f * f_eff, g.v_lat_max_mm_s) * T, self.cum_xy, g.lat_total_cap_mm)
        depth, advance, confidence, rim_edge = self.rim_schedule(f, m)
        saturation, unload_weight = self.saturation_schedule(f_eff, m_eff, advance)
        v_ax, e = self.axial.update(f[2], self.force_reference_n)
        dz = v_ax * T  # + = into the hole; smoothly reverses during unload
        d_xy *= 1. - unload_weight
        angular_cap = g.angular_rate_cap(np.linalg.norm(m[:2]))
        if g.angular_mode == "grip":
            angular_cap = float(np.linalg.norm(grip_caps))
        d_rv = total_clip(self.moment_weight * velocity * T,
                          self.cum_rv, g.rot_total_cap_deg)
        d_rv *= 1. - unload_weight
        self.cum_xy += d_xy
        self.cum_rv += d_rv
        self.cum_axial_mm += dz
        # ---- supervisory layer (reporting; abort only if configured)
        moment = float(np.linalg.norm(m[:2]))
        rate = self.marker.update(self.t, shear_px, float(np.linalg.norm(f)))
        slip = self.slip.update(moment, rate)
        self.progress.append((self.t, self.cum_axial_mm))
        self.progress = [p for p in self.progress if self.t - p[0] <= g.stall_s + 1e-9]
        stalled = (self.t - self.progress[0][0] >= g.stall_s - 1e-9 and
                   self.cum_axial_mm - min(p[1] for p in self.progress) < g.stall_mm)
        unloaded = self.unloading and f[2] <= 1.
        event = ("saturated_misalign" if unloaded else "saturation_unload" if self.unloading else
                 "rim_edge" if rim_edge else "feed_stall" if stalled else "slip_monitor" if slip else None)
        terminal = unloaded or (not self.unloading and (rim_edge or stalled)) or (slip and g.slip_action == "abort")
        if slip and g.slip_action == "abort":
            event = "slip_monitor"
        return {"update": self.updates, "t_s": self.t, "f_filt_N": f.tolist(), "m_filt_Nmm": m.tolist(),
                "axial_error_N": e, "axial_integral_Ns": self.axial.integral, "v_axial_mm_s": v_ax,
                "d_axial_into_mm": dz, "d_lateral_mm": d_xy.tolist(), "d_rotvec_deg": d_rv.tolist(),
                "cum_axial_into_mm": self.cum_axial_mm, "cum_lateral_mm": self.cum_xy.tolist(),
                "cum_rotvec_deg": self.cum_rv.tolist(), "moment_xy_Nmm": moment, "marker_rate_px_s": rate,
                "lat_in_deadband": lat_in, "mom_in_deadband": mom_in, "angular_rate_cap_deg_s": angular_cap,
                "grip_m_stiff_weak_Nmm": grip_m.tolist(),
                "grip_rate_caps_deg_s": grip_caps.tolist(), "grip_basis_hole_xy": grip_B.tolist(),
                "grip_k_m": g.grip_k_m.tolist(), "angular_mode": g.angular_mode,
                "lat_deadband_fraction": float(self.in_deadband[0] / self.updates),
                "mom_deadband_fraction": float(self.in_deadband[1] / self.updates),
                "slip_signal_active": self.slip.active, "slip_triggers": self.slip.triggers,
                "tip_depth_est_mm": depth, "rim_window_advance_mm": advance,
                "rim_confidence": confidence, "moment_gain_weight": self.moment_weight,
                "rim_evidence_s": self.rim_evidence_s,
                "saturation_confidence": saturation, "saturated_evidence_s": self.saturated_evidence_s,
                "unloading": self.unloading, "force_reference_N": self.force_reference_n,
                "progress_force_reference_N": self.progress_force_reference_n,
                "progress_force_weight": self.progress_force_weight,
                "axial_progress_rate_mm_s": self.axial_progress_rate_mm_s,
                "lateral_force_N": float(np.linalg.norm(f[:2])),
                "saturation_lever_arm_mm": float(np.linalg.norm(m[:2]) / max(float(f[2]), g.unload_ref_n)),
                "event": event, "terminal": bool(terminal)}
