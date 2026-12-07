"""Closed-loop vision-entry primitives over the VisionEntrySkill command and wrench interface.

Positions are estimated in the opening frame, with positive z out of the hole.
The fixed L0 replay uses a private profile that follows the live controller
constants (r8e: low-load entry/capture/in-hole feed, unload relief law and the
compliant withdrawal). Tool parameters always use the public rules below.
The backend supplies vision/camera motion and tare.
"""

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import wraps
import inspect
import math
from numbers import Real

import numpy as np

from . import compliant_insert as CI
from . import vision_entry_skill as ve
from .fh_in_hole_relief import (
    COMPLY_CALL_DEG, COMPLY_INSERT_DEG, EXTRACT_CLEARANCE_MM, FEED_ENVELOPE_N, FEED_TIME_S, HARD_STOP_N,
    POST_EXTRACT_LIFT_MM, PULL_CLEAR_HOLD_S, InHoleRelief,
)
from .fh_lab_backend import VisionSafetyStop
from .fh_prims import Quantity, Report
from .slide_skill import EntryEvidence


@dataclass(frozen=True)
class Parameter:
    rule: str
    description: str
    unit: str = ""
    minimum: float = 0.
    maximum: float = 0.
    choices: tuple = ()
    boolean: bool = False

    def accepts(self, value):
        if self.boolean:
            return isinstance(value, bool)
        if self.choices:
            return isinstance(value, str) and value in self.choices
        return (isinstance(value, Real) and not isinstance(value, (bool, np.bool_))
                and self.minimum <= value <= self.maximum)


PARAMETERS = {
    "observe": {"stage": Parameter("R1/R2", "Camera stage", choices=("coarse", "wrist", "close"))},
    "align_above": {
        "height_mm": Parameter("R1/R6/R8", "Tip clearance above the rim, from the L0 pre-entry waypoints",
                               "mm", 1., 2.),
        "yaw": Parameter("R1/R9", "Correction about the opening normal, opposite the observed yaw", "deg", -3., 3.),
    },
    "descend_entry": {
        "force_n": Parameter("R3", "Axial admittance setpoint", "N", .5, 1.5),
        "speed": Parameter("R4/R6", "Maximum descent speed", "mm/s", .05, .25),
    },
    "insert": {
        "target_n": Parameter("R10", "Starting axial target", "N", 1.5, 1.5),
        "speed_mm_s": Parameter("R10", "Custom axial feed cap (at most 0.5); 1 with pivot on selects r8e",
                               "mm/s", .05, ve.IN_HOLE_SPEED_MM_S),
        "pivot": Parameter("R12/R13", "Enable load-relieving pivot after entry",
                           choices=("on", "off", "stall_only")),
    },
    "seat_check": {
        "stall_s": Parameter("R10/S7", "Floor ramp window, or stationary window for a custom check", "s", .75, ve.FLOOR_STALL_S),
        "force_n": Parameter("R3/R10/S7", "Minimum axial support for seating evidence", "N", ve.SEAT_FORCE_N, ve.FLOOR_TARGET_MAX_N),
    },
    "unload": {
        "threshold_n": Parameter("R8/R12/S7", "Maximum residual axial load (also lateral with lateral_check)", "N", .06, .15),
        "dwell_s": Parameter("R8/R12/S7", "Continuous low-load hold", "s", .5, 1.5),
        "lateral_check": Parameter("R8/R12/S7", "Require low lateral load during the dwell", boolean=True),
    },
    "withdraw": {
        "height_mm": Parameter("R8/R13", "Fixed style only: clearance above the rim", "mm", 2., 3.),
        "speed_mm_s": Parameter("R8", "Fixed style only: lift speed, at most 0.4",
                                "mm/s", .05, ve.WITHDRAW_SPEED_MM_S),
        "cap_n": Parameter("R8/R10", "Total load stop during lift and hold (fixed style at most 2 N)",
                           "N", .5, ve.CAP_N),
        "style": Parameter("R8", "Withdrawal controller", choices=("compliant", "fixed")),
    },
    "relieve_in_hole": {
        "mode": Parameter("R8/R10/R12", "In-hole action",
                          choices=("comply", "probe", "shift", "turn", "feed", "extract")),
        "target_n": Parameter("R3", "Axial target, default 0.5 for relief and 1.5 for feed. "
                              "Comply defaults to 0.15 and accepts at most 0.3. Probe and shift accept at most 1.0", "N", 0., 1.5),
        "x_mm": Parameter("R8", "Shift on opening X. Combined XY travel is clipped at 0.10", "mm", -.10, .10),
        "y_mm": Parameter("R8", "Shift on opening Y. Combined XY travel is clipped at 0.10", "mm", -.10, .10),
        "axis": Parameter("R12", "Turn axis in the opening frame", choices=("pitch", "roll")),
        "angle_deg": Parameter("R12", "Signed right-hand turn about the tip, pitch about Y or roll about X",
                               "deg", -.8, .8),
        "accept_if_falling": Parameter("R12", "Reverse recent turn steps on a sustained filtered resultant or lateral rise",
                                       boolean=True),
        "then_feed": Parameter("R10/R12", "After comply relaxes, feed at 0.1 mm/s with a 3 s stall window",
                               boolean=True),
        "distance_mm": Parameter("R8", "Radial probe amplitude", "mm", .001, .02),
        "speed_mm_s": Parameter("R8/R10", "Feed speed cap 0.1–0.5. Extract schedules its own 0.05–0.2 speed",
                                "mm/s", .05, .5),
        "pivot": Parameter("R12", "Allow force-guided tip pivot in low-load deep feed", choices=("off", "on")),
        "stall_s": Parameter("R10", "Feed stall window for 0.025 mm progress", "s", .75, 5.),
        "max_travel_mm": Parameter("R10", "Feed command travel budget per call", "mm", .025, 3.),
    },
    "ease_down": {
        "depth_mm": Parameter("R8", "Maximum descent toward the height before the last lift", "mm", .05, 1.),
        "speed_mm_s": Parameter("R8", "Maximum descent speed", "mm/s", .05, .2),
        "max_n": Parameter("R8/R10", "Total load stop while easing down", "N", .5, 1.5),
    },
    "retreat": {
        "height_mm": Parameter("R8", "Relative fixed-XY lift, bounded by the L0 recovery waypoints", "mm", 0.1, 3.),
    },
}


class EpisodeLimit(Exception):
    """The backend cannot start the next update within the episode budget."""


class _GraspGuard(Exception):
    """A supplied grasp-motion monitor reached a rule limit."""


class _Controller(ve.VisionEntrySkill):
    """Keep the live filtering, guarded motion, approach and camera callback semantics."""

    measurement = None


@dataclass
class _Wrench:
    dt: float
    rows: deque = field(init=False)
    peak: np.ndarray = field(default_factory=lambda: np.zeros(5))
    slip: float | None = None
    rotation: float | None = None
    rotation_peak: float | None = None

    def __post_init__(self):
        self.rows = deque(maxlen=max(1, math.ceil(.25 / self.dt)))

    def add(self, force, moment):
        axial = float(force[2])
        lateral = float(np.linalg.norm(force[:2]))
        row = np.array([axial, lateral])
        if not np.isfinite(row).all() or not np.isfinite(moment).all():
            return
        self.rows.append(row)
        self.peak = np.maximum(self.peak, [abs(axial), lateral, np.linalg.norm(moment),
                                           max(0., -axial), np.linalg.norm(force)])

    def fill(self, report):
        if self.slip is not None:
            report.quantities["slip"] = Quantity(self.slip, unit="mm")
        if self.rotation_peak is not None:
            report.quantities["matched_rotation_peak"] = Quantity(
                self.rotation_peak, unit="deg", window_s=report.duration_s)
        if report.name == "withdraw" and self.rotation is not None:
            report.quantities["matched_rotation_final"] = Quantity(self.rotation, unit="deg")
        for key, value, unit in zip(
            ("peak_axial", "peak_lateral", "peak_moment", "peak_pull", "peak_load"),
            self.peak, ("N", "N", "N mm", "N", "N"), strict=True,
        ):
            if self.rows:
                report.quantities[key] = Quantity(float(value), unit=unit, window_s=report.duration_s)
        if self.rows:
            rows = np.asarray(self.rows)
            for index, key in enumerate(("axial", "lateral")):
                series = rows[:, index]
                se = float(np.std(series, ddof=1) / np.sqrt(len(rows))) if len(rows) > 1 else None
                report.quantities[key] = Quantity(float(series.mean()), se, "N", len(rows) * self.dt)


class _SamplingBackend:
    CONTACT_PHASES = {"vertical_entry", "insert", "unload", "withdraw", "withdraw_hold",
                      "l1_retreat", "retry_lift", "retry_clearance", "ease_down"}

    def __init__(self, backend, controller, *, slip_mm, matched_rotation_deg):
        self.backend = backend
        self.controller = controller
        self.deadline = math.inf
        self.enforce_contact_cap = False
        self.track_relief_noise = False
        self.seat_wrench_history = None
        self.relief_force_history = deque(maxlen=max(3, math.ceil(.25 / self.dt)))
        self.slip_mm = slip_mm
        self.matched_rotation_deg = matched_rotation_deg

    def __getattr__(self, name):
        return getattr(self.backend, name)

    @property
    def substeps(self):
        return self.backend.substeps

    @substeps.setter
    def substeps(self, value):
        self.backend.substeps = value

    @property
    def cap_n(self):
        return self.backend.cap_n

    @cap_n.setter
    def cap_n(self, value):
        self.backend.cap_n = value

    def _check_time(self, ticks):
        if self.backend.sim_time() + ticks * self.backend.dt > self.deadline + 1e-10:
            raise EpisodeLimit

    def rezero_bias(self, steps, *, settle_steps):
        self._check_time(steps + settle_steps)
        return self.backend.rezero_bias(steps, settle_steps=settle_steps)

    def _check_grasp(self, measurement):
        if self.slip_mm is not None:
            value = float(self.slip_mm())
            if not math.isfinite(value) or value < 0.:
                raise _GraspGuard("slip_monitor_invalid")
            measurement.slip = value
            if value > .15:
                raise _GraspGuard("slip_guard")
        if self.matched_rotation_deg is not None:
            value = float(self.matched_rotation_deg())
            if not math.isfinite(value) or value < 0.:
                raise _GraspGuard("rotation_monitor_invalid")
            measurement.rotation = value
            measurement.rotation_peak = max(value, measurement.rotation_peak or 0.)
            if value >= 1.:
                raise _GraspGuard("rotation_guard")

    def step(self, delta, turn):
        self._check_time(self.substeps)
        rows, flag = self.backend.step(delta, turn)
        measurement = self.controller.measurement
        if measurement is not None:
            for force, moment in rows:
                measurement.add(force, moment)
        if self.seat_wrench_history is not None:
            if self.controller.stage in ("insert", "reseat") and rows:
                end = self.backend.sim_time()
                self.seat_wrench_history.extend(
                    (end - (len(rows) - i - 1) * self.dt, np.array(force), np.array(moment))
                    for i, (force, moment) in enumerate(rows))
            else:
                self.seat_wrench_history.clear()
        contact = self.controller.stage in self.CONTACT_PHASES
        if (self.enforce_contact_cap or self.track_relief_noise) and contact:
            self.relief_force_history.extend(np.array(force) for force, _ in rows if np.isfinite(force).all())
        if self.enforce_contact_cap and contact:
            if any(not np.isfinite(force).all() or not np.isfinite(moment).all()
                   or np.linalg.norm(force) >= self.controller.contact_cap_n for force, moment in rows):
                flag = "cap"
            if measurement is not None and flag != "cap":
                self._check_grasp(measurement)
        return rows, flag


def _primitive(method):
    signature = inspect.signature(method)
    name = method.__name__

    @wraps(method)
    def call(self, *args, **kwargs):
        report = Report(name, {})
        try:
            bound = signature.bind(self, *args, **kwargs)
        except TypeError as exc:
            report.termination = "invalid_parameters"
            report.flags.append(str(exc))
            if not self._l0:
                report.allowed_next = self.allowed_next()
            return report
        if name == "withdraw":
            if self._l0 or bound.arguments.get("style") == "fixed":
                bound.arguments.setdefault("cap_n", 2.)
            if bound.arguments.get("style") == "fixed":
                bound.arguments.setdefault("speed_mm_s", .4)
        supplied = set(bound.arguments)
        bound.apply_defaults()
        report.params = {key: value for key, value in bound.arguments.items() if key != "self"}
        if self._l0:
            report.params.pop("lateral_check", None)
            report.params.pop("style", None)
            if name == "relieve_in_hole" and not bound.arguments["then_feed"]:
                report.params.pop("then_feed")
        else:
            for key, spec in PARAMETERS[name].items():
                if report.params[key] is None and key not in supplied:
                    continue
                if not spec.accepts(report.params[key]):
                    report.termination = "invalid_parameters"
                    report.flags.append(f"out_of_range:{key}:{spec.rule}")
            if name == "withdraw" and report.params["style"] == "fixed":
                speed = report.params["speed_mm_s"]
                if PARAMETERS[name]["speed_mm_s"].accepts(speed) and speed > .4:
                    report.termination = "invalid_parameters"
                    report.flags.append("out_of_range:speed_mm_s:R8")
            if report.flags:
                report.allowed_next = self.allowed_next()
                return report

        controller = self.controller
        start = self.b.sim_time()
        controller.measurement = _Wrench(self.b.dt)
        self._report = report
        try:
            report.termination = method(*bound.args, **bound.kwargs)
        except EpisodeLimit:
            self.state = "stopped"
            report.termination = "sim_time_limit"
        except _GraspGuard as exc:
            self.state = "stopped"
            report.termination = "grasp_guard"
            report.flags.append(str(exc))
        except VisionSafetyStop:
            if self._l0:
                raise
            self.state = "stopped"
            report.termination = "cap"
            report.flags.append("external_contact")
        finally:
            if report.termination in ("cap", "grasp_guard", "sim_time_limit"):
                self._lift_origin = None
            report.duration_s = self.b.sim_time() - start
            controller.measurement.fill(report)
            controller.measurement = None
            self._report = None
        observer = getattr(self, "_on_primitive", None)
        if not self._l0:
            report.allowed_next = (
                [] if report.termination in ("cap", "grasp_guard", "sim_time_limit") else self.allowed_next()
            )
        if observer is not None:
            observer(report)
        return report

    return call


@dataclass
class _Stroke:
    start: float
    best: float
    progressed: float
    branch: str | None = None
    pivot: float = 0.
    floor_stall: bool = False
    seat_ticks: int = 0
    pivot_blocked: bool = False


L1_DEEP_LOAD_N = 2.55
L1_BIND_LATERAL_N = .70
L1_BIND_AXIAL_N = 1.
L1_BIND_WINDOW_TICKS = 8
L1_BIND_PROGRESS_MM = .01
L1_BIND_LATERAL_RATE_N_S = 5.


def l1_axial_target(target, lateral_n, *, deep):
    limit = L1_DEEP_LOAD_N if deep else ve.SHANK_FEED_STOP_N
    return min(target, math.sqrt(max(0., limit**2 - lateral_n**2)))


def l1_bind_detected(history, raw_force, depth_mm, dt):
    lateral = float(np.linalg.norm(raw_force[:2]))
    history.append((depth_mm, lateral))
    if len(history) <= L1_BIND_WINDOW_TICKS or depth_mm < ve.DEEP_INSERT_DEPTH_MM:
        return False
    prior_depth, prior_lateral = history[0]
    lateral_rate = (lateral - prior_lateral) / (L1_BIND_WINDOW_TICKS * dt)
    return (raw_force[2] >= L1_BIND_AXIAL_N and lateral >= L1_BIND_LATERAL_N
            and depth_mm - prior_depth < L1_BIND_PROGRESS_MM
            and lateral_rate >= L1_BIND_LATERAL_RATE_N_S)


class VisionPrimitives:
    """One stateful episode over a VisionEntrySkill-compatible backend.

    capture(attempt, index) provides wrist Observations. Optional
    coarse_capture(controller, attempt) returns an Observation after head
    registration/positioning. Optional prepare(controller, observation, attempt)
    performs close verification. Motion from hooks uses controller.step/move.
    """

    pre_descent_correction = None

    def __init__(self, backend, capture, *, coarse_capture=None, prepare=None, log=None,
                 on_seat=None, slip_mm=None, matched_rotation_deg=None, _l0=False):
        self.b = backend
        self.controller = _Controller(backend, capture, prepare=prepare, log=log, on_seat=on_seat)
        self.controller.b = _SamplingBackend(backend, self.controller, slip_mm=slip_mm,
                                             matched_rotation_deg=matched_rotation_deg)
        self.controller.b.enforce_contact_cap = not _l0
        self.coarse_capture = coarse_capture
        self._l0 = _l0
        self._l1 = False
        self.observation = None
        self.attempt = 0
        self.state = "view"
        self.stroke = None
        self._lift_origin = None
        self._resume_insert = False
        self._seat_supported = False
        self._recovery_transitions = True
        self._unload_residual_axial = None
        self._report = None
        self.require_close = False
        self._prepared = False
        self._relief_shift_mm = 0.
        self._relief_turn_deg = 0.
        self.relax_turn = False
        self._extraction_clear = False
        self._needs_observation_pose = False
        self._retry_observation = False

    def _can_resume_insert(self):
        if self._l1:
            return self._resume_insert and self.state == "unloaded"
        return not self._l0 and (
            (self._resume_insert and self.state in ("contact", "floor_evidence", "unloaded"))
            or (self.state == "unload_failed" and self.controller.in_hole and self.stroke is not None)
        )

    def _can_insert(self):
        return self.state == "entry" or self._can_resume_insert()

    def _can_align(self):
        return (self.state == "observed" and self.observation is not None
                and (not self.require_close or self._prepared))

    def _can_unload(self):
        return self.state in ("floor_evidence", "contact", "entry", "eased", "unload_failed")

    def _can_withdraw(self, style="compliant"):
        if self.state == "unloaded":
            return True
        if self._l1:
            return style == "compliant" and self.state == "unload_failed"
        if not self._l0 and style == "compliant":
            return self._can_unload()
        return self.state == "unload_failed" and self._unload_residual_axial <= ve.UNLOAD_AXIAL_N

    def _can_retreat(self):
        return self.state in ("contact", "aligned", "unloaded", "withdrawn") and not self.controller.in_hole

    def allowed_next(self):
        legal = {
            "observe": self.state in ("view", "observed", "withdrawn"),
            "align_above": self._can_align(),
            "descend_entry": self.state == "aligned",
            "insert": self._can_insert(),
            "seat_check": self.state in ("floor_evidence", "contact"),
            "unload": self._can_unload(),
            "withdraw": self._can_withdraw(),
            "relieve_in_hole": not self._l0 and self._can_relieve(),
            "ease_down": self._lift_origin is not None,
            "retreat": self._can_retreat(),
        }
        return [name for name in PARAMETERS if legal[name]]

    def decision_state(self):
        """Compare deployable state at tool boundaries, independent of elapsed time."""
        c = self.controller
        observation = () if self.observation is None else tuple(self.observation.relative.round(6))
        tip = () if getattr(self.b, "frame_pose", True) is None else self.b.tip_est_mm()
        return (self.state, self.attempt, self._prepared, self._seat_supported, self._resume_insert,
                self._lift_origin, c.in_hole, observation,
                *np.round(np.r_[tip, c.force, c.raw_force, c.moment], 6))

    def _allow_unload_recovery(self):
        if self._recovery_transitions:
            c = self.controller
            self._unload_residual_axial = float(np.max(np.abs([c.raw_force[2], c.force[2]])))
            self.state = "unload_failed"

    def _q(self, key, value, unit="", *, window=None):
        self._report.quantities[key] = Quantity(value, unit=unit, window_s=window)

    def _flag(self, flag):
        self._report.flags.append(flag)

    def _cap(self, value):
        if self._l1:
            value = min(value, ve.CAP_N)
        self.controller.contact_cap_n = value
        if hasattr(self.b, "cap_n"):
            self.b.cap_n = value

    @contextmanager
    def _ticks(self):
        previous = self.b.substeps
        self.b.substeps = 1
        try:
            yield previous
        finally:
            self.b.substeps = previous

    @contextmanager
    def _feed_state(self):
        # The live descent clears the feed-progress flag when the stroke ends.
        try:
            yield
        finally:
            self.controller._feed_progressing = None

    @_primitive
    def observe(self, stage="wrist"):
        c = self.controller
        if not self._l0 and self.state not in ("view", "observed", "withdrawn"):
            return "invalid_state"
        if self._extraction_clear:
            read_pose = getattr(self.b, "realized_tip_est_mm", None)
            realized = read_pose() if read_pose is not None else None
            minimum = EXTRACT_CLEARANCE_MM + POST_EXTRACT_LIFT_MM
            height = self.b.tip_est_mm()[2]
            if (realized is None or not np.isfinite(realized).all() or not np.isfinite(height)
                    or min(height, realized[2]) < minimum - 1e-10
                    or not all(np.linalg.norm(force) <= .15 for force in (c.raw_force, c.force))):
                self.state = "stopped"
                self._flag("load_blocked")
                return "cap"
        first_report = len(c.calls)
        self._lift_origin = None
        if stage == "coarse":
            if self.coarse_capture is None:
                return "stage_unavailable"
            observation = self.coarse_capture(c, self.attempt)
            if observation is not None:
                self._vision_quantities(observation)
                return "coarse_localized"
            return "rejected"
        if stage == "close":
            if self.observation is None:
                return "invalid_state"
            if c.prepare is None:
                return "stage_unavailable"
            observation = c.prepare(c, self.observation, self.attempt)
        else:
            if not self._l0 and self._needs_observation_pose:
                if not self.b.return_to_observation(c):
                    self.state = "stopped"
                    return "cap"
                self._needs_observation_pose = False
                self._extraction_clear = False
                if self._retry_observation:
                    c.report("retry", "reobserve", self.b.sim_time())
                    self._retry_observation = False
            observation = c.observe(lambda index: c.capture(self.attempt, index))
        camera_reports = [row for row in c.calls[first_report:] if row.name == "observe"]
        if camera_reports:
            for reason in filter(None, camera_reports[-1].params["rejected"].split(",")):
                if reason != "need_pair" and reason not in self._report.flags:
                    self._flag(reason)
        if not self._l0 and observation is not None and observation.rejection():
            self._flag(observation.rejection())
            observation = None
        self.observation = observation
        self._prepared = stage == "close" and observation is not None
        self.state = "view" if observation is None else "observed"
        if observation is None:
            return "rejected"
        self._vision_quantities(observation)
        self._flag("head_wrist_agree")
        self._flag("frame_agreement" if camera_reports else "close_hook")
        return "accepted"

    def _vision_quantities(self, observation):
        self._q("tip_xy", observation.relative[:2], "mm")
        self._q("opening_xy_from_tip", -observation.relative[:2], "mm")
        self._q("yaw", float(observation.relative[2]), "deg")
        self._q("height", float(observation.relative[3]), "mm")
        self._q("head_wrist_gap", observation.opening_delta_mm, "mm")
        for key in ve.FIT_LIMITS:
            if key in observation.residuals:
                self._q(key, observation.residuals[key], "mm" if key.endswith("_mm") else "px")

    def _approach(self):
        return "aligned" if self.controller.approach(self.observation) else "cap"

    @_primitive
    def align_above(self, height_mm=1., yaw=None):
        c = self.controller
        if not self._can_align():
            return "invalid_state"
        observed_yaw = (self.observation.relative[2] + 180.) % 360. - 180.
        if yaw is None:
            yaw = -observed_yaw
            self._report.params["yaw"] = yaw
        if not self._l0:
            yaw_residual = (self.observation.relative[2] + yaw + 180.) % 360. - 180.
            self._q("predicted_yaw_error", float(yaw_residual), "deg")
            if abs(yaw_residual) > 1.:
                return "yaw_mismatch"
        if self._l0 or (height_mm == 1. and yaw == -observed_yaw):
            outcome = self._approach()
        else:
            shift = ve.TARGET_XY_MM - self.observation.relative[:2]
            if self.b.tip_est_mm()[2] < 2. - 1e-8:
                return "insufficient_clearance"
            finished = c.move("align_above", np.r_[shift, 0.], np.array([0., 0., yaw]))
            if finished and self.b.tip_est_mm()[2] > 2.:
                finished = c.move("approach", np.array([0., 0., 2. - self.b.tip_est_mm()[2]]), speed=5.)
            if finished:
                finished = c.move("approach", np.array([0., 0., height_mm - self.b.tip_est_mm()[2]]), speed=2.)
            outcome = "aligned" if finished else "cap"
        self._q("tip_xyz", self.b.tip_est_mm(), "mm")
        self._q("yaw_command", yaw, "deg")
        if outcome != "aligned":
            self.state = "stopped"
            if outcome == "cap":
                self._flag("free_air_sanity_trip")
            return outcome
        start = self.b.sim_time()
        settle = math.ceil((ve.SOFT_FAST_TARE_SETTLE_S if c.soft_contact_fast else .5) / self.b.dt)
        self.b.set_phase("pre_descent_hold")
        if self.b.rezero_bias(12, settle_steps=settle):
            self.state = "stopped"
            self._flag("free_air_sanity_trip")
            return "cap"
        if self.attempt == 0 and self.pre_descent_correction is not None:
            if not self.pre_descent_correction(settle + 12):
                self.state = "stopped"
                self._flag("free_air_sanity_trip")
                return "cap"
        c.report("pre_descent_tare", "completed", start, height_mm=float(self.b.tip_est_mm()[2]),
                 settle_s=settle * self.b.dt, samples=12)
        c.filter.y = None
        c.force = ve.ZERO.copy()
        c.raw_force = ve.ZERO.copy()
        c.moment = ve.ZERO.copy()
        bias_info = getattr(self.b, "bias_info", None)
        if bias_info is not None:
            bias = bias_info()
            self._q("tare_force", bias["bias_f_N"], "N", window=12 * self.b.dt)
            self._q("tare_moment", bias["bias_m_Nmm"], "N mm", window=12 * self.b.dt)
        else:
            self._flag("bias_unavailable")
        self._flag("free_air_sanity_pass")
        self._lift_origin = None
        self._resume_insert = False
        self.state = "aligned"
        if not self._l0:
            self._seat_supported = False
        return "tared"

    def _contact_stop(self, result, z, axial):
        self._q("height", float(self.b.tip_est_mm()[2]), "mm")
        if result in ("cap", "jam"):
            self._flag(result)
        self.controller.report("descent", result, self.stroke.start, height_mm=float(z), axial_n=float(axial))
        self.state = "stopped" if result == "cap" else "contact"
        return result

    def _entry_command(self, height, force_n, speed, ticks, *, r8e):
        c = self.controller
        if r8e:
            delta = c.admittance(height) / ticks
        else:
            # R3/R4. Keep a single vector-speed bound inside the rim band.
            lateral = np.zeros(2)
            if c.force[2] >= .10:
                lateral = c.gains.k_f * c.force[:2]
                lateral *= min(1., .20 / max(1e-9, np.linalg.norm(lateral)))
            dz = np.clip(4. * c.gains.kp_f * (c.force[2] - force_n), -speed, .25)
            velocity = np.r_[lateral, dz]
            velocity *= min(1., speed / max(1e-9, np.linalg.norm(velocity)))
            delta = velocity * c.T / ticks
        if np.linalg.norm(c.force[:2]) <= .05:
            delta[:2] = 0.
        return delta

    @_primitive
    def descend_entry(self, force_n=.5, speed=.25):
        if self.state != "aligned":
            return "invalid_state"
        c = self.controller
        start = self.b.sim_time()
        self._lift_origin = None
        self._relief_shift_mm = 0.
        self._relief_turn_deg = 0.
        self.stroke = stroke = _Stroke(start, self.b.tip_est_mm()[2], start)
        evidence = EntryEvidence(force_n)
        r8e = self._l0 or (force_n == ve.FORCE_N and speed == .25)
        free_ticks = support_ticks = tick = 0
        hard_support = False
        loaded_at = None
        lateral_travel = 0.
        with self._ticks() as ticks, self._feed_state():
            while self.b.sim_time() - start < 29.:
                now = self.b.sim_time()
                z = self.b.tip_est_mm()[2]
                axial, raw_axial = c.force[2], c.raw_force[2]
                if tick:
                    support_ticks = support_ticks + 1 if raw_axial >= .30 else 0
                    hard_support |= support_ticks >= ticks
                    free = z <= -ve.FREE_DEPTH_MM and abs(raw_axial) < .30 and np.linalg.norm(c.raw_force[:2]) < .50
                    free_ticks = free_ticks + 1 if free and not hard_support else 0
                    if tick % ticks == 0 and evidence.update(now - start, axial, z):
                        stroke.branch = "r6"
                    elif free_ticks >= ve.FREE_PERIODS * ticks:
                        stroke.branch = "free_descent"
                    if stroke.branch is not None:
                        stroke.best, stroke.progressed = z, now
                        c.report(stroke.branch, "entry", now, height_mm=float(z), drop_mm=evidence.drop_mm)
                        self._q("height", float(z), "mm")
                        self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                        self.state = "entry"
                        return stroke.branch
                if z <= stroke.best - .025:
                    stroke.best, stroke.progressed = z, now
                if r8e:
                    # VisionEntrySkill._descend sets this every tick; admittance() reads it.
                    c._feed_progressing = not now - stroke.progressed >= ve.STALL_S
                self._cap(ve.CAP_N)
                if min(axial, raw_axial) < -.5 or np.linalg.norm(c.raw_force) > ve.FEED_STOP_N:
                    break
                if not r8e and loaded_at is None and axial >= .30:
                    loaded_at = now
                if loaded_at is not None and now - loaded_at >= 5.:
                    self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                    return self._contact_stop("timeout", z, axial)
                if now - stroke.progressed >= ve.STALL_S and axial >= .30:
                    self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                    return self._contact_stop("rim_block", z, axial)
                tick += 1
                delta = self._entry_command(z, force_n, speed, ticks, r8e=r8e)
                if not r8e:
                    lateral_travel += np.linalg.norm(delta[:2])
                    if lateral_travel > 1.:
                        self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                        return self._contact_stop("timeout", z, axial)
                if c.step("vertical_entry", delta):
                    self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                    return self._contact_stop("cap", z, axial)
            else:
                self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
                return self._contact_stop("timeout", z, axial)
        self._q("drop", evidence.drop_mm, "mm", window=evidence.window_s)
        return self._contact_stop("jam", z, axial)

    def _insert_command(self, target, speed, pivot, lateral, *, deep, stalled, r8e=False):
        c, stroke = self.controller, self.stroke
        if self._l0 or r8e:
            if c.in_hole:
                return c.in_hole_command(target, lateral, stroke.pivot, deep=deep)
            delta = c.insert_delta(target)
            # Live capture feed: after confirmed entry, faster low-load descent below the mouth.
            if (ve.FAST_IN_HOLE_SPEED_MM_S > 0. and not stalled and -self.b.tip_est_mm()[2] >= ve.CAPTURE_FEED_DEPTH_MM
                    and np.linalg.norm(c.raw_force) < ve.CAPTURE_FEED_BELOW_N):
                feed = 16. * c.gains.kp_f * (c.force[2] - ve.INSERT_TARGET_N)
                speed = ve.SOFT_CONTACT_CAPTURE_FEED_MM_S if c.soft_contact else ve.CAPTURE_FEED_SPEED_MM_S
                if c.soft_contact_fast:
                    speed = ve.SOFT_FAST_CAPTURE_MM_S
                delta[2] = np.clip(feed, -speed, 0.) * self.b.dt
            return delta, ve.ZERO
        if not c.in_hole:
            delta = c.insert_delta(target)
            delta[2] = max(delta[2], -speed * self.b.dt)
            return delta, ve.ZERO
        pivot_enabled = (pivot == "on" or (pivot == "stall_only" and stalled))
        relieve = pivot_enabled and deep and .30 <= c.force[2] <= .5 and abs(c.raw_force[2]) <= .5
        delta, turn = c.in_hole_command(.5 if relieve else target, lateral, stroke.pivot,
                                         deep=relieve)
        delta[2] = max(delta[2], -speed * self.b.dt)
        if relieve:
            # Lateral relief and pivot get their own update with no axial feed.
            delta[2] = 0.
            turn *= min(1., max(0., .9 - stroke.pivot) / max(1e-9, np.linalg.norm(turn)))
        return delta, turn

    def _insert_evidence(self, start, start_z, z):
        stroke = self.stroke
        elapsed = self.b.sim_time() - start
        self._q("depth", float(-z), "mm")
        if elapsed:
            self._q("progress_rate", float((start_z - z) / elapsed), "mm/s", window=elapsed)
        self._q("stall_time", max(0., self.b.sim_time() - stroke.progressed), "s")
        self._q("pivot_travel", float(stroke.pivot), "deg")
        if not self._l0 and self.controller.b.matched_rotation_deg is None:
            self._flag("matched_rotation_unmeasured")

    def _record_seat(self, z, axial):
        self.controller.report("seat_check", "seated", self.stroke.start,
                               height_mm=float(z), axial_n=float(axial),
                               floor_stall=self.stroke.floor_stall)
        self.state = "floor_evidence"
        return "floor_evidence"

    @_primitive
    def insert(self, target_n=ve.INSERT_TARGET_N, speed_mm_s=ve.IN_HOLE_SPEED_MM_S, pivot="on"):
        resume = self._can_resume_insert()
        if not self._can_insert():
            return "invalid_state"
        start = self.b.sim_time()
        start_z = z = self.b.tip_est_mm()[2]
        if resume:
            self.stroke = _Stroke(start, z, start, branch=self.stroke.branch)
        self._resume_insert = False
        self._lift_origin = None
        c, stroke = self.controller, self.stroke
        r8e = self._l0 or (target_n == ve.INSERT_TARGET_N and speed_mm_s == ve.IN_HOLE_SPEED_MM_S and pivot == "on")
        if not r8e:
            speed_mm_s = min(speed_mm_s, .5)
        correction = np.zeros(2)
        bind_history = deque(maxlen=L1_BIND_WINDOW_TICKS + 1) if self._l1 else None
        try:
            with self._ticks() as ticks, self._feed_state():
                while self.b.sim_time() - stroke.start < (ve.IN_HOLE_DESCENT_TIMEOUT_S if
                                                          r8e and c.in_hole else 29.):
                    now = self.b.sim_time()
                    z = self.b.tip_est_mm()[2]
                    axial, raw_axial = c.force[2], c.raw_force[2]
                    load = np.linalg.norm(c.raw_force)
                    lateral_bind = bind_history is not None and l1_bind_detected(
                        bind_history, c.raw_force, -z, self.b.dt)
                    if z <= stroke.best - .025:
                        stroke.best, stroke.progressed = z, now
                    stalled = now - stroke.progressed >= ve.STALL_S
                    if r8e:
                        c._feed_progressing = not stalled
                    near_floor = -z >= ve.SEAT_DEPTH_MM - ve.SEAT_STALL_BAND_MM
                    at_depth = -z >= ve.SEAT_DEPTH_MM
                    supported = min(axial, raw_axial) > ve.SEAT_FORCE_N
                    stroke.seat_ticks = stroke.seat_ticks + 1 if at_depth and supported else 0
                    if stroke.seat_ticks >= 3 * ticks:
                        return self._record_seat(z, axial)
                    c.in_hole = c.in_hole or z <= -ve.IN_HOLE_DEPTH_MM
                    deep = c.in_hole and z <= -ve.DEEP_INSERT_DEPTH_MM
                    self._cap(ve.IN_HOLE_CAP_N if r8e and deep else ve.CAP_N)
                    if min(axial, raw_axial) < -.5 or (not c.in_hole and load > ve.FEED_STOP_N):
                        return self._contact_stop("jam", z, axial)
                    if not r8e and (z > ve.FREE_DEPTH_MM or (load >= ve.FEED_STOP_N and not near_floor)):
                        return self._contact_stop("jam", z, axial)
                    stall_time = max(0., now - stroke.progressed - ve.STALL_S)
                    stall_limit = (ve.FLOOR_STALL_S if near_floor else ve.IN_HOLE_STALL_S) if c.in_hole else ve.STALL_S
                    if not stroke.seat_ticks and stall_time >= stall_limit:
                        if near_floor and stalled and supported:
                            stroke.floor_stall = True
                            return self._record_seat(z, axial)
                        return self._contact_stop("jam", z, axial)
                    top_n = (ve.FLOOR_TARGET_MAX_N if near_floor else ve.IN_HOLE_TARGET_MAX_N) if c.in_hole else ve.CAP_N
                    if not r8e:
                        top_n = min(top_n, ve.FEED_STOP_N)
                    target = target_n + (top_n - target_n) * min(1., stall_time / stall_limit)
                    if stroke.seat_ticks or (not r8e and load >= ve.FEED_STOP_N):
                        delta, turn = ve.ZERO, ve.ZERO
                    else:
                        if self._l1 and c.in_hole:
                            limited = l1_axial_target(target, np.linalg.norm(c.force[:2]), deep=deep)
                            raw_stop = load >= (L1_DEEP_LOAD_N if deep else ve.SHANK_FEED_STOP_N)
                            stroke.pivot_blocked |= lateral_bind
                            limiter_stop = raw_stop or (limited < target and axial >= limited)
                            if stalled and (stroke.pivot_blocked or (limiter_stop and not near_floor)):
                                return self._contact_stop("limiter_stall", z, axial)
                            target = limited
                        delta, turn = self._insert_command(target, speed_mm_s, pivot, correction,
                                                           deep=deep, stalled=stalled, r8e=r8e)
                        if self._l1 and c.in_hole:
                            if raw_stop or stroke.pivot_blocked:
                                delta[2] = 0.
                            if stroke.pivot_blocked:
                                turn = ve.ZERO
                        if c.in_hole:
                            correction += delta[:2]
                            stroke.pivot += np.linalg.norm(turn)
                    if z <= -ve.SEAT_DEPTH_MM - 1.1 and delta[2] < 0:
                        c.report("seat_check", "seat_unconfirmed", stroke.start, height_mm=float(z))
                        self.state = "contact"
                        return "seat_unconfirmed"
                    if c.step("insert", delta, turn):
                        return self._contact_stop("cap", z, axial)
            return self._contact_stop("timeout", z, c.force[2])
        finally:
            self._insert_evidence(start, start_z, self.b.tip_est_mm()[2])

    @_primitive
    def seat_check(self, stall_s=ve.FLOOR_STALL_S, force_n=ve.SEAT_FORCE_N):
        if self.state not in ("floor_evidence", "contact"):
            return "invalid_state"
        c = self.controller
        start = self.b.sim_time()
        initial = self.b.tip_est_mm()[2]
        evidence = self.state == "floor_evidence"
        floor_stall = self.stroke.floor_stall
        support_s = 0.
        r8e = self._l0 or (stall_s == ve.FLOOR_STALL_S and force_n == ve.SEAT_FORCE_N)
        if r8e:
            support_s = (self.stroke.seat_ticks * self.b.dt if not floor_stall
                         else c.b.sim_time() - self.stroke.progressed)
        else:
            low_z = high_z = initial
            consecutive = 0
            with self._ticks():
                for _ in range(math.ceil(stall_s / self.b.dt)):
                    if c.step("insert"):
                        self.state = "stopped"
                        return "cap"
                    update = self.b.tip_est_mm()[2]
                    low_z, high_z = min(low_z, update), max(high_z, update)
                    supported = min(c.force[2], c.raw_force[2]) > force_n
                    consecutive = consecutive + 1 if supported and -update >= ve.SEAT_DEPTH_MM - ve.SEAT_STALL_BAND_MM else 0
            support_s = consecutive * self.b.dt
            floor_stall = high_z - low_z < .025
            evidence = floor_stall and consecutive >= math.ceil(stall_s / self.b.dt)
        self._q("depth", float(-self.b.tip_est_mm()[2]), "mm")
        self._q("depth_band_low", ve.SEAT_DEPTH_MM - ve.SEAT_STALL_BAND_MM, "mm")
        self._q("axial_support", float(min(c.force[2], c.raw_force[2])), "N")
        self._q("support_time", support_s, "s")
        self._q("floor_stall", bool(floor_stall), window=support_s if r8e else self.b.sim_time() - start)
        self._q("seated", bool(evidence))
        if not self._l0:
            self._resume_insert = not evidence and c.in_hole
            self._seat_supported = evidence
        return "supported" if evidence else "unconfirmed"

    @_primitive
    def unload(self, threshold_n=.15, dwell_s=.5, lateral_check=False):
        if not self._can_unload():
            return "invalid_state"
        return self._unload(threshold_n, dwell_s, lateral_check,
                            r8e=(threshold_n == ve.UNLOAD_AXIAL_N and not lateral_check))

    def _unload(self, threshold_n, dwell_s, lateral_check, *, r8e=False):
        c = self.controller
        resume_insert = ((not self._l0 or self._l1) and c.in_hole
                         and (self.state == "contact" or self._can_resume_insert()))
        initial_z = self.b.tip_est_mm()[2]
        if self._l0 or not self._recovery_transitions:
            self._lift_origin = None
        elif self._lift_origin is None:
            self._lift_origin = initial_z
        start = self.b.sim_time()
        self._cap(ve.IN_HOLE_CAP_N if self._l0 or r8e else ve.CAP_N)
        held = 0
        relieved = False
        if c.soft_contact_fast and r8e and not resume_insert:
            dwell_s = ve.SOFT_FAST_UNLOAD_HOLD_S
        unload_ticks = math.ceil(dwell_s / self.b.dt)
        backoff_limit = min(.5, max(0., -initial_z))
        result = "timeout"
        with self._ticks():
            while self.b.sim_time() - start < 6.:
                if min(c.force[2], c.raw_force[2]) <= -threshold_n:
                    result = "tension"
                    break
                remaining = backoff_limit - (self.b.tip_est_mm()[2] - initial_z)
                restart_n = ve.UNLOAD_RELIEF_START_N if self._l0 or r8e else threshold_n
                relieved = c.force[2] < (restart_n if relieved else ve.UNLOAD_RELIEF_STOP_N)
                dz = 0.
                if not relieved and c.raw_force[2] > 0.:
                    gain, top = (ve.UNLOAD_RELIEF_GAIN, ve.UNLOAD_RELIEF_SPEED_MM_S) if self._l0 or r8e else (2., .25)
                    if r8e and not resume_insert:
                        if c.soft_contact_fast:
                            top = ve.SOFT_FAST_UNLOAD_MM_S
                        elif c.soft_contact:
                            top = ve.SOFT_CONTACT_UNLOAD_MM_S
                    rate = np.clip(gain * (c.force[2] - .03), .04, top)
                    dz = min(max(0., remaining), self.b.dt * rate)
                    if (self._l0 or r8e) and top > .25:
                        dz = min(dz, (c.raw_force[2] + .03) / CI.K_AX_N_PER_MM)
                if c.step("unload", np.array([0., 0., dz])):
                    if c.diagnostics is not None:
                        c.diagnostics.unload(held, cap=True)
                    result = "cap"
                    break
                low = max(abs(c.force[2]), abs(c.raw_force[2])) < threshold_n
                if not self._l0 and lateral_check:
                    low &= max(np.linalg.norm(c.force[:2]), np.linalg.norm(c.raw_force[:2])) < threshold_n
                held = held + 1 if dz == 0. and low else 0
                if c.diagnostics is not None:
                    c.diagnostics.unload(held, moving=dz != 0.,
                                         raw_high=abs(c.raw_force[2]) >= threshold_n,
                                         filtered_high=abs(c.force[2]) >= threshold_n)
                if held >= unload_ticks:
                    result = "unloaded"
                    break
        self._q("residual_axial", float(c.force[2]), "N")
        self._q("residual_lateral", float(np.linalg.norm(c.force[:2])), "N")
        self._q("hold", held * self.b.dt, "s")
        self._q("relief_travel", float(self.b.tip_est_mm()[2] - initial_z), "mm")
        self._resume_insert = resume_insert and result == "unloaded"
        self.state = "unloaded" if result == "unloaded" else "stopped"
        if (not self._l0 or self._l1) and result in ("timeout", "tension"):
            self._allow_unload_recovery()
        else:
            self._lift_origin = None
        c.report("unload", result, start, **({"hold_s": held * self.b.dt} if result == "unloaded" else {}))
        return result

    @_primitive
    def withdraw(self, height_mm=ve.WITHDRAW_HEIGHT_MM, speed_mm_s=ve.WITHDRAW_SPEED_MM_S,
                 cap_n=ve.CAP_N, style="compliant"):
        if not self._can_withdraw(style):
            return "invalid_state"
        c = self.controller
        compliant = ve.COMPLIANT_WITHDRAW if self._l0 else style == "compliant"
        if not self._l0 and compliant and self.state != "unloaded":
            unload = self._unload(ve.UNLOAD_AXIAL_N, .5, False, r8e=True)
            if unload != "unloaded":
                return unload
        start = self.b.sim_time()
        start_z = self.b.tip_est_mm()[2]
        self._lift_origin = None
        self._resume_insert = False
        self._cap(cap_n if self._l0 else min(cap_n, ve.CAP_N if compliant else 2.))
        if compliant:
            with self._ticks():
                result = self._compliant_withdraw()
            hold_s = ve.SOFT_FAST_FINAL_HOLD_S if c.soft_contact_fast else .5
            held = math.ceil(hold_s / self.b.dt) if result == "clear" else 0
        else:
            result, held = self._fixed_withdraw(height_mm, speed_mm_s, start, start_z)
        lift = float(self.b.tip_est_mm()[2] - start_z)
        if lift > 1e-8 and result != "cap":
            self._lift_origin = start_z
        self._q("realized_lift", lift, "mm")
        self._q("hold", held * self.b.dt, "s")
        self._q("cap_hit", result == "cap")
        if not self._l0 and c.b.matched_rotation_deg is None:
            self._flag("matched_rotation_unmeasured")
        self.state = "done" if result == "clear" else "stopped"
        if not self._l0 and self._recovery_transitions and result == "clear" and not self._seat_supported:
            self.state = "withdrawn"
            self._needs_observation_pose = True
            self.observation = None
            self._prepared = False
            self.stroke = None
            c.in_hole = False
            self.attempt += 1
        c.report("withdraw", result, start, **({"hold_s": held * self.b.dt} if result == "clear" else {}))
        return result

    def _can_relieve(self):
        return self.controller.in_hole and self.stroke is not None and self.state in (
            "entry", "contact", "unload_failed", "unloaded", "floor_evidence")

    @_primitive
    def relieve_in_hole(self, mode, target_n=None, x_mm=0., y_mm=0., axis=None, angle_deg=0.,
                        accept_if_falling=False, distance_mm=.02, speed_mm_s=None,
                        pivot="off", stall_s=.75, max_travel_mm=1., then_feed=False):
        if not self._can_relieve():
            return "invalid_state"
        speed = speed_mm_s if speed_mm_s is not None else (.2 if mode == "extract" else .25)
        defaults = {"feed": 1.5, "comply": .15}
        target = target_n if target_n is not None else defaults.get(mode, .5)
        if ((mode in ("probe", "shift") and target > 1.)
                or (mode == "turn" and axis not in ("pitch", "roll"))
                or (mode == "extract" and speed > .2)
                or (mode == "feed" and speed < .1)
                or (mode == "comply" and not 0. <= target <= .30)
                or (then_feed and mode != "comply")):
            return "invalid_parameters"

        time_s = {"comply": 10., "probe": 2., "shift": 2., "turn": 5., "feed": FEED_TIME_S, "extract": 90.}[mode]
        legacy_extract = self._l0 and self._l1 and not self.relax_turn
        recovery_end = getattr(self, "_relax_deadline", None)
        recovering = recovery_end is not None and mode in ("comply", "feed")
        guarded_extract = mode == "extract" and self._l0 and self._l1 and self.relax_turn
        compliant_extract = guarded_extract and self._relax_pull_pending
        limit = FEED_ENVELOPE_N if recovering or guarded_extract else HARD_STOP_N
        relief = InHoleRelief(self.controller, self._q, time_s, limit=limit)
        if recovering:
            relief.end = min(relief.end, recovery_end)
        if compliant_extract:
            relief.end = min(relief.end, self.controller.b.deadline)
        self._cap(limit)
        self._lift_origin = None
        self._resume_insert = False
        if mode != "extract":
            self._seat_supported = False
        self._q("start_depth", float(-relief.origin[2]), "mm")
        try:
            with self._ticks() as ticks:
                if relief.hard_stop:
                    return self._relief_result(mode, "cap")
                if mode == "probe":
                    result = relief.probe(target, distance_mm)
                elif mode == "shift":
                    vector = np.array([x_mm, y_mm])
                    result, traveled = relief.shift(target, vector, min(.10, .20 - self._relief_shift_mm))
                    self._relief_shift_mm += traveled
                    self._q("shift_travel", traveled, "mm")
                    self._q("cumulative_shift", self._relief_shift_mm, "mm")
                elif mode == "turn":
                    result, achieved = relief.turn(target, axis, angle_deg, accept_if_falling)
                    self._q("achieved_turn", achieved, "deg")
                elif mode == "comply":
                    budget = min(COMPLY_CALL_DEG, COMPLY_INSERT_DEG - self._relief_turn_deg)
                    try:
                        result = relief.comply(target, budget, then_feed=then_feed, travel=max_travel_mm,
                                               ticks=ticks, stroke=self.stroke, recovery=recovering,
                                               release_tension=recovering and self._relax_release_tension)
                    finally:
                        self._relief_turn_deg += relief.turn_travel
                elif mode == "feed":
                    result = relief.feed(target, speed, pivot, stall_s, max_travel_mm, ticks, self.stroke,
                                         floor_target=ve.INSERT_TARGET_N if recovering else None)
                else:
                    result = relief.compliant_extract() if compliant_extract else relief.extract(speed, legacy=legacy_extract)
                    self._extraction_clear = result == "extracted" and not legacy_extract
        finally:
            depth = float(-self.b.tip_est_mm()[2])
            self._q("end_depth", depth, "mm")
            self._q("progress", depth + float(relief.origin[2]), "mm")
            self._q("peak_raw_resultant", relief.peak, "N")
            relief.signals()

        return self._relief_result(mode, result)

    def _relief_result(self, mode, result):
        if result == "cap":
            self.state = "stopped"
        elif result == "floor_evidence":
            self.state = "floor_evidence"
        elif result == "extracted":
            self.state = "withdrawn"
            self._needs_observation_pose = True
            self.observation = None
            self._prepared = False
            self.stroke = None
            self.controller.in_hole = False
            self.attempt += 1
        else:
            self.state = "contact"
        if mode == "extract":
            if result != "extracted":
                self._flag(result)
            return "extracted" if result == "extracted" else "stuck"
        return result

    @_primitive
    def ease_down(self, depth_mm, speed_mm_s=.2, max_n=1.):
        if self._l0 or self._lift_origin is None:
            return "invalid_state"
        c = self.controller
        start_z = self.b.tip_est_mm()[2]
        target_z = max(self._lift_origin, start_z - depth_mm)
        deadline = self.b.sim_time() + (start_z - target_z) / speed_mm_s + 1.
        self._cap(ve.CAP_N)
        # Include the wrench at the interrupted lift, even when it prevents motion.
        c.measurement.add(c.raw_force, c.moment)
        has_travel = start_z - target_z > 1e-8
        if has_travel:
            self.state = "stopped"
            self._resume_insert = False
        try:
            with self._ticks():
                while True:
                    loads = np.array([np.linalg.norm(c.raw_force), np.linalg.norm(c.force)])
                    if not np.isfinite(loads).all() or loads.max() >= ve.CAP_N:
                        return "cap"
                    if not has_travel:
                        return "no_travel"
                    if loads.max() >= max_n:
                        self.state = "eased"
                        return "loaded"
                    remaining = self.b.tip_est_mm()[2] - target_z
                    if remaining <= 1e-8:
                        self.state = "eased"
                        return "eased"
                    if self.b.sim_time() >= deadline:
                        self._lift_origin = None
                        return "timeout"
                    dz = min(remaining, speed_mm_s * self.b.dt)
                    if c.step("ease_down", np.array([0., 0., -dz])):
                        return "cap"
        finally:
            self._q("realized_descent", float(max(0., start_z - self.b.tip_est_mm()[2])), "mm")

    def _compliant_withdraw(self):
        """Live r8 withdrawal: VisionEntrySkill.compliant_pull to the rim clearance (rim at z = 0, target
        WITHDRAW_HEIGHT_MM), then a 0.5 s hold that needs one control period below WITHDRAW_CLEAR_RESIDUAL_N."""
        c = self.controller
        hold_s = .5
        if c.soft_contact_fast:
            result = c.compliant_pull(0., clear_height_mm=EXTRACT_CLEARANCE_MM, clear_hold_s=PULL_CLEAR_HOLD_S)
            hold_s = ve.SOFT_FAST_FINAL_HOLD_S
        else:
            result = c.compliant_pull(0.)
        self._q("pull", result)
        if result != "clear":
            return result
        low_ticks = 0
        for _ in range(math.ceil(hold_s / self.b.dt)):
            if c.step("withdraw_hold"):
                return "cap"
            unloaded = max(np.linalg.norm(c.raw_force), np.linalg.norm(c.force)) < ve.WITHDRAW_CLEAR_RESIDUAL_N
            low_ticks = low_ticks + 1 if unloaded else 0
        self._q("clear_low_load_hold", low_ticks * self.b.dt, "s")
        if low_ticks < math.ceil(c.T / self.b.dt):
            return "loaded_at_clearance"
        return "clear"

    def _fixed_withdraw(self, height_mm, speed_mm_s, start, start_z):
        """Fixed-XY lift at speed_mm_s (public tool, and L0 when COMPLIANT_WITHDRAW is off)."""
        c = self.controller
        result = "clear"
        held = 0
        with self._ticks():
            deadline = start + max(6., max(0., height_mm - start_z) / speed_mm_s + 1.)
            while (remaining := height_mm - self.b.tip_est_mm()[2]) > 1e-8:
                if self.b.sim_time() >= deadline:
                    result = "timeout"
                    break
                if not self._l0 and min(c.force[2], c.raw_force[2]) < -.5:
                    result = "extraction"
                    break
                dz = min(remaining, speed_mm_s * self.b.dt)
                if c.step("withdraw", np.array([0., 0., dz])):
                    result = "cap"
                    break
            if result == "clear":
                for _ in range(math.ceil(.5 / self.b.dt)):
                    if not self._l0 and min(c.force[2], c.raw_force[2]) < -.5:
                        result = "extraction"
                        break
                    if c.step("withdraw_hold"):
                        result = "cap"
                        break
                    held += 1
        return result, held

    @_primitive
    def retreat(self, height_mm=None):
        return self._retreat(height_mm, "l1_retreat")

    def _retreat(self, height, phase):
        c = self.controller
        if not self._l0 and not self._can_retreat():
            return "invalid_state"
        z = self.b.tip_est_mm()[2]
        self._lift_origin = None
        if self._l0:
            result = c.retreat(phase, height)
        else:
            free_air = self.state in ("aligned", "withdrawn") and z > 0.
            retry = (height is None and self.state == "contact" and self.attempt == 0
                     and c.calls and c.calls[-1].termination in ("rim_block", "jam"))
            if retry:
                height = max(2., 2. - z)
                result = c.retreat("retry_lift", 2.)
                if result == "clear" and height > 2.:
                    result = c.retreat("retry_clearance", height - 2.)
            elif height is None or free_air:
                result = c.retreat(phase, max(2., 2. - z) if height is None else height,
                                   check_tension=not free_air)
            else:
                result = self._guarded_retreat(phase, height, z)
            self.observation = None
            if (result == "clear" and (self.attempt == 0 or self.state == "withdrawn")
                    and self.b.tip_est_mm()[2] >= 2. - 1e-8):
                if self.state != "withdrawn":
                    self.attempt += 1
                self.state = "view"
                if retry:
                    self._needs_observation_pose = True
                    self._retry_observation = True
            else:
                self.state = "stopped"
        lift = float(self.b.tip_est_mm()[2] - z)
        if lift > 1e-8 and result != "cap":
            self._lift_origin = z
        self._q("realized_lift", lift, "mm")
        return result

    def _guarded_retreat(self, phase, height, start_z):
        c = self.controller
        self._cap(2.)
        deadline = self.b.sim_time() + max(6., height / .4 + 1.)
        with self._ticks():
            while self.b.sim_time() < deadline:
                remaining = height - (self.b.tip_est_mm()[2] - start_z)
                if remaining <= 1e-8:
                    return "clear"
                if min(c.force[2], c.raw_force[2]) < -.5:
                    ease = np.array([0., 0., -.2 * self.b.dt])
                    return "cap" if c.step(phase, ease) else "extraction"
                if max(np.linalg.norm(c.force), np.linalg.norm(c.raw_force)) >= 2.:
                    return "loaded"
                dz = min(remaining, (.02 / c.T) * self.b.dt)
                if c.step(phase, np.array([0., 0., dz])):
                    return "cap"
        return "timeout"

    @_primitive
    def _retry_lift(self, height_mm):
        return self._retreat(height_mm, "retry_lift")

    @_primitive
    def _retry_clearance(self, height_mm):
        return self._retreat(height_mm, "retry_clearance")

    @_primitive
    def _return_to_view(self):
        c = self.controller
        if not self.b.return_to_observation(c):
            return "return_failed"
        c.report("retry", "reobserve", self.b.sim_time())
        self.state = "view"
        self.attempt += 1
        return "reobserve"
