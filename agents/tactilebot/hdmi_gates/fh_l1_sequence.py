"""Deterministic r8e insertion with load limiting and one recovery attempt."""

from collections import deque
import math

import numpy as np

from . import vision_entry_skill as ve
from .fh_in_hole_relief import (
    MIN_SEAT_DEPTH_MM, PULL_CLEARANCE_MM, PULL_CLEAR_HOLD_S, PULL_ENTRY_RELIEF_S,
    PULL_PAUSE_RELIEF_S, PULL_SPEED_MM_S, PULL_UNLOAD_MM, CockedSeatRelief,
    RESEAT_ATTEMPT_S, RESEAT_FOLLOW_ABS_TURN_BUDGET_DEG, RESEAT_FOLLOW_TIME_S,
    RESEAT_TURN_BUDGET_DEG, cocked_seat, seat_moment_ratios,
)
from .fh_l0_sequence import L0Sequence
from .fh_slip import ALARM_DEG


RECOVERY_TRIGGERS = ("timeout", "limiter_stall", "shallow_floor")
TILT_DEADBAND_DEG = .50
NORMAL_DEADBAND_DEG = .25
TILT_CLEARANCE_MM = 3.
TILT_TURN_LIMIT_DEG = 2.
TILT_SPEED_DEG_S = .6
TILT_MAX_PASSES = 2
SLIP_SETTLING_DEG = .10
SLIP_HOLD_LIMIT_S = 1.35
EPISODE_LIMIT_S = 180.
# Budget from the deepest saved seat/stall envelope (9.30 mm estimated),
# three relief bands, initial alignment, clearance hold, and two seconds margin.
WITHDRAW_RESERVE_S = ((9.30 + PULL_CLEARANCE_MM + 4 * PULL_UNLOAD_MM) / PULL_SPEED_MM_S
                      + PULL_ENTRY_RELIEF_S + 3 * PULL_PAUSE_RELIEF_S + PULL_CLEAR_HOLD_S + 2.)
RELAX_NO_PROGRESS_CYCLES = 3
RELAX_PROGRESS_MM = .025
RELAX_ABORT = ("cap", "sim_time_limit", "grasp_guard")


def normal_alignment(axis):
    """Opening-frame projections and minimum rotation from plug +Z to opening +Z."""
    if axis is None:
        return None
    axis = np.asarray(axis, dtype=float)
    if (axis.shape != (3,) or not np.isfinite(axis).all()
            or abs(np.linalg.norm(axis) - 1.) > 1e-4 or axis[2] <= 0.):
        return None
    xy = np.linalg.norm(axis[:2])
    angle = math.degrees(math.atan2(xy, axis[2]))
    turn = np.array([axis[1], -axis[0], 0.]) * (angle / xy) if xy else ve.ZERO
    return np.rad2deg(np.arctan2(axis[:2], axis[2])).tolist(), turn


def shallowest_depth_mm(tip, axial, calibration):
    """A calibrated lower bound on shallowest-corner depth in the opening frame."""
    if calibration is None:
        return None
    allowance = np.asarray(calibration, dtype=float)
    if allowance.shape != (4,) or not np.isfinite(allowance).all() or np.any(allowance <= 0.):
        return None
    if tip is None or not np.isfinite(tip).all() or not math.isfinite(axial) or axial < 0.:
        return None
    registration_mm, compliance_mm_per_n, tilt_mm, _ = allowance
    return float(-tip[2] - registration_mm - axial * compliance_mm_per_n - tilt_mm)


class L1Sequence(L0Sequence):
    def __init__(self, *args, escalate_on_recovery=False, align_tilt=False, install=None,
                 relax_turn=False, align_normal=None, cocked_seat_guard=False,
                 seat_depth_calibration=None, seat_corner_estimate=None, cocked_seat_follow=False,
                 seat_depth_diagnostic_only=False, slip_alignment_estimate=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._l1 = True
        self.recovery_used = False
        self.escalate_on_recovery = escalate_on_recovery
        self.align_tilt = align_tilt or align_normal is not None
        self.align_normal = align_normal
        if slip_alignment_estimate is not None:
            self.slip_alignment_estimate = slip_alignment_estimate
            self.pre_descent_correction = self._correct_inhand_slip
        if cocked_seat_follow and not cocked_seat_guard:
            raise ValueError("cocked-seat follow requires the guard")
        self.cocked_seat_guard = cocked_seat_guard
        self.cocked_seat_follow = cocked_seat_follow
        self.seat_depth_calibration = seat_depth_calibration
        self.seat_depth_diagnostic_only = seat_depth_diagnostic_only
        self.seat_corner_estimate = seat_corner_estimate
        if cocked_seat_follow:
            self._reseat_turn_vector = np.zeros(3)
        if cocked_seat_guard:
            self.controller.b.seat_wrench_history = deque(maxlen=6)
            self._reseat_attempts = 0
            self._reseat_turn_deg = 0.
        self.relax_turn = relax_turn
        self.controller.b.track_relief_noise = relax_turn
        self._relax_deadline = None
        self._relax_pull_pending = False
        self._relax_release_tension = False
        if relax_turn or cocked_seat_guard:
            self.controller.b.deadline = self.b.sim_time() + EPISODE_LIMIT_S
        self.install = install
        self._tilt_passes = 0
        if self.align_tilt and install is None:
            raise ValueError("tilt alignment needs an accepted-observation registration callback")

    def _approach(self):
        if not self.align_tilt:
            return super()._approach()
        c = self.controller
        if not c.align_yaw(self.observation):
            return "cap"
        outcome = self._align_x_tilt() if self.align_normal is None else self._align_plug_normal()
        if outcome != "aligned":
            return outcome
        return "aligned" if c.lower_to_entry() else "cap"

    def _x_tilt_deg(self):
        axis = self.b.measured_plug_axis_estimate()
        if axis is None or not np.isfinite(axis).all() or axis[2] <= 0.:
            return None
        return math.degrees(math.atan2(axis[0], axis[2]))

    def _clearance_mm(self):
        commanded = float(self.b.tip_est_mm()[2])
        measured = float(self.b.realized_tip_est_mm()[2])
        if not (math.isfinite(commanded) and math.isfinite(measured)):
            return None
        return min(commanded, measured)

    def _correct_inhand_slip(self, hold_ticks):
        """Correct once, at the initial hold before the first entry command."""
        c, b = self.controller, self.b
        start = b.sim_time()
        turn = self.slip_alignment_estimate()
        clearance = self._clearance_mm()
        if turn is None or clearance is None or clearance <= 0.:
            return True
        # Give an emerging subthreshold change time to stabilize before entry.
        angle = float(np.linalg.norm(turn))
        if SLIP_SETTLING_DEG <= angle < ALARM_DEG:
            extra = math.ceil(SLIP_HOLD_LIMIT_S / b.dt) - hold_ticks
            samples = min(12, extra)
            if extra > 0 and b.rezero_bias(samples, settle_steps=extra - samples):
                return False
            turn = self.slip_alignment_estimate()
            clearance = self._clearance_mm()
            if turn is None or clearance is None or clearance <= 0.:
                return True
            angle = float(np.linalg.norm(turn))
        if angle < ALARM_DEG:
            return True
        if clearance < TILT_CLEARANCE_MM:
            lift = np.array([0., 0., TILT_CLEARANCE_MM + .25 - clearance])
            if not c.move("align_tilt_lift", lift, speed=2.):
                return False
        clearance = self._clearance_mm()
        if clearance is None or clearance < TILT_CLEARANCE_MM - 1e-8:
            c.report("slip_correction", "insufficient_clearance", start, estimate_deg=angle)
            return False
        applied = turn * (min(angle, TILT_TURN_LIMIT_DEG) / angle)
        if not c._move_profile("align_tilt", ve.ZERO, applied, 20., 35.,
                               turn_speed=TILT_SPEED_DEG_S):
            return False
        c.report("slip_correction", "applied", start, estimate_deg=angle,
                 target_adjustment_opening_deg=applied.tolist())
        if not c.lower_to_entry():
            return False
        b.set_phase("pre_descent_hold")
        return not b.rezero_bias(12)

    def _align_plug_normal(self):
        c = self.controller
        start = self.b.sim_time()
        initial = normal_alignment(self.align_normal())
        before, turn = initial if initial is not None else (None, ve.ZERO)
        after = before
        applied = 0.
        outcome = "vision_rejected"
        reason = "normal_unavailable"
        if initial is not None:
            angle = float(np.linalg.norm(turn))
            if angle <= NORMAL_DEADBAND_DEG:
                outcome, reason = "aligned", "deadband"
            else:
                clearance = self._clearance_mm()
                if clearance is not None and 0. < clearance < TILT_CLEARANCE_MM:
                    lift = np.array([0., 0., TILT_CLEARANCE_MM + .25 - clearance])
                    if not c.move("align_tilt_lift", lift, speed=2.):
                        c.report("align_normal", "cap", start, before_deg=before, after_deg=None,
                                 applied_turn_deg=0., reason="lift")
                        return "cap"
                    clearance = self._clearance_mm()
                if clearance is None or clearance < TILT_CLEARANCE_MM - 1e-8:
                    reason = "insufficient_clearance"
                else:
                    commanded = min(angle, TILT_TURN_LIMIT_DEG)
                    after = None
                    if not c._move_profile("align_tilt", ve.ZERO, turn * (commanded / angle),
                                           20., 35., turn_speed=TILT_SPEED_DEG_S):
                        outcome, reason = "cap", "turn"
                    else:
                        applied = commanded
                        c.post_turn_capture = True
                        try:
                            fresh = c.observe(lambda frame: c.capture(self.attempt, 3 + frame))
                        finally:
                            c.post_turn_capture = False
                        reason = "post_capture_rejected"
                        if fresh is not None:
                            self.install()
                            self.observation = fresh
                            updated = normal_alignment(self.align_normal())
                            reason = "post_normal_unavailable"
                            if updated is not None:
                                after, remaining = updated
                                reason = "residual"
                                if np.linalg.norm(remaining) <= NORMAL_DEADBAND_DEG:
                                    outcome, reason = "aligned", "corrected"
        c.report("align_normal", outcome, start, before_deg=before, after_deg=after,
                 applied_turn_deg=applied, reason=reason)
        return outcome

    def _align_x_tilt(self):
        c = self.controller
        tilt = self._x_tilt_deg()
        if tilt is None or abs(tilt) <= TILT_DEADBAND_DEG:
            c.report("align_tilt", "estimate_unavailable" if tilt is None else "deadband",
                     self.b.sim_time(), x_before_deg=tilt, x_after_deg=tilt, applied_turn_deg=0.)
            return "aligned"

        if self._tilt_passes == TILT_MAX_PASSES:
            c.report("align_tilt", "pass_limit", c.b.sim_time(), x_before_deg=tilt, x_after_deg=tilt,
                     applied_turn_deg=0.)
            return "aligned"

        for index in range(self._tilt_passes, TILT_MAX_PASSES):
            start = self.b.sim_time()
            clearance = self._clearance_mm()
            if clearance is not None and 0. < clearance < TILT_CLEARANCE_MM:
                lift = np.array([0., 0., TILT_CLEARANCE_MM + .25 - clearance])
                if not c.move("align_tilt_lift", lift, speed=2.):
                    c.report("align_tilt", "cap", start, x_before_deg=tilt,
                             x_after_deg=None, applied_turn_deg=0., pass_index=index + 1)
                    return "cap"
                clearance = self._clearance_mm()
            if clearance is None or clearance < TILT_CLEARANCE_MM:
                c.report("align_tilt", "insufficient_clearance", start, x_before_deg=tilt,
                         x_after_deg=tilt, applied_turn_deg=0., clearance_mm=clearance,
                         pass_index=index + 1)
                return "aligned"

            turn = float(np.clip(-tilt, -TILT_TURN_LIMIT_DEG, TILT_TURN_LIMIT_DEG))
            self._tilt_passes += 1
            params = dict(pass_index=self._tilt_passes, x_before_deg=tilt, clearance_mm=clearance,
                          requested_turn_deg=turn)
            # Keep the tip fixed in the command frame. On a guard trip the backend
            # stops immediately, with no replanning of the pivot.
            if not c._move_profile("align_tilt", ve.ZERO, np.array([0., turn, 0.]), 20., 35.,
                                   turn_speed=TILT_SPEED_DEG_S):
                c.report("align_tilt", "cap", start, x_after_deg=None, applied_turn_deg=None, **params)
                return "cap"
            # Initial, closer and post-turn captures use distinct labels.
            c.post_turn_capture = True
            try:
                fresh = c.observe(lambda frame: c.capture(self.attempt, 3 + 3 * index + frame))
            finally:
                c.post_turn_capture = False
            if fresh is None:
                # Rejected frames never replace the installed world opening or the
                # hand-relative plug geometry. Read the latter through measured FK.
                predicted = self._x_tilt_deg()
                c.report("align_tilt", "fallback", start, reobserve="fallback",
                         rejected=c.calls[-1].params["rejected"],
                         x_after_deg=predicted, applied_turn_deg=turn, turn_clipped=turn != -tilt,
                         outside_deadband=None if predicted is None else abs(predicted) > TILT_DEADBAND_DEG,
                         **params)
                return "aligned"
            self.install()
            self.observation = fresh
            tilt = self._x_tilt_deg()
            if tilt is None:
                status = "estimate_unavailable"
            elif abs(tilt) <= TILT_DEADBAND_DEG:
                status = "aligned"
            else:
                status = "residual" if self._tilt_passes == TILT_MAX_PASSES else "recheck"
            c.report("align_tilt", status, start, x_after_deg=tilt, applied_turn_deg=turn, **params)
            if status != "recheck":
                break
        return "aligned"

    def _record_seat(self, z, axial):
        if -z >= MIN_SEAT_DEPTH_MM:
            if self.cocked_seat_guard:
                return self._guard_seat(z, axial)
            return super()._record_seat(z, axial)
        self.state = "contact"
        self.controller.report("seat_check", "rejected_shallow", self.stroke.start,
                               height_mm=float(z), axial_n=float(axial),
                               floor_stall=self.stroke.floor_stall)
        return "shallow_floor"

    def _guard_seat(self, z, axial):
        c = self.controller
        b = c.b
        start = b.sim_time()
        ratios = seat_moment_ratios(b.seat_wrench_history, start, b.dt)
        branch = "floor_stall" if self.stroke.floor_stall else "at_depth"
        if ratios is None:
            c.report("cocked_seat_guard", "unconfirmed", start, branch=branch, reason="stale_wrench")
            return "unconfirmed"
        if cocked_seat(ratios):
            c.report("cocked_seat_guard", "veto", start, branch=branch, ratios_mm=ratios,
                     axial_n=float(c.raw_force[2]), resultant_n=float(np.linalg.norm(c.raw_force)))
            previous_d0 = None
            with self._ticks():
                while self._reseat_attempts < 2:
                    follow_options = {}
                    budget = RESEAT_TURN_BUDGET_DEG
                    if self.cocked_seat_follow:
                        moment = np.mean([row[2][:2] for row in b.seat_wrench_history], axis=0)
                        magnitude = np.linalg.norm(moment)
                        if magnitude == 0.:
                            c.report("cocked_seat_guard", "unconfirmed", b.sim_time(), reason="veto_direction_zero")
                            return "unconfirmed"
                        d0 = moment / magnitude
                        budget = RESEAT_FOLLOW_ABS_TURN_BUDGET_DEG
                        follow_options = dict(follow=True, d0=d0, turn_origin=self._reseat_turn_vector)
                    self._reseat_attempts += 1
                    time_s = RESEAT_ATTEMPT_S + (RESEAT_FOLLOW_TIME_S if self.cocked_seat_follow else 0.)
                    time_s = min(time_s, b.deadline - WITHDRAW_RESERVE_S - b.sim_time())
                    attempt = CockedSeatRelief(c, time_s, budget - self._reseat_turn_deg, **follow_options)
                    result = attempt.run()
                    self._reseat_turn_deg += attempt.turn_travel
                    ratios = seat_moment_ratios(b.seat_wrench_history, b.sim_time(), b.dt)
                    follow_log = {}
                    if self.cocked_seat_follow:
                        self._reseat_turn_vector += attempt.turn_vector
                        follow_log = dict(lever_start_mm=attempt.lever_start, d0_opening=d0.tolist(),
                                          d0_cosine_to_previous=None if previous_d0 is None else
                                          float(np.clip(d0 @ previous_d0, -1., 1.)),
                                          total_net_turn_deg=float(np.linalg.norm(self._reseat_turn_vector)),
                                          follow_stop_reason=attempt.follow_stop_reason,
                                          lever_at_stop_mm=attempt.lever_at_stop,
                                          commanded_turn_opening_deg=attempt.turn_vector.tolist(),
                                          retreat_mm=attempt.retreat, repush_travel_mm=attempt.repush)
                        previous_d0 = d0
                    c.report("cocked_seat_attempt", result, attempt.start,
                             attempt=self._reseat_attempts, ratios_mm=ratios,
                             turn_deg=attempt.turn_travel, total_turn_deg=self._reseat_turn_deg,
                             axial_travel_mm=attempt.axial_travel, peak_axial_n=attempt.peak_axial,
                             peak_resultant_n=attempt.peak, axial_n=float(c.raw_force[2]),
                             resultant_n=float(np.linalg.norm(c.raw_force)), **follow_log)
                    if result not in ("recheck", "persistent_moment") or ratios is None:
                        return "cap" if result in ("cap", "stale_wrench", "tension") else "unconfirmed"
                    if result == "recheck" and not cocked_seat(ratios):
                        z, axial = self.b.tip_est_mm()[2], c.force[2]
                        if self._enforce_seat_depth or -z >= MIN_SEAT_DEPTH_MM:
                            break
                        c.report("cocked_seat_guard", "recheck_shallow", b.sim_time(),
                                 branch="recheck", height_mm=float(z), ratios_mm=ratios)
                        continue
                    c.report("cocked_seat_guard", "veto", b.sim_time(), branch="recheck",
                             ratios_mm=ratios, axial_n=float(c.raw_force[2]),
                             resultant_n=float(np.linalg.norm(c.raw_force)))
                else:
                    c.report("cocked_seat_guard", "unconfirmed", start, reason="attempt_cap")
                    return "unconfirmed"
        bound = shallowest_depth_mm(self.b.realized_tip_est_mm(), float(c.raw_force[2]),
                                    self.seat_depth_calibration)
        if not self._enforce_seat_depth:
            estimate = self.seat_corner_estimate() if self.seat_corner_estimate is not None else None
            c.report("cocked_seat_guard", "supported", start, branch=branch, depth_lower_bound_mm=bound,
                     depth_bound_diagnostic_only=True, nominal_shallowest_corner_mm=estimate)
            return super()._record_seat(z, axial)
        if bound is None or bound < self.seat_depth_calibration[3]:
            c.report("cocked_seat_guard", "unconfirmed", start, branch=branch,
                     depth_lower_bound_mm=bound, reason="depth_bound")
            return "unconfirmed"
        c.report("cocked_seat_guard", "supported", start, branch=branch, depth_lower_bound_mm=bound)
        return super()._record_seat(z, axial)

    @property
    def _enforce_seat_depth(self):
        return self.seat_depth_calibration is not None and not self.seat_depth_diagnostic_only

    def _unconfirmed_seat(self):
        c = self.controller
        c.report("seat_check", "unconfirmed", self.stroke.start)
        start = self.b.sim_time()
        withdrawal = self.unload_withdraw()
        c.report("cocked_seat_exit", "unconfirmed", start, withdrawal=withdrawal)
        return "unconfirmed"

    def _after_insert(self, result):
        if self.cocked_seat_guard and result == "unconfirmed":
            return self._unconfirmed_seat()
        if not self.controller.in_hole or result not in RECOVERY_TRIGGERS:
            return result
        if self.relax_turn and result in ("timeout", "limiter_stall"):
            result = self._relax_recovery(result)
            return self._unconfirmed_seat() if self.cocked_seat_guard and result == "unconfirmed" else result
        if self.escalate_on_recovery:
            return result
        if self.recovery_used:
            return self._safe_fail(result, self.unload().termination)
        self.recovery_used = True
        unload = self.unload().termination
        if unload != "unloaded":
            return self._safe_fail(result, unload)
        retry = self.insert().termination
        if retry == "floor_evidence":
            return retry
        if self.cocked_seat_guard and retry == "unconfirmed":
            return self._unconfirmed_seat()
        return self._safe_fail(retry, "cap" if retry == "cap" else self.unload().termination)

    def _relax_recovery(self, cause):
        self._relax_pull_pending = True
        self._relax_deadline = self.controller.b.deadline - WITHDRAW_RESERVE_S
        best_depth = -self.b.tip_est_mm()[2]
        misses = cycle = 0
        try:
            while misses < RELAX_NO_PROGRESS_CYCLES and self.b.sim_time() + self.b.dt <= self._relax_deadline:
                start = self.b.sim_time()
                start_depth = -self.b.tip_est_mm()[2]
                cycle += 1
                comply = self.relieve_in_hole("comply")
                self._relax_release_tension = comply.termination == "sustained_tension"
                feed = None
                if comply.termination not in RELAX_ABORT and not self._relax_release_tension:
                    feed = self.relieve_in_hole("feed", target_n=.50, speed_mm_s=.10, stall_s=3.,
                                               max_travel_mm=.50)
                result = (feed or comply).termination
                end_depth = -self.b.tip_est_mm()[2]
                peak = max(comply.q("peak_raw_resultant", 0.), feed.q("peak_raw_resultant", 0.) if feed else 0.)
                self.controller.report(
                    "relax_turn", result, start, cycle=cycle, comply=comply.termination,
                    feed=feed.termination if feed else None, moment_start=comply.q("moment_start"),
                    moment_end=comply.q("moment_end"), achieved_turn_vector=comply.q("achieved_turn_vector"),
                    progress=float(end_depth - start_depth), peak_raw_resultant=peak,
                    feed_duration_s=feed.duration_s if feed else None)
                if result == "floor_evidence":
                    return self._record_seat(-end_depth, self.controller.force[2])
                if result in RELAX_ABORT:
                    return "cap"
                if feed is not None and end_depth >= best_depth + RELAX_PROGRESS_MM:
                    best_depth, misses = end_depth, 0
                else:
                    misses += 1
            reason = "no_progress" if misses == RELAX_NO_PROGRESS_CYCLES else "recovery_budget"
        finally:
            self._relax_deadline = None
            self._relax_release_tension = False
        return self._safe_fail(cause, "skipped", recovery_stop=reason)

    def unload_withdraw(self):
        if not self._relax_pull_pending:
            return super().unload_withdraw()
        start = self.b.sim_time()
        pull = self.relieve_in_hole("extract")
        result = "clear" if pull.termination == "extracted" else pull.termination
        if "cap" in pull.flags:
            result = "cap"
        self.controller.report("withdraw", result, start, compliant=True, pull_flags=pull.flags,
                               clearance_mm=pull.q("rim_clearance"),
                               peak_raw_resultant=pull.q("peak_raw_resultant"),
                               **({"hold_s": PULL_CLEAR_HOLD_S} if result == "clear" else {}))
        return result if result == "clear" else f"withdraw_{result}"

    def _safe_fail(self, cause, unload, **details):
        start = self.b.sim_time()
        if unload == "cap":
            return self.controller.report("safe_fail", "unseated", start, cause=cause,
                                          unload=unload, withdrawal="cap")
        extraction = self.relieve_in_hole("extract")
        return self.controller.report("safe_fail", "unseated", start, cause=cause,
                                      unload=unload, withdrawal=extraction.termination,
                                      withdrawal_flags=extraction.flags,
                                      extraction=extraction.as_dict(with_trace=False)["quantities"], **details)
