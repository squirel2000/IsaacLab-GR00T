"""HDMI S2–S7 controller using command/FK, gel wrench and an in-hand displacement estimate.

The caller supplies the S1 vision residual, opening geometry, initial tool tilt
and a displacement monitor referenced to the verified in-hand pose at S1.
This controller uses mm, degrees, N and the ForceHarness socket frame (+z out).
"""

from collections import deque
import math

import numpy as np
from scipy.spatial.transform import Rotation

try:
    from .fh_prims import Primitives, Quantity, Report
    from .compliant_insert import K_AX_N_PER_MM
except ImportError:  # script-style imports used by the existing HDMI tools
    from fh_prims import Primitives, Quantity, Report
    from compliant_insert import K_AX_N_PER_MM

F_D = .5
FORCE_CAP_N = 3.
SLIP_LIMIT_MM = .15
TIME_LIMIT_S = 30.
SLIDE_MM_S = .5
RIM_APPROACH_MM_S = .25
RIM_APPROACH_RADIUS_MM = 1.25
OVER_MM = 1.
LOCAL_RADIUS_MM = 1.5
# Midpoint of the r2 S3/S4 sweep [-0.50, +1.30] mm along the
# opening's positive long axis. The CAD clearance maximum is at +0.438 mm.
CAPTURE_BIAS_MM = .4
LOCAL_STATION_MM = .8
STEP_MM = .2
STANDOFF_MM = .30
LOADED_TRAVEL_MM = 1.
LOADED_SEARCH_S = 5.
EXTRACTION_LIMIT_N = .5
# CAD reference used by the capture calibration in s1c_geometry_evidence.json.
BODY_TIP_MM = np.array([.4188584674, .4030392321, .0961053867])
BOTTOM_MM = np.array([[-2.225, 6.95, 0.], [-2.225, -6.95, 0.], [.445, -6.95, 0.],
                      [2.225, -5.56, 0.], [2.225, 5.699, 0.], [.445, 6.95, 0.]]) - BODY_TIP_MM
WALL_REACTION_N = 1.5
SEARCH_WALL_REACTION_N = .55
BACKOFF_MM = .1
TILT_DEG = 5.
MU = .2
SEAT_HEIGHT_MM = -9.86 + BODY_TIP_MM[2]
ZERO = np.zeros(3)


def stop(reason):
    return ZERO, ZERO, reason


def wall_reaction(force, sliding_direction, mu=MU):
    return np.asarray(force[:2]) + mu * max(0., force[2]) * np.asarray(sliding_direction)


def direction_from_reaction(force, sliding_direction, mu=MU):
    """Remove estimated Coulomb drag and follow the remaining wall reaction."""
    reaction = wall_reaction(force, sliding_direction, mu)
    length = np.linalg.norm(reaction)
    return reaction / length if length >= .25 else None


def opening_axes(polygon):
    """Derive the short axis and half-width from the longest straight edge."""
    points = np.asarray(polygon, dtype=float)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or not np.isfinite(points).all():
        raise ValueError("expected a finite opening polygon in mm")
    edges = np.roll(points, -1, axis=0) - points
    lengths = np.linalg.norm(edges, axis=1)
    i = np.argmax(lengths)
    if lengths[i] == 0:
        raise ValueError("degenerate opening polygon")
    short_axis = np.array([edges[i, 1], -edges[i, 0]]) / lengths[i]
    if short_axis[np.argmax(abs(short_axis))] < 0:
        short_axis *= -1
    return short_axis, np.ptp(points @ short_axis) / 2


class EntryEvidence:
    """Freeze a pre-drop support height through a short force fall and reload."""

    window_s = 4.
    verify_s = .75
    drop_required_mm = .15

    def __init__(self, contact_force_n=F_D):
        self.threshold_n = .3 * contact_force_n
        self.reset()

    def reset(self):
        self.support = deque(maxlen=4)
        self.references = deque()
        self.loaded = None
        self.low_samples = 0
        self.drop_mm = 0.

    def update(self, t, axial, tip_z):
        if axial >= self.threshold_n:
            self.support.append((axial, tip_z))
            if len(self.support) == self.support.maxlen:
                force, height = np.median(self.support, axis=0)
                self.references.append((t, force, height))
        else:
            self.support.clear()
        while self.references and t - self.references[0][0] > self.window_s:
            self.references.popleft()
        if self.loaded is not None and t - self.loaded[0] > self.window_s:
            self.loaded = None
        if self.loaded is None:
            for time, force, height in self.references:
                if force - axial >= .01 and height - tip_z >= .005:
                    self.loaded = (time, height)
                    break
        unloaded = -EXTRACTION_LIMIT_N <= axial < self.threshold_n
        self.low_samples = self.low_samples + 1 if unloaded else 0
        self.drop_mm = 0. if self.loaded is None else self.loaded[1] - tip_z
        return self.low_samples >= 2 and self.drop_mm >= self.drop_required_mm

    @property
    def candidate(self):
        return self.loaded is not None and self.low_samples > 0


class SlideSkill(Primitives):
    """One attempt at the contact-slide chain. Each stage returns a ForceHarness Report."""

    def __init__(self, backend, *, slip_estimate_mm, opening_polygon=None, contact_force_n=F_D, tilt_deg=TILT_DEG, log=None):
        super().__init__(backend, log=log)
        self.slip_estimate_mm = slip_estimate_mm
        if not .5 <= contact_force_n <= 1.5:
            raise ValueError("contact force must be in the R3 range [0.5, 1.5] N")
        if not 5. <= tilt_deg <= 10.:
            raise ValueError("tilt must be in the R5 range [5, 10] degrees")
        self.contact_force_n = contact_force_n
        self.tilt_deg = tilt_deg
        self.yaw = Rotation.identity()
        self.leading = ZERO.copy()
        self.search_direction = None
        self.loaded_travel_mm = 0.
        self.search_started_s = None
        self.search_ended_s = None
        self.entry_dip_z = None
        if opening_polygon is None:
            opening_polygon = ((-3., -8.), (3., -8.), (3., 8.), (-3., 8.))
        self.short_axis, self.half_width = opening_axes(opening_polygon)
        self.deadline = math.inf
        self.wall_direction = None
        self.entry = EntryEvidence(contact_force_n)
        self.tilt = Rotation.identity()
        self.seat_samples = 0

    def _stage(self, name, law, *, max_s=TIME_LIMIT_S, recovery=False, rotating=False, wall_guard=False, **params):
        slip = 0.
        over_wall = 0
        first_reaction = None
        motion = np.zeros(2)
        search = name in ("directed_slide", "local_contact_search")
        wall_threshold = SEARCH_WALL_REACTION_N if search else WALL_REACTION_N
        before_entry = self.search_started_s is not None and self.search_ended_s is None
        loaded_deadline = self.search_started_s + LOADED_SEARCH_S if before_entry else math.inf

        def supervised(s):
            nonlocal slip, over_wall, motion, first_reaction
            if not recovery:
                slip = float(self.slip_estimate_mm())
                if not math.isfinite(slip) or slip < 0.:
                    return stop("slip_signal_invalid")
                if slip >= SLIP_LIMIT_MM:
                    return stop("slip")
                if self.b.sim_time() >= self.deadline - self.b.period_s - 1e-9:
                    return stop("timeout")
                if max(np.linalg.norm(s["f"]), np.linalg.norm(s["f_raw"])) >= FORCE_CAP_N:
                    return stop("jam")
            if self.b.sim_time() >= loaded_deadline - self.b.period_s - 1e-9:
                return stop("loaded_time_budget")
            if wall_guard:
                reaction = wall_reaction(s["f"], motion)
                over_wall = over_wall + 1 if np.linalg.norm(reaction) > wall_threshold else 0
                if over_wall >= 2:
                    self.wall_direction = first_reaction
                    return stop("wall_block")
                if over_wall:
                    first_reaction = direction_from_reaction(s["f"], motion)
                    if search and np.linalg.norm(motion) > .9:
                        long_axis = np.array([-motion[1], motion[0]])
                        across = reaction @ long_axis
                        along = reaction @ motion
                        # Take the cross-track reaction when it is resolved.
                        # A long signed lever also identifies a caught rim end.
                        if abs(across) >= .35:
                            first_reaction = np.sign(across) * long_axis
                        elif along < -.35 and abs(s["m"][2] / along) > 3.:
                            first_reaction = np.sign(s["m"][2] / along) * long_axis
                    return ZERO, ZERO, None
            d_pos, turn, reason = law(s)
            if rotating and np.linalg.norm(s["cum_rv"] + turn[:2]) > self.guard.max_rot_deg + 1e-9:
                return stop("continue_rotation")
            if wall_guard and not reason:
                length = np.linalg.norm(d_pos[:2])
                if length > 1e-9:
                    motion = np.asarray(d_pos[:2]) / length
            if before_entry and not reason:
                travel = float(np.linalg.norm(d_pos[:2]))
                if self.loaded_travel_mm + travel > LOADED_TRAVEL_MM + 1e-9:
                    return stop("loaded_travel_budget")
                self.loaded_travel_mm += travel
            if rotating and not reason:
                self.tilt = Rotation.from_rotvec(turn, degrees=True) * self.tilt
            return d_pos, turn, reason

        deadline = self.b.sim_time() + max_s
        if not recovery:
            deadline = min(deadline, self.deadline, loaded_deadline)
        while True:
            rep = Report(name, params)
            remaining = max(0., deadline - self.b.sim_time())
            # Each call starts and finishes with a quiet period. Leave room
            # for both before issuing any commands under the search deadline.
            if not recovery and remaining < 2. * self.b.period_s - 1e-9:
                rep.termination = "loaded_time_budget" if deadline == loaded_deadline else "timeout"
                self.calls.append(rep)
            else:
                self._run(rep, supervised, remaining, settle_s=self.b.period_s, use_seated_handover=False)
            if rep.termination == "time_limit":
                rep.termination = "timeout"
            rep.flags.insert(0, rep.termination)
            rep.quantities["slip_estimate"] = Quantity(slip, None, "mm")
            if self._log:
                self._log(rep)
            if rep.termination != "continue_rotation":
                return rep

    def _axial_step(self, state, target=None, *, gain_scale=2.):
        # CI's nominal .3 loop gain, scaled for the unfiltered axial sample.
        if target is None:
            target = self.contact_force_n
        axial = state["f_raw"][2]
        dz = self.gains.kp_f * self.b.period_s * gain_scale * (axial - target)
        # Keep downward commands inside the elastic force headroom.
        lateral = np.linalg.norm(state["f"][:2])
        headroom = max(0., math.sqrt(max(0., 2.8**2 - lateral**2)) - max(0., axial))
        return max(dz, -headroom / K_AX_N_PER_MM)

    def tilt_touch(self, target_xy, direction, distance, est_yaw, start_tilt_xy, start_yaw=0.):
        """S2. Traverse to the short point in free air, then tilt and load."""
        tilt_axis = np.r_[-direction[1], direction[0], 0.]
        goal = Rotation.from_rotvec(self.tilt_deg * tilt_axis, degrees=True)
        yaw = Rotation.from_euler("z", start_yaw + est_yaw, degrees=True)
        tilted = (goal * yaw).apply(BOTTOM_MM)
        front = tilted[:, 2] <= tilted[:, 2].min() + 1e-8
        self.leading = BOTTOM_MM[front].mean(axis=0)
        leading_offset = (goal * yaw).apply(self.leading)
        # Short-axis standoff applies to the material edge. Preserve the CAD
        # centre bias along the long axis even when the leading point is a corner.
        precontact = target_xy - (distance + leading_offset[:2] @ direction) * direction
        current = self.b.tip_est_mm()[:2]
        segments = max(1, math.ceil(np.linalg.norm(precontact - current) / self.guard.max_lateral_mm))

        for xy in np.linspace(current, precontact, segments + 1)[1:]:
            def approach(s):
                delta = xy - s["tip"][:2]
                if np.linalg.norm(delta) <= 1e-6:
                    return stop("at_precontact")
                if s["f"][2] >= .3:
                    return stop("precontact_obstructed")
                length = np.linalg.norm(delta)
                return np.r_[delta * min(1., 2. * self.b.period_s / length), 0.], ZERO, None

            rep = self._stage("precontact", approach, target_xy_mm=xy)
            if rep.termination != "at_precontact":
                return rep

        self.tilt = (Rotation.from_rotvec(np.r_[start_tilt_xy, 0.], degrees=True)
                     * Rotation.from_euler("z", start_yaw, degrees=True))
        self.yaw = yaw
        target = goal * yaw
        stable = 0

        def law(s):
            nonlocal stable
            axial = s["f"][2]
            if axial >= .3 and math.isinf(self.deadline):
                self.deadline = self.b.sim_time() + TIME_LIMIT_S
            remaining = (target * self.tilt.inv()).as_rotvec(degrees=True)
            angle = np.linalg.norm(remaining)
            if angle > 1e-6:
                step = .5 if axial < .3 else .15
                rotation = remaining * min(1., step / angle)
                return [0., 0., max(0., self._axial_step(s))], rotation, None
            stable = stable + 1 if .7 * self.contact_force_n <= axial <= 1.3 * self.contact_force_n else 0
            if stable >= 3:
                return stop("contact")
            return [0., 0., self._axial_step(s, gain_scale=6. if axial < .3 else 3.)], ZERO, None

        rep = self._stage("tilt_touch", law, rotating=True, tilt_deg=self.tilt_deg, force_n=self.contact_force_n,
                          precontact_xy_mm=precontact, yaw_correction_deg=est_yaw,
                          leading_in_body_mm=self.leading)
        return rep

    def _track_entry(self, s):
        return self.entry.update(self.b.sim_time(), s["f"][2], s["tip"][2] + self.tilt.apply(self.leading)[2])

    def stroke_target(self, origin, short_axis):
        """Offset the body reference along the socket long axis."""
        return origin + CAPTURE_BIAS_MM * np.array([-short_axis[1], short_axis[0]])

    def _slide_step(self, s, direction, distance, *, near_opening=False):
        axial = s["f"][2]
        gate = np.clip((axial - self.entry.threshold_n) / (.4 * self.contact_force_n), 0., 1.)
        gate *= np.clip((2.4 - np.linalg.norm(s["f"][:2])) / .9, 0., 1.)
        gate *= np.clip((2.45 - s["f_raw"][2]) / 1.1, 0., 1.)
        reaction = np.linalg.norm(wall_reaction(s["f"], direction))
        gate *= np.clip((SEARCH_WALL_REACTION_N - reaction) / .3, .2, 1.)
        speed = RIM_APPROACH_MM_S if near_opening else SLIDE_MM_S
        available = LOADED_TRAVEL_MM - self.loaded_travel_mm if self.search_started_s is not None else math.inf
        if available <= 1e-7:
            return stop("loaded_travel_budget")
        step = min(distance, available, speed * self.b.period_s * gate)
        return np.r_[step * direction, self._axial_step(s)], ZERO, None

    def directed_slide(self, direction, target_xy, stop_xy=None):
        """S3. Follow the line through the vision estimate up to its overshoot boundary."""
        stop_xy = target_xy + OVER_MM * direction if stop_xy is None else stop_xy

        def law(s):
            self._track_entry(s)
            if self.entry.candidate:
                return stop("entry_candidate")
            remain = float((stop_xy - s["tip"][:2]) @ direction)
            if remain <= 1e-6:
                return stop("overshoot")
            if np.linalg.norm(s["cum_xy"]) >= 2.4:
                return stop("continue_line")
            from_opening = abs(float((target_xy - s["tip"][:2]) @ direction))
            near_opening = from_opening < RIM_APPROACH_RADIUS_MM
            return self._slide_step(s, direction, remain, near_opening=near_opening)

        return self._stage("directed_slide", law, wall_guard=True, direction=direction, overshoot_mm=OVER_MM,
                           speed_mm_s=SLIDE_MM_S, near_opening_speed_mm_s=RIM_APPROACH_MM_S)

    def entry_check(self):
        """S4. Stop horizontal motion while the axial admittance verifies capture."""
        end = self.b.sim_time() + self.entry.verify_s

        def law(s):
            if self._track_entry(s):
                self.entry_dip_z = s["tip"][2] + self.tilt.apply(self.leading)[2]
                return stop("entry")
            if self.entry.loaded is None or self.b.sim_time() >= end - 2. * self.b.period_s:
                supported = s["f"][2] >= self.entry.threshold_n
                return stop("reacquire" if supported else "entry_rejected")
            return [0., 0., self._axial_step(s, gain_scale=4.)], ZERO, None

        rep = self._stage("entry_check", law, max_s=self.entry.verify_s,
                          drop_mm=self.entry.drop_required_mm, force_threshold_n=self.entry.threshold_n)
        rep.quantities["entry_drop"] = Quantity(self.entry.drop_mm, None, "mm", self.entry.window_s)
        return rep

    def local_contact_search(self, origin, waypoints):
        """S5. Follow a continuous long-axis sweep within R7's disk."""
        def law(s):
            if np.linalg.norm(s["tip"][:2] - origin) > LOCAL_RADIUS_MM + 1e-6:
                return stop("local_radius")
            self._track_entry(s)
            if self.entry.candidate:
                return stop("entry_candidate")
            while waypoints:
                delta = waypoints[0] - s["tip"][:2]
                distance = np.linalg.norm(delta)
                if distance > 1e-6:
                    if np.linalg.norm(s["cum_xy"]) >= 2.4:
                        return stop("continue_local")
                    return self._slide_step(s, delta / distance, distance)
                waypoints.pop(0)
            return stop("local_radius")

        return self._stage("local_contact_search", law, wall_guard=True, radius_mm=LOCAL_RADIUS_MM,
                           center_mm=origin)

    def wall_relief(self, origin=None, *, backoff_mm=BACKOFF_MM):
        """Unload the caught edge, then follow the measured wall reaction."""
        initial = self.b.tip_est_mm()
        correction = np.asarray(self.wall_direction, dtype=float)
        target = initial[:2] + STEP_MM * correction
        caught = False

        def law(s):
            nonlocal caught, target
            axial = min(s["f"][2], s["f_raw"][2])
            load = max(np.linalg.norm(s["f"]), np.linalg.norm(s["f_raw"]))
            if axial < -EXTRACTION_LIMIT_N and not caught:
                caught = True
                reverse = -self.search_direction if self.search_direction is not None else correction
                target = s["tip"][:2] + STEP_MM * reverse
            delta = target - s["tip"][:2]
            if origin is not None:
                radial = target - origin
                delta = origin + radial * min(1., LOCAL_RADIUS_MM / max(1e-9, np.linalg.norm(radial))) - s["tip"][:2]
            remaining = initial[2] + backoff_mm - s["tip"][2]
            if caught:
                if axial < -EXTRACTION_LIMIT_N:
                    # Retrace the last lift by easing down to remove tension.
                    # Wait for low total load before reversing the stroke.
                    backtrack = s["tip"][2] - initial[2]
                    if backtrack <= 1e-6:
                        return stop("edge_caught")
                    return [0., 0., -min(.01, backtrack)], ZERO, None
                low_load = load <= .7 and axial <= self.contact_force_n
            else:
                low_load = load <= .7 and remaining <= 1e-6
                if not low_load and load < 2.:
                    return [0., 0., min(.02, max(.005, remaining))], ZERO, None
            if not low_load:
                return ZERO, ZERO, None
            distance = np.linalg.norm(delta)
            if distance <= 1e-6:
                return stop("wall_relieved")
            return np.r_[delta * min(1., .2 * self.b.period_s / distance), 0.], ZERO, None

        return self._stage("wall_relief", law, max_s=2., backoff_mm=backoff_mm,
                           correction_mm=target - initial[:2])

    def pivot_insert(self):
        """S6. Unwind tilt under a bounded axial push and check for stall or seating."""
        best_z = float(self.b.tip_est_mm()[2])
        progressed_at = self.b.sim_time()
        dip_z = self.entry_dip_z
        if dip_z is None:
            dip_z = best_z + self.tilt.apply(self.leading)[2]

        def law(s):
            nonlocal best_z, progressed_at
            axial = s["f"][2]
            z = s["tip"][2]
            relief = np.asarray(s["f"][:2]) * (self.gains.k_f * self.b.period_s)
            relief *= min(1., SLIDE_MM_S * self.b.period_s / max(1e-9, np.linalg.norm(relief)))
            rotation = (self.tilt * self.yaw.inv()).as_rotvec(degrees=True)
            angle = np.linalg.norm(rotation)
            if angle > 1e-6:
                turn = -rotation * min(1., (.5 if axial < .3 else .15) / angle)
                edge = self.tilt.apply(self.leading)
                if z + edge[2] > dip_z + .08:
                    return stop("entry_lost")
                if min(axial, s["f_raw"][2]) < -EXTRACTION_LIMIT_N:
                    return stop("edge_caught")
                if axial > self.contact_force_n:
                    dz = np.clip(self._axial_step(s), 0., .02)
                    return [0., 0., dz], ZERO, None
                shift = edge - Rotation.from_rotvec(turn, degrees=True).apply(edge)
                shift[2] += self._axial_step(s, gain_scale=2.)
                return shift, turn, None

            self.seat_samples = self.seat_samples + 1 if z <= SEAT_HEIGHT_MM and axial >= .3 else 0
            if self.seat_samples >= 3:
                return stop("seat_evidence")
            if z <= best_z - .035:
                best_z, progressed_at = z, self.b.sim_time()
            if self.b.sim_time() - progressed_at > .65 and axial >= .8:
                return stop("yaw_needed")
            # Relieve lateral binding as the plug uprights. Limit each update by the
            # gel shear gain and the remaining positive wall force.
            dz = self._axial_step(s, 1.5, gain_scale=7. if axial < .3 else 3.)
            if z < -1. and axial < .15 and np.linalg.norm(s["f"][:2]) < .25:
                # Upright and freely descending inside the mouth. Ease into
                # seating so a single period cannot overrun the seat estimate.
                dz = min(dz, -min(2. * self.b.period_s, max(0., z - SEAT_HEIGHT_MM)))
            return np.r_[relief, dz], ZERO, None

        return self._stage("pivot_insert", law, rotating=True, wall_guard=True, force_cap_n=FORCE_CAP_N, seat_height_mm=SEAT_HEIGHT_MM)

    def yaw_search(self):
        """S6b. Take 0.5 degree steps toward lower wrench, within ±3 degrees."""
        origin_z = self.b.tip_est_mm()[2]
        best_score = math.inf
        offset = best_offset = 0.
        heading = .5
        mode = "probe"
        ticks = 0

        def law(s):
            nonlocal best_score, best_offset, offset, heading, mode, ticks
            if origin_z - s["tip"][2] >= .15 and s["f"][2] < .5:
                return stop("yaw_progress")
            dz = self._axial_step(s)
            ticks += 1
            if ticks % 5:
                return [0., 0., dz], ZERO, None

            score = np.linalg.norm(s["f"])
            if mode == "probe":
                if score < best_score - .06:
                    best_score, best_offset = score, offset
                elif offset == .5 and best_offset == 0.:
                    mode = "cross_center"
                    heading = -.5
                else:
                    mode = "restore"
                if abs(offset + heading) > 3.:
                    mode = "restore"
            elif mode == "cross_center":
                mode = "probe"

            if mode == "restore":
                if offset == best_offset:
                    return stop("yaw_exhausted")
                delta = float(np.clip(best_offset - offset, -.5, .5))
            else:
                delta = heading
            offset += delta
            return [0., 0., max(0., dz)], [0., 0., delta], None

        return self._stage("yaw_search", law, max_s=4., step_deg=.5, range_deg=3.)

    def retreat(self, reason):
        """L1. Unload and back away along the approach normal for a fresh S1."""
        def law(s):
            if s["tip"][2] >= s["start_tip"][2] + .8 - 1e-8:
                return stop("retreated")
            if s["f_raw"][2] < -EXTRACTION_LIMIT_N or np.linalg.norm(s["f_raw"][:2]) > 2.:
                return stop("retreat_blocked")
            return [0., 0., .02], ZERO, None

        return self._stage("retreat", law, max_s=2.3, recovery=True, cause=reason)

    def run(self, est_xy, est_yaw, *, start_tilt_xy=(0., 0.), start_yaw=0., approach_sign=None):
        """Execute S2–S7. The caller supplies the R2 camera-clear side as ±1."""
        residual = np.asarray(est_xy, dtype=float)
        if residual.shape != (2,) or not np.isfinite(residual).all() or not math.isfinite(est_yaw) or not math.isfinite(start_yaw):
            raise ValueError("invalid S1 vision residual or yaw")
        if np.linalg.norm(residual) > 1. + 1e-9 or abs(est_yaw) > 2.:
            raise ValueError("S1 vision residual exceeds the R1 gate")
        initial_tilt = np.asarray(start_tilt_xy, dtype=float)
        if initial_tilt.shape != (2,) or not np.isfinite(initial_tilt).all() or np.linalg.norm(initial_tilt) > 2.:
            raise ValueError("expected a nearly upright S1 tool attitude")
        short_axis = self.short_axis
        # The caller can select the camera-clear side. Without a camera
        # constraint (offline), use the closer precontact point.
        if approach_sign is None:
            approach_sign = 1 if residual @ short_axis < -1e-9 else -1
        if approach_sign not in (-1, 1):
            raise ValueError("approach_sign must be ±1 along the opening short axis")
        direction = -approach_sign * short_axis
        self.deadline = math.inf
        self.entry.reset()
        self.entry_dip_z = None
        self.seat_samples = 0
        self.search_direction = direction
        self.search_started_s = self.search_ended_s = None
        self.loaded_travel_mm = 0.
        first = len(self.calls)
        origin = self.b.tip_est_mm()[:2] + residual
        target = self.stroke_target(origin, short_axis)
        rep = self.tilt_touch(target, direction, self.half_width + STANDOFF_MM, est_yaw, initial_tilt, start_yaw)
        local = None
        if rep.termination == "contact":
            self.search_started_s = self.b.sim_time()
            while True:
                rep = (self.directed_slide(direction, target) if local is None
                       else self.local_contact_search(origin, local))
                if rep.termination in ("continue_line", "continue_local"):
                    continue
                if rep.termination == "overshoot":
                    long_axis = np.array([-direction[1], direction[0]])
                    if residual @ long_axis > 0:
                        long_axis = -long_axis
                    station = origin - LOCAL_STATION_MM * direction
                    half_chord = math.sqrt(LOCAL_RADIUS_MM**2 - LOCAL_STATION_MM**2)
                    offset = half_chord * long_axis
                    local = [origin + offset, station + offset, station - offset, origin - offset]
                    continue
                if rep.termination == "wall_block":
                    # A cross-track correction can move the tilted nose from
                    # the opening back onto the rim. Unload through the R6
                    # drop distance before shifting a caught rim end.
                    lateral = abs(self.wall_direction @ direction) < .5
                    rep = self.wall_relief(None if local is None else origin,
                                           backoff_mm=.2 if lateral else BACKOFF_MM)
                    if rep.termination == "wall_relieved":
                        self.entry.reset()
                        continue
                if rep.termination != "entry_candidate":
                    break
                rep = self.entry_check()
                if rep.termination == "reacquire":
                    self.entry.reset()
                    continue
                break
            self.search_ended_s = self.b.sim_time()

        if rep.termination == "entry":
            end_corrections = 0
            while True:
                rep = self.pivot_insert()
                if rep.termination in ("wall_block", "edge_caught"):
                    if rep.termination == "edge_caught":
                        self.wall_direction = -direction
                    rep = self.wall_relief()
                    if rep.termination == "wall_relieved":
                        continue
                if rep.termination == "yaw_needed":
                    rep = self.yaw_search()
                    if rep.termination == "yaw_progress":
                        continue
                    if rep.termination == "yaw_exhausted" and end_corrections < 3:
                        # A loaded rim end gives a signed contact lever even
                        # when yaw changes do not improve the opening fit.
                        bend = np.asarray(rep.q("tip_moment"))
                        long_axis = np.array([-direction[1], direction[0]])
                        contact = np.array([-bend[1], bend[0]])
                        end_load = contact @ long_axis
                        if abs(end_load) >= 3. * max(.3, rep.q("F_axial")):
                            self.wall_direction = -contact / np.linalg.norm(contact)
                            rep = self.wall_relief()
                            end_corrections += 1
                            if rep.termination == "wall_relieved":
                                continue
                break
        if rep.termination == "seat_evidence":
            def seat_check(s):
                if s["tip"][2] <= SEAT_HEIGHT_MM and s["f"][2] >= .3:
                    return stop("seated")
                return stop("seat_unconfirmed")

            rep = self._stage("seat_check", seat_check, height_mm=SEAT_HEIGHT_MM)
        if rep.termination != "seated":
            self.retreat(rep.termination)
        return self.calls[first:]
