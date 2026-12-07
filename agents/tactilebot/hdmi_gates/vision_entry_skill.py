"""Vision-first vertical HDMI entry. Controller inputs are RGB-D, commands and pad wrench."""

from dataclasses import dataclass
import math

import numpy as np
from scipy.spatial.transform import Rotation

try:
    import compliant_insert as CI
    from fh_prims import Report
    from slide_skill import EntryEvidence
except ImportError:  # package import
    from . import compliant_insert as CI
    from .fh_prims import Report
    from .slide_skill import EntryEvidence


OBSERVATION_MM = (-12., 0., 6.)
CLOSER_MM = (-8., 0., 6.)
FAST_TRANSFER_MM_S = 40.
FAST_LOWER_MM_S = 20.
CAPTURE_SETTLE_S = .20
CAPTURE_SETTLE_TIMEOUT_S = 2.
CAPTURE_HAND_MM = .002
CAPTURE_HAND_DEG = .002
CAPTURE_PAD_N = .15
CAPTURE_PAD_NMM = 4.
# The vision estimator references the xy CAD centroid at the base plane.
TARGET_XY_MM = np.array([0., .40])
SEAT_DEPTH_MM = 9.28  # commanded pivot depth; S7 also requires sustained axial support
SEAT_STALL_BAND_MM = .35
SEAT_FORCE_N = 1.
UNLOAD_AXIAL_N = .15
WITHDRAW_HEIGHT_MM = 3.
WITHDRAW_SPEED_MM_S = 1.
# Set to False to restore the r7 fixed-XY, fixed-attitude pull.
COMPLIANT_WITHDRAW = True
# Axial admittance pull: full WITHDRAW_SPEED_MM_S below WITHDRAW_FREE_N of tension, then linearly to zero at
# WITHDRAW_TENSION_N, so a free plug leaves at 1 mm/s and a stuck one settles at the target tension instead of
# being jerked to the 3 N cap.
WITHDRAW_FREE_N = 1.6
# Below WITHDRAW_FAST_BELOW_N the pull runs at WITHDRAW_FAST_MM_S (a person pulls an HDMI plug out in ~2-5 s);
# between that and WITHDRAW_FREE_N it blends down to WITHDRAW_SPEED_MM_S.
WITHDRAW_FAST_MM_S = 1.5  # r8d: the pad reading lags ~1.1 N per mm/s of hand speed in sim; 3 mm/s alone reads ~3 N
WITHDRAW_FAST_BELOW_N = .8
WITHDRAW_TENSION_N = 2.3
# Above this total load stop pulling and let the lateral/moment compliance relieve the bind; after
# WITHDRAW_EASE_S at this load, ease back down 0.02 mm/s (never push into the floor).
WITHDRAW_SOFT_LOAD_N = 2.5
WITHDRAW_EASE_S = 1.
WITHDRAW_XY_TRAVEL_MM = .20
WITHDRAW_TURN_TRAVEL_DEG = .5  # r8d: moment-following turns triggered an IK jump (6.8 N, 153 N*mm) in sim; keep it small
WITHDRAW_STALL_S = 6.
WITHDRAW_TIMEOUT_S = 25.
# r8c (sim, 2026-11-25): a stuck seated plug answered the first 3 mm/s step with a 2-3 N raw spike and tripped the
# 3 N cap within 2 ticks. Start slowly and ramp: speed <= WITHDRAW_START_MM_S + WITHDRAW_ACCEL_MM_S2 * t, and stay at
# <= WITHDRAW_SPEED_MM_S until the plug has come up WITHDRAW_BREAKAWAY_MM.
WITHDRAW_START_MM_S = .2
WITHDRAW_ACCEL_MM_S2 = 1.5
WITHDRAW_BREAKAWAY_MM = 1.
# r8d: after the plug is out the tared reading keeps a ~0.4 N bias (tare drift; socket force 0 in sim), so the
# clearance hold accepts residual load below this instead of the 0.15 N unload threshold.
WITHDRAW_CLEAR_RESIDUAL_N = .8
FREE_DEPTH_MM = .30
FREE_PERIODS = 3
INSERT_TARGET_N = 1.5
INSERT_SPEED_MM_S = .5
FEED_STOP_N = 2.5
STALL_S = .75
FORCE_N = .5
# Head is coarse only (F2b-2: ~0.96 mm error under +-1 px intrinsics); wrist gross outliers are >= several mm.
HEAD_WRIST_AGREE_MM = 2.
# Consecutive-frame agreement targets gross outliers (mm-level); 0.5 mm depth noise alone moves yaw up to ~0.67 deg (F2b-2).
FRAME_AGREE_MM, FRAME_AGREE_DEG = .2, .8
CAP_N = 3.
# The F1 gate limits RIM force (<= 3 N). Deep in the hole the F1 seated runs needed up to 2.6 N to reach the seat
# (F2e smoke jammed at 8.86 mm with the 2.5 N feed stop; seat needs >= 9.26 mm). In-hole insertion may use more force.
IN_HOLE_DEPTH_MM = 2.
IN_HOLE_CAP_N = 5.
IN_HOLE_FEED_STOP_N = 4.  # per-tick overshoot at 1 mm/s must stay below IN_HOLE_CAP_N
IN_HOLE_TARGET_MAX_N = 3.5
# Near the mouth, shank contact can still load the rim after tip capture.
SHANK_FEED_STOP_N = 2.45
DEEP_INSERT_DEPTH_MM = 7.
# Once guided into the hole, feed like the F1 insert primitive (v_max 1.0 mm/s).
IN_HOLE_SPEED_MM_S = 1.
# Zero disables the low-load r8 feed profile. The loaded r7 rates still apply.
FAST_IN_HOLE_SPEED_MM_S = 2.
FAST_IN_HOLE_BELOW_N = 1.10
SHALLOW_CRUISE_BELOW_N = 1.35
CAPTURE_FEED_DEPTH_MM = .80
CAPTURE_FEED_SPEED_MM_S = 1.5
CAPTURE_FEED_BELOW_N = .65
LOW_LOAD_ENTRY_SPEED_MM_S = .5  # r7: .25
UNLOAD_RELIEF_SPEED_MM_S = .25  # r8 sim smoke: .5 overshot raw Fz into tension (-0.25 N) within 16 ticks; back to r7
# F3f-4 limits calibrated on the soft5 training probe at 120 Hz. Keep force,
# moment, and clearance thresholds independent of the speed profile.
SOFT_CONTACT_ENTRY_SCALE = 2.
SOFT_CONTACT_INSERT_MM_S = .75
SOFT_CONTACT_IN_HOLE_MM_S = 1.5
SOFT_CONTACT_FAST_IN_HOLE_MM_S = 2.05
SOFT_CONTACT_CAPTURE_FEED_MM_S = 1.75
SOFT_CONTACT_UNLOAD_MM_S = .50
SOFT_CONTACT_WITHDRAW_START_MM_S = .40
SOFT_CONTACT_WITHDRAW_MM_S = 1.50
SOFT_CONTACT_WITHDRAW_FAST_MM_S = 1.90
# F3f-5 normal-stroke limits. Keep the F3f-4 feed near the floor and
# keep its initial pull ramp and breakaway limit.
SOFT_FAST_ENTRY_SCALE = 2.25
SOFT_FAST_INSERT_MM_S = .90
SOFT_FAST_CAPTURE_MM_S = 2.40
SOFT_FAST_CRUISE_MM_S = 2.80
SOFT_FAST_CRUISE_DEPTH_MM = 8.50
SOFT_FAST_UNLOAD_MM_S = .60
SOFT_FAST_WITHDRAW_MM_S = 3.
SOFT_FAST_RETREAT_MM_S = 4.
SOFT_FAST_TARE_SETTLE_S = .25
SOFT_FAST_UNLOAD_HOLD_S = .25
SOFT_FAST_FINAL_HOLD_S = .25
UNLOAD_RELIEF_GAIN = 2.  # r7 value (sim-validated: unload 0.8 s)
IN_HOLE_STALL_S = 5.
# r7 (2026-11-24). Formal F2 used FLOOR_STALL_S = 5, FLOOR_TARGET_MAX_N = 3.5,
# SHALLOW_FAST_BELOW_N = 0 and relief .06/.10 N. Offline (fh_f2_r7_offline) and a replay
# of the recorded sim unload traces (fh_f2_diag) support the values below.
# Near the floor band a short ramp confirms the seat instead of the 5 s bind-release ramp.
FLOOR_STALL_S = 1.5
FLOOR_TARGET_MAX_N = 2.5
# Shallow in-hole feed may use IN_HOLE_SPEED_MM_S while the raw load stays below this.
SHALLOW_FAST_BELOW_N = 1.
# Unload relief stops below the first value and restarts at or above the second. The restart
# equals UNLOAD_AXIAL_N so relief no longer resets the dwell inside the accepted band.
UNLOAD_RELIEF_STOP_N, UNLOAD_RELIEF_START_N = .06, .15
IN_HOLE_DESCENT_TIMEOUT_S = 40.
PIVOT_DEADBAND_NMM = 3.
PIVOT_GAIN_DEG_S_NMM = .20
PIVOT_SPEED_DEG_S = .6
PIVOT_STEP_DEG = .3
PIVOT_TRAVEL_DEG = 3.
ZERO = np.zeros(3)
# Provisional p90 limits on F2b-2 fit residuals, in their original units.
FIT_LIMITS = dict(plane_p90_mm=.95, outer_p90_px=3., opening_p90_px=4.,
                  plug_p90_px=3., head_plane_p90_mm=.95, head_outer_p90_px=4.)


@dataclass
class Observation:
    relative: np.ndarray  # short, long, yaw, height (mm, mm, deg, mm)
    opening_delta_mm: float
    residuals: dict
    rotation_delta: np.ndarray  # rotation from the measured plug attitude to upright, opening frame

    @classmethod
    def from_estimate(cls, estimate, residuals):
        opening, plug, head = estimate.opening, estimate.plug_tip, estimate.head_opening
        rotation = opening[:3, :3].T @ plug[:3, :3]
        return cls(estimate.relative, float(np.linalg.norm(opening[:3, 3] - head[:3, 3])),
                   residuals, Rotation.from_matrix(rotation.T).as_rotvec(degrees=True))

    def rejection(self):
        if not (np.isfinite(self.relative).all() and np.isfinite(self.rotation_delta).all()
                and 0 <= self.opening_delta_mm <= HEAD_WRIST_AGREE_MM):
            return "head_wrist_disagree"
        for key, limit in FIT_LIMITS.items():
            if not 0 <= self.residuals.get(key, np.inf) <= limit:
                return "fit_residual"
        return None


def disagreement(first, second):
    change = np.asarray(second.relative) - first.relative
    return (np.linalg.norm(change[[0, 1, 3]]) > FRAME_AGREE_MM
            or abs((change[2] + 180) % 360 - 180) > FRAME_AGREE_DEG)


def capture_is_stationary(reference, sample):
    position, attitude, pads = sample
    start_position, start_attitude, start_pads = reference
    if not all(np.isfinite(value).all() for value in (*reference, *sample)):
        return False
    turn = Rotation.from_matrix(start_attitude.T @ attitude).magnitude()
    changes = pads - start_pads
    return (np.linalg.norm(position - start_position) * 1000. <= CAPTURE_HAND_MM
            and np.rad2deg(turn) <= CAPTURE_HAND_DEG
            and np.linalg.norm(changes[:, :3], axis=1).max() <= CAPTURE_PAD_N
            and np.linalg.norm(changes[:, 3:], axis=1).max() * 1000. <= CAPTURE_PAD_NMM)


class VisionEntrySkill:
    """Run V1–V4 over the ForceHarness step protocol with sensor-only S7."""

    def __init__(self, backend, capture, *, prepare=None, log=None, on_seat=None, checkpoint=None):
        self.b, self.capture, self.prepare, self.log = backend, capture, prepare, log
        self.on_seat = on_seat
        # checkpoint(attempt) runs after the pre-descent tare report and before the descent state reset.
        self.checkpoint = checkpoint
        self.T = backend.period_s
        self.gains = CI.Gains(dt=backend.dt, substeps=backend.substeps)
        self.filter = CI.LowPass(self.gains.filter_tau_s, backend.dt)
        self.force = ZERO.copy()
        self.raw_force = ZERO.copy()
        self.moment = ZERO.copy()
        self.in_hole = False
        self._feed_progressing = None
        self.soft_contact = False
        self.soft_contact_fast = False
        self.contact_cap_n = CAP_N
        self.peak_sensed_n = 0.
        self.calls = []
        self.stage = ""
        self.last_flag = None
        self.guard = getattr(backend, "vision_guard", None)
        self.diagnostics = getattr(backend, "diagnostics", None)

    def report(self, name, outcome, start, **params):
        report = Report(name, params, termination=outcome, duration_s=self.b.sim_time() - start)
        self.calls.append(report)
        if self.log is not None:
            self.log(report)
        return outcome

    def step(self, phase, delta=ZERO, turn=ZERO):
        if phase != self.stage:
            self.stage = phase
            self.b.set_phase(phase)
        diagnostics = self.diagnostics
        if diagnostics is not None:
            first = len(diagnostics.rows)
            prior_force = self.force.copy()
        samples, flag = self.b.step(delta, turn)
        self.last_flag = flag
        peak = 0.
        for i, (force, moment) in enumerate(samples):
            self.raw_force = np.asarray(force).copy()
            filtered = self.filter.update(np.r_[force, moment])
            self.force, self.moment = filtered[:3], filtered[3:]
            peak = max(peak, float(np.linalg.norm(force)))
            if diagnostics is not None:
                diagnostics.filter_sample(first + i, prior_force, filtered)
        self.peak_sensed_n = max(self.peak_sensed_n, peak)
        return flag in ("cap", "free_air_cap") or (self.guard is None and peak >= self.contact_cap_n)

    def observe(self, capture, reference=None):
        """Require agreement between consecutive valid frames, including the closer check."""
        start = self.b.sim_time()
        previous = reference
        reasons = []
        for index in range(3 if reference is None else 1):
            sample = capture(index)
            reason = "fit_failed" if sample is None else sample.rejection()
            if reason:
                previous = None
            elif previous is not None and not disagreement(previous, sample):
                self.report("observe", "accepted", start, frames=index + 1, rejected=",".join(reasons))
                return sample
            else:
                reason = "need_pair" if previous is None else "frame_disagreement"
                previous = sample
            reasons.append(reason)
        self.report("observe", "rejected", start, frames=index + 1, rejected=",".join(reasons))
        return None

    def settle_capture(self):
        """Hold the command while measured hand pose and both pad wrenches stabilize."""
        reference = self.b.capture_settle_sample()
        stable_ticks = 0
        required = math.ceil(CAPTURE_SETTLE_S / self.T)
        for _ in range(math.floor(CAPTURE_SETTLE_TIMEOUT_S / self.T)):
            if self.step("observe_hold"):
                return "cap"
            sample = self.b.capture_settle_sample()
            if capture_is_stationary(reference, sample):
                stable_ticks += 1
                if stable_ticks == required:
                    return "settled"
            else:
                reference = sample
                stable_ticks = 0
        return "timeout"

    def move(self, phase, delta, turn=ZERO, *, speed=20.):
        """Quintic position profile with 20 mm/s and 40 mm/s² Cartesian bounds."""
        acceleration = 35.
        guard = self.guard
        if guard is None or phase not in guard.FREE_AIR_PHASES:
            return self._move_profile(phase, delta, turn, speed, acceleration)
        target = self.b.motion_target(np.asarray(delta), np.asarray(turn))
        finished = self._move_profile(phase, delta, turn, speed, acceleration)
        p95 = guard.finish(self.b.phase)
        if self.last_flag != "free_air_cap" or p95 is None or p95 <= CAP_N:
            return finished
        # The backend commits the last executed joint command when the guard trips.
        # Replan from that command to the original target with zero initial velocity.
        next_acceleration = acceleration / 2.
        self.report("free_air_retry", "half_acceleration", self.b.sim_time(),
                    phase=phase, p95_n=p95, acceleration_mm_s2=next_acceleration)
        remaining_delta, remaining_turn = self.b.remaining_motion(target)
        finished = self._move_profile(phase, remaining_delta, remaining_turn, speed, next_acceleration)
        guard.finish(self.b.phase)
        return finished

    def _move_profile(self, phase, delta, turn, speed, acceleration, *, turn_speed=20.):
        angle_deg = float(np.linalg.norm(turn))
        # The stock hand is 143 mm from the tip. Allow 150 mm of lever
        # when bounding hand travel during a turn about the tip.
        distance = float(np.linalg.norm(delta)) + 150. * np.deg2rad(angle_deg)
        duration = max(1.875 * distance / speed, np.sqrt(5.78 * distance / acceleration),
                       1.875 * angle_deg / turn_speed)
        count = max(1, math.ceil(duration / self.T))
        previous = 0.
        for index in range(1, count + 1):
            u = index / count
            fraction = u**3 * (10 + u * (-15 + 6 * u))
            if self.step(phase, delta * (fraction - previous), turn * (fraction - previous)):
                return False
            previous = fraction
        return True

    def approach(self, observation):
        return self.align_yaw(observation) and self.lower_to_entry()

    def align_yaw(self, observation):
        shift = TARGET_XY_MM - observation.relative[:2]
        yaw = (observation.relative[2] + 180.) % 360. - 180.
        return self.move("align_above", np.r_[shift, 0.], np.array([0., 0., -yaw]))

    def lower_to_entry(self):
        height = self.b.tip_est_mm()[2]
        if height > 2. and not self.move("approach", np.array([0., 0., 2. - height]), speed=5.):
            return False
        return self.move("approach", np.array([0., 0., 1. - self.b.tip_est_mm()[2]]), speed=2.)

    def admittance(self, height):
        # Wrench is environment-on-tool. Follow the reaction to relax the gel.
        lateral = np.zeros(2)
        if self.force[2] >= .10:
            lateral = self.gains.k_f * self.force[:2]
            lateral *= min(1., .20 / max(1e-9, np.linalg.norm(lateral)))
        # The near-rim band includes the archived vision height error and
        # projected tilt error. Use the faster near-rim rate only at low load.
        speed, gain, boundary = .25, 4., None
        if (self._feed_progressing is not None and LOW_LOAD_ENTRY_SPEED_MM_S > .25
                and np.linalg.norm(self.raw_force) < .65):
            speed, gain = LOW_LOAD_ENTRY_SPEED_MM_S, 12.
        if height > .9 + 1e-9 and self.force[2] < .1:
            speed, gain, boundary = .8, 12., .9
        if self.soft_contact_fast:
            speed *= SOFT_FAST_ENTRY_SCALE
        elif self.soft_contact:
            speed *= SOFT_CONTACT_ENTRY_SCALE
        dz = np.clip(gain * self.gains.kp_f * (self.force[2] - FORCE_N), -speed, .25)
        if boundary is not None:
            dz = max(dz, (boundary - height) / self.T)
        velocity = np.r_[lateral, dz]
        if boundary is None:
            velocity *= min(1., speed / max(1e-9, np.linalg.norm(velocity)))
        return velocity * self.T

    def insert_delta(self, target):
        # Use raw load for the feed interlock and filtered force for admittance.
        dz = 8. * self.gains.kp_f * (self.force[2] - target)
        speed = SOFT_CONTACT_INSERT_MM_S if self.soft_contact else INSERT_SPEED_MM_S
        if self.soft_contact_fast:
            speed = SOFT_FAST_INSERT_MM_S
        return np.array([0., 0., np.clip(dz, -speed, .25) * self.b.dt])

    def in_hole_command(self, target, lateral, pivot_travel, *, deep):
        """Follow the measured tip wrench with a one-way axial feed."""
        g = self.gains
        xy_force = CI.deadband(self.force[:2], g.lat_deadband_n)
        xy_rate = CI.smooth_sat(g.k_f * xy_force, g.v_lat_max_mm_s)
        xy = CI.total_clip(xy_rate * self.b.dt, lateral, g.lat_total_cap_mm)
        turn = np.zeros(2)
        if deep and self.force[2] >= .30:
            moment = CI.deadband(self.moment[:2], PIVOT_DEADBAND_NMM)
            step_limit = min(PIVOT_STEP_DEG, PIVOT_TRAVEL_DEG - pivot_travel)
            turn = CI.smooth_sat(PIVOT_GAIN_DEG_S_NMM * moment, PIVOT_SPEED_DEG_S) * self.b.dt
            turn *= min(1., max(0., step_limit) / max(1e-9, np.linalg.norm(turn)))
        raw_load = np.linalg.norm(self.raw_force)
        speed = SOFT_CONTACT_IN_HOLE_MM_S if self.soft_contact else IN_HOLE_SPEED_MM_S
        fast = FAST_IN_HOLE_SPEED_MM_S > 0. and self._feed_progressing
        if fast and raw_load < FAST_IN_HOLE_BELOW_N:
            speed = SOFT_CONTACT_FAST_IN_HOLE_MM_S if self.soft_contact else FAST_IN_HOLE_SPEED_MM_S
            if self.soft_contact_fast and -self.b.tip_est_mm()[2] < SOFT_FAST_CRUISE_DEPTH_MM:
                speed = SOFT_FAST_CRUISE_MM_S
        if raw_load >= IN_HOLE_FEED_STOP_N:
            speed = 0.
        if not deep:
            shallow_limit = SHALLOW_CRUISE_BELOW_N if fast else SHALLOW_FAST_BELOW_N
            if raw_load >= shallow_limit:
                loaded_speed = SOFT_CONTACT_INSERT_MM_S if self.soft_contact else INSERT_SPEED_MM_S
                speed = min(speed, loaded_speed)
            lateral_n = np.linalg.norm(self.force[:2])
            target = min(target, math.sqrt(max(0., SHANK_FEED_STOP_N**2 - lateral_n**2)))
            if raw_load >= SHANK_FEED_STOP_N:
                speed = 0.
        gain = 16. if fast and raw_load < FAST_IN_HOLE_BELOW_N else 8.
        dz = np.clip(gain * g.kp_f * (self.force[2] - target), -speed, 0.) * self.b.dt
        return np.r_[xy, dz], np.r_[turn, 0.]

    def descend(self, rim_z):
        # Both offline and lab backends interpolate across their substeps.
        # Issue just one physics tick at a time through the contact phases.
        ticks_per_period = self.b.substeps
        self.b.substeps = 1
        try:
            return self._descend(rim_z, ticks_per_period)
        finally:
            self._feed_progressing = None
            self.b.substeps = ticks_per_period

    def _descend(self, rim_z, ticks_per_period):
        start = self.b.sim_time()
        evidence = EntryEvidence(FORCE_N)
        branch = None
        best = self.b.tip_est_mm()[2]
        progressed = start
        free_ticks = support_ticks = seat_ticks = 0
        hard_support = False
        tick = 0
        correction_xy = np.zeros(2)
        pivot_travel = 0.
        while self.b.sim_time() - start < (IN_HOLE_DESCENT_TIMEOUT_S if self.in_hole else 29.):
            now = self.b.sim_time()
            z = self.b.tip_est_mm()[2]
            height = z - rim_z
            axial = self.force[2]
            raw_axial = self.raw_force[2]
            raw_load = np.linalg.norm(self.raw_force)
            lateral = np.linalg.norm(self.raw_force[:2])
            if branch is None and tick:
                support_ticks = support_ticks + 1 if raw_axial >= .30 else 0
                hard_support |= support_ticks >= ticks_per_period
                free = height <= -FREE_DEPTH_MM and abs(raw_axial) < .30 and lateral < .50
                free_ticks = free_ticks + 1 if free and not hard_support else 0
                if tick % ticks_per_period == 0 and evidence.update(now - start, axial, z):
                    branch = "r6"
                elif free_ticks >= FREE_PERIODS * ticks_per_period:
                    branch = "free_descent"
                if branch is not None:
                    best, progressed = z, now
                    self.report(branch, "entry", now, height_mm=float(height), drop_mm=evidence.drop_mm)
            if z <= best - .025:
                best, progressed = z, now
            stalled = now - progressed >= STALL_S
            self._feed_progressing = not stalled
            depth = -height
            at_depth = branch is not None and depth >= SEAT_DEPTH_MM
            floor_stall = branch is not None and stalled and depth >= SEAT_DEPTH_MM - SEAT_STALL_BAND_MM
            supported = min(axial, raw_axial) > SEAT_FORCE_N
            seat_ticks = seat_ticks + 1 if at_depth and supported else 0
            if seat_ticks >= 3 * ticks_per_period:
                return self.report("seat_check", "seated", start, height_mm=float(height),
                                   axial_n=float(axial), floor_stall=False)
            in_hole = self.in_hole or (branch is not None and height <= -IN_HOLE_DEPTH_MM)
            deep = in_hole and height <= -DEEP_INSERT_DEPTH_MM
            self.contact_cap_n = IN_HOLE_CAP_N if deep else CAP_N
            if hasattr(self.b, "cap_n"):
                self.b.cap_n = self.contact_cap_n
            self.in_hole = in_hole
            if min(axial, raw_axial) < -.5 or (not in_hole and raw_load > FEED_STOP_N):
                return self.report("descent", "jam", start, height_mm=float(height), axial_n=float(axial))
            turn = ZERO
            if branch is None:
                if stalled and axial >= .30:
                    return self.report("descent", "rim_block", start, height_mm=float(height), axial_n=float(axial))
                delta = self.admittance(height) / ticks_per_period
                if np.linalg.norm(self.force[:2]) <= .05:
                    delta[:2] = 0.
            else:
                # Give the in-hole corrections time to release a bind before
                # reaching the higher feed target.
                stall_time = max(0., now - progressed - STALL_S)
                near_floor = branch is not None and depth >= SEAT_DEPTH_MM - SEAT_STALL_BAND_MM
                stall_limit = (FLOOR_STALL_S if near_floor else IN_HOLE_STALL_S) if in_hole else STALL_S
                if not seat_ticks and stall_time >= stall_limit:
                    if floor_stall and supported:
                        return self.report("seat_check", "seated", start, height_mm=float(height),
                                           axial_n=float(axial), floor_stall=True)
                    return self.report("descent", "jam", start, height_mm=float(height), axial_n=float(axial))
                top_n = (FLOOR_TARGET_MAX_N if near_floor else IN_HOLE_TARGET_MAX_N) if in_hole else CAP_N
                target = INSERT_TARGET_N + (top_n - INSERT_TARGET_N) * min(1., stall_time / stall_limit)
                if seat_ticks:
                    delta = ZERO
                elif in_hole:
                    delta, turn = self.in_hole_command(target, correction_xy, pivot_travel, deep=deep)
                    correction_xy += delta[:2]
                    pivot_travel += np.linalg.norm(turn)
                else:
                    delta = self.insert_delta(target)
                    # Keep the vertical insert start at 0.5 mm/s. Speed up
                    # only after confirmed entry and further low-load descent.
                    if (FAST_IN_HOLE_SPEED_MM_S > 0. and not stalled
                            and depth >= CAPTURE_FEED_DEPTH_MM and raw_load < CAPTURE_FEED_BELOW_N):
                        feed = 16. * self.gains.kp_f * (axial - INSERT_TARGET_N)
                        delta[2] = np.clip(feed, -CAPTURE_FEED_SPEED_MM_S, 0.) * self.b.dt
                if height <= -SEAT_DEPTH_MM - 1.1 and delta[2] < 0:
                    return self.report("seat_check", "seat_unconfirmed", start, height_mm=float(height))
            if self.step("insert" if branch else "vertical_entry", delta, turn):
                return self.report("descent", "cap", start, height_mm=float(height), axial_n=float(axial))
            tick += 1
        return self.report("descent", "timeout", start, height_mm=float(height), axial_n=float(axial))

    def lift(self, phase, height, *, deadline=np.inf, check_tension=True):
        """Unload at fixed XY, with an extraction guard, then gain clearance."""
        start_z = self.b.tip_est_mm()[2]
        while self.b.sim_time() + 1.01 * self.T <= deadline:
            remaining = height - (self.b.tip_est_mm()[2] - start_z)
            if remaining <= 1e-8:
                return "clear"
            if check_tension and self.force[2] < -.5:
                # Ease back toward the last safe height without lateral motion.
                return "cap" if self.step(phase, np.array([0., 0., -.01])) else "extraction"
            loaded = abs(self.force[2]) >= .12 or np.linalg.norm(self.force[:2]) >= .15
            dz = min(remaining, .02 if loaded else .04)
            if np.linalg.norm(self.force) >= 2.:
                return "loaded"
            if self.step(phase, np.array([0., 0., dz])):
                return "cap"
        return "clear" if self.b.tip_est_mm()[2] - start_z >= height - 1e-8 else "time_limit"

    def retreat(self, phase, height, *, check_tension=True):
        start = self.b.sim_time()
        result = self.lift(phase, height, deadline=start + max(6., height / .5 + 1.),
                           check_tension=check_tension)
        return self.report(phase, result, start, requested_lift_mm=height)

    def unload_withdraw(self, rim_z):
        """Release floor preload at fixed XY, then withdraw after a stable low-load hold."""
        previous_substeps = self.b.substeps
        self.b.substeps = 1
        try:
            return self._unload_withdraw(rim_z)
        finally:
            self.b.substeps = previous_substeps

    def _unload_withdraw(self, rim_z):
        start = self.b.sim_time()
        initial_z = self.b.tip_est_mm()[2]
        self.contact_cap_n = IN_HOLE_CAP_N
        if hasattr(self.b, "cap_n"):
            self.b.cap_n = IN_HOLE_CAP_N
        held = 0
        relieved = False
        unload_ticks = math.ceil(.5 / self.b.dt)
        backoff_limit = min(.5, max(0., rim_z - initial_z))
        while self.b.sim_time() - start < 6.:
            if min(self.force[2], self.raw_force[2]) <= -UNLOAD_AXIAL_N:
                return self.report("unload", "tension", start)
            remaining = backoff_limit - (self.b.tip_est_mm()[2] - initial_z)
            # Advance only against measured compressive preload. In the
            # low-load band the command stays stationary for the full hold.
            relieved = self.force[2] < (UNLOAD_RELIEF_START_N if relieved else UNLOAD_RELIEF_STOP_N)
            dz = 0.
            if not relieved and self.raw_force[2] > 0.:
                rate = np.clip(UNLOAD_RELIEF_GAIN * (self.force[2] - .03), .04, UNLOAD_RELIEF_SPEED_MM_S)
                dz = min(max(0., remaining), self.b.dt * rate)
                if UNLOAD_RELIEF_SPEED_MM_S > .25:
                    dz = min(dz, (self.raw_force[2] + .03) / CI.K_AX_N_PER_MM)
            if self.step("unload", np.array([0., 0., dz])):
                if self.diagnostics is not None:
                    self.diagnostics.unload(held, cap=True)
                return self.report("unload", "cap", start)
            low_load = max(abs(self.force[2]), abs(self.raw_force[2])) < UNLOAD_AXIAL_N
            held = held + 1 if dz == 0. and low_load else 0
            if self.diagnostics is not None:
                self.diagnostics.unload(held, moving=dz != 0.,
                                        raw_high=abs(self.raw_force[2]) >= UNLOAD_AXIAL_N,
                                        filtered_high=abs(self.force[2]) >= UNLOAD_AXIAL_N)
            if held >= unload_ticks:
                break
        else:
            return self.report("unload", "timeout", start)
        self.report("unload", "unloaded", start, hold_s=held * self.b.dt)

        start = self.b.sim_time()
        self.contact_cap_n = CAP_N
        if hasattr(self.b, "cap_n"):
            self.b.cap_n = CAP_N
        if COMPLIANT_WITHDRAW:
            result = self.compliant_pull(rim_z)
            if result != "clear":
                return self.report("withdraw", result, start)
        else:
            while (remaining := rim_z + WITHDRAW_HEIGHT_MM - self.b.tip_est_mm()[2]) > 1e-8:
                dz = min(remaining, WITHDRAW_SPEED_MM_S * self.b.dt)
                if self.step("withdraw", np.array([0., 0., dz])):
                    return self.report("withdraw", "cap", start)
        low_ticks = 0
        hold_ticks = math.ceil(.5 / self.b.dt)
        for _ in range(hold_ticks):
            if self.step("withdraw_hold"):
                return self.report("withdraw", "cap", start)
            unloaded = max(np.linalg.norm(self.raw_force), np.linalg.norm(self.force)) < WITHDRAW_CLEAR_RESIDUAL_N
            low_ticks = low_ticks + 1 if unloaded else 0
        if COMPLIANT_WITHDRAW and low_ticks < math.ceil(self.T / self.b.dt):
            return self.report("withdraw", "loaded_at_clearance", start)
        return self.report("withdraw", "clear", start, hold_s=hold_ticks * self.b.dt)

    def compliant_pull(self, rim_z, *, clear_height_mm=None, clear_hold_s=0.):
        """Axial admittance pull with lateral and tip-moment compliance; the 3 N cap stays active."""
        start = progressed = self.b.sim_time()
        best = start_z = self.b.tip_est_mm()[2]
        xy = np.zeros(2)
        turn_travel = 0.
        loaded_since = None
        clear_since = None
        normal_speed = SOFT_CONTACT_WITHDRAW_MM_S if self.soft_contact else WITHDRAW_SPEED_MM_S
        fast_speed = SOFT_CONTACT_WITHDRAW_FAST_MM_S if self.soft_contact else WITHDRAW_FAST_MM_S
        start_speed = SOFT_CONTACT_WITHDRAW_START_MM_S if self.soft_contact else WITHDRAW_START_MM_S
        while (now := self.b.sim_time()) - start < WITHDRAW_TIMEOUT_S:
            z = self.b.tip_est_mm()[2]
            remaining = rim_z + WITHDRAW_HEIGHT_MM - z
            if remaining <= 1e-8:
                return "clear"
            if z >= best + .025:
                best, progressed = z, now
            if now - progressed >= WITHDRAW_STALL_S:
                return "stalled"
            # r8d: speed follows the filtered tension; the raw reading chatters with each commanded step.
            tension = max(0., -self.force[2])
            load = np.linalg.norm(self.force)
            pull_limit = fast_speed
            if clear_height_mm is not None:
                pull_limit = normal_speed
                if max(load, np.linalg.norm(self.raw_force)) <= UNLOAD_AXIAL_N:
                    pull_limit = SOFT_FAST_WITHDRAW_MM_S
                    measured_z = float(self.b.realized_tip_est_mm()[2])
                    if math.isfinite(measured_z) and min(z, measured_z) >= rim_z + clear_height_mm:
                        clear_since = now if clear_since is None else clear_since
                        if now - clear_since >= clear_hold_s - 1e-10:
                            pull_limit = SOFT_FAST_RETREAT_MM_S
                    else:
                        clear_since = None
                else:
                    clear_since = None
            lateral = np.zeros(2)
            turn = np.zeros(2)
            if z < rim_z:
                # Follow lateral force and unwind tip moment while the shank is in the hole.
                xy_rate = CI.smooth_sat(2. * CI.deadband(self.force[:2], .02), self.gains.v_lat_max_mm_s)
                lateral = CI.total_clip(xy_rate * self.b.dt, xy, WITHDRAW_XY_TRAVEL_MM)
                moment = CI.deadband(self.moment[:2], 3.)
                turn = CI.smooth_sat(PIVOT_GAIN_DEG_S_NMM * moment, PIVOT_SPEED_DEG_S) * self.b.dt
                turn *= min(1., max(0., WITHDRAW_TURN_TRAVEL_DEG - turn_travel) / max(np.linalg.norm(turn), 1e-9))
            if load >= WITHDRAW_SOFT_LOAD_N:
                loaded_since = now if loaded_since is None else loaded_since
                pull = -.02 * self.b.dt if now - loaded_since >= WITHDRAW_EASE_S else 0.
            else:
                loaded_since = None
                speed = normal_speed * float(np.clip((WITHDRAW_TENSION_N - tension)
                                                         / (WITHDRAW_TENSION_N - WITHDRAW_FREE_N), 0., 1.))
                if pull_limit > normal_speed and tension < WITHDRAW_FREE_N:
                    blend = float(np.clip((WITHDRAW_FREE_N - tension) / (WITHDRAW_FREE_N - WITHDRAW_FAST_BELOW_N), 0., 1.))
                    speed = normal_speed + blend * (pull_limit - normal_speed)
                if z - start_z < WITHDRAW_BREAKAWAY_MM:
                    speed = min(speed, normal_speed)
                speed = min(speed, start_speed + WITHDRAW_ACCEL_MM_S2 * (now - start))
                pull = min(remaining, speed * self.b.dt)
                if -self.raw_force[2] >= WITHDRAW_SOFT_LOAD_N:
                    # Raw guard: never add stretch while the unfiltered tension is already high.
                    pull = 0.
            if self.step("withdraw", np.r_[lateral, pull], np.r_[turn, 0.]):
                return "cap"
            xy += lateral
            turn_travel += np.linalg.norm(turn)
        return "timeout"

    def run(self, *, resume_attempt=None):
        """Observe, approach, tare and insert. ``resume_attempt`` starts at that attempt's descent,
        with the backend and episode state restored from a pre-descent checkpoint."""
        safe_height = 2.
        for attempt in range(0 if resume_attempt is None else resume_attempt, 2):
            if resume_attempt is None:
                observation = self.observe(lambda index: self.capture(attempt, index))
                if observation is None:
                    return "vision_rejected"
                if self.prepare is not None:
                    observation = self.prepare(self, observation, attempt)
                    if observation is None:
                        return "verification_failed"
                if not self.approach(observation):
                    return "cap"
                tare_start = self.b.sim_time()
                settle_ticks = math.ceil(.5 / self.b.dt)
                self.b.set_phase("pre_descent_hold")
                if self.b.rezero_bias(12, settle_steps=settle_ticks):
                    return "cap"
                self.report("pre_descent_tare", "completed", tare_start,
                            height_mm=float(self.b.tip_est_mm()[2]), settle_s=settle_ticks * self.b.dt, samples=12)
                if self.checkpoint is not None:
                    self.checkpoint(attempt)
            resume_attempt = None
            self.filter.y = None
            self.force = ZERO.copy()
            self.raw_force = ZERO.copy()
            self.moment = ZERO.copy()
            result = self.descend(0.)
            if result == "seated":
                if self.on_seat is not None:
                    self.on_seat()
                exit_result = self.unload_withdraw(0.)
                if exit_result == "clear":
                    return "seated"
                return f"{self.calls[-1].name}_{exit_result}"
            if result == "cap":
                return result
            height = max(safe_height, safe_height - self.b.tip_est_mm()[2])
            if self.in_hole:
                # Never pull a plug that is deep in the hole (a loaded retreat reached 12.9 N offline).
                if hasattr(self.b, "cap_n"):
                    self.b.cap_n = CAP_N
                return f"{result}_in_hole"
            if attempt == 0 and result in ("rim_block", "jam"):
                relief = self.retreat("retry_lift", safe_height)
                if relief == "clear" and height > safe_height:
                    relief = self.retreat("retry_clearance", height - safe_height)
                if relief != "clear":
                    return "cap" if relief == "cap" else "retry_lift_failed"
                if not self.b.return_to_observation(self):
                    return "return_failed"
                self.report("retry", "reobserve", self.b.sim_time())
                continue
            relief = self.retreat("l1_retreat", height)
            return "cap" if relief == "cap" else result
        raise AssertionError("retry loop did not terminate")
