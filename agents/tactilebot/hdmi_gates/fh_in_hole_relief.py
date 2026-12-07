"""Single-tick wrench guards for exploration and extraction in the opening frame."""

import math

import numpy as np

from . import vision_entry_skill as ve

HARD_STOP_N = 3.
FEED_ENVELOPE_N = 2.55
FEED_TIME_S = 35.
PULL_PAUSE_N = 2.2
PULL_RELIEF_N = 1.
PULL_RESUME_N = .85
PULL_TILT_MOMENT_NMM = 3.
PULL_TRIGGER_MOMENT_NMM = 6.
PULL_STIFFNESS_N_PER_MM = 196.
PULL_SPEED_MM_S = .2
PULL_ENTRY_RELIEF_S = 4.
PULL_PAUSE_RELIEF_S = 2.
PULL_UNLOAD_MM = .10
PULL_CLEARANCE_MM = 2.2
PULL_CLEAR_HOLD_S = .5
PULL_CLEAR_LOAD_N = .35
PULL_CLEAR_RANGE_N = .06
MIN_SEAT_DEPTH_MM = 9.09
EXTRACT_CLEARANCE_MM = 1.
POST_EXTRACT_LIFT_MM = 2.
COMPLY_CALL_DEG = 2.
COMPLY_INSERT_DEG = 3.
RISE_TICKS = 3
PROBE_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _bounded_pull_lift(load, lift):
    # Under the stiffness bound, use at most a quarter of the sampled
    # headroom per tick. Even if that sample is one tick old, the true
    # headroom stays at least half the previous tick's headroom.
    return min(lift, max(0., PULL_PAUSE_N - load) / (4. * PULL_STIFFNESS_N_PER_MM))


class LoadRise:
    """Detect a sustained filtered rise from the lowest load before the excursion."""

    def __init__(self, force, recent):
        # Adjacent raw differences estimate tick jitter without counting a slow
        # load drift as noise. Freeze the margin before commanding the stroke.
        rows = np.asarray(recent)
        if len(rows) >= 3:
            loads = np.column_stack((np.linalg.norm(rows, axis=1), np.linalg.norm(rows[:, :2], axis=1)))
            sigma = np.std(np.diff(loads, axis=0), axis=0, ddof=1) / math.sqrt(2.)
        else:
            sigma = 0.
        self.margin = np.maximum(.15, 3. * sigma)
        self.minimum = self.magnitudes(force)
        self.ticks = 0

    @staticmethod
    def magnitudes(force):
        return np.array([np.linalg.norm(force), np.linalg.norm(force[:2])])

    def update(self, force, lateral=False):
        loads = self.magnitudes(force)
        raised = loads - self.minimum >= self.margin
        self.ticks = self.ticks + 1 if raised[0] or (lateral and raised[1]) else 0
        self.minimum = np.minimum(self.minimum, loads)
        return self.ticks >= RISE_TICKS


class InHoleRelief:
    def __init__(self, controller, report, time_s, *, limit=HARD_STOP_N):
        self.c = controller
        self.b = controller.b
        self.report = report
        self.start = self.b.sim_time()
        self.origin = self.b.tip_est_mm().copy()
        self.end = self.start + time_s
        self.limit = limit
        self.peak = self.load
        self.axial_travel = 0.
        self.phase = "insert"

    @property
    def load(self):
        return float(np.linalg.norm(self.c.raw_force))

    @property
    def hard_stop(self):
        return not np.isfinite(self.load) or self.load >= self.limit

    @property
    def time_left(self):
        return self.b.sim_time() + self.b.dt <= self.end + 1e-10

    def step(self, delta=ve.ZERO, turn=ve.ZERO):
        if self.hard_stop:
            return "cap"
        if not self.time_left:
            return "time_limit"
        if self.c.step(self.phase, delta, turn) or self.hard_stop:
            self.peak = max(self.peak, self.load)
            return "cap"
        self.peak = max(self.peak, self.load)
        return None

    def axial_delta(self, target, speed=.2, budget=.10):
        c = self.c
        lateral = max(np.linalg.norm(c.raw_force[:2]), np.linalg.norm(c.force[:2]))
        target = min(target, math.sqrt(max(0., FEED_ENVELOPE_N**2 - lateral**2)))
        # A raw overshoot can occur between samples. Inhibit new feed until both
        # the axial reading and resultant return within their command limits.
        velocity = np.clip(4. * c.gains.kp_f * (c.force[2] - target), -speed, .2)
        if c.raw_force[2] >= target or self.load >= FEED_ENVELOPE_N:
            velocity = max(0., velocity)
        remaining = max(0., budget - self.axial_travel)
        dz = float(np.clip(velocity * self.b.dt, -remaining, remaining))
        self.axial_travel += abs(dz)
        return dz

    def signals(self):
        self.report("raw_axial", float(self.c.raw_force[2]), "N")
        self.report("filtered_axial", float(self.c.force[2]), "N")
        self.report("lateral_vector", self.c.raw_force[:2], "N")
        self.report("tip_moment_vector", self.c.moment, "N mm")

    def probe(self, target, distance, *, pause_n=FEED_ENVELOPE_N, hold_z=False):
        """Four radial out-and-back strokes at 0.1 mm/s, around one XY origin."""
        changes = []
        for index, direction in enumerate(PROBE_DIRECTIONS, 1):
            direction = np.asarray(direction)
            lateral = self.c.raw_force[:2].copy()
            moment = self.c.moment.copy()
            prior = np.linalg.norm(lateral)
            for sign in (1., -1.):
                remaining = distance
                while remaining > 1e-10:
                    if self.hard_stop:
                        return "cap"
                    if self.load >= pause_n:
                        return "load_blocked"
                    step = min(remaining, .1 * self.b.dt)
                    dz = 0. if hold_z else self.axial_delta(target)
                    result = self.step(np.r_[sign * step * direction, dz])
                    if result:
                        return result
                    remaining -= step
                if sign > 0:
                    after = self.c.raw_force[:2]
                    changes.append(float(prior - np.linalg.norm(after)))
                    self.report(f"probe_lateral_{index}", after - lateral, "N")
                    self.report(f"probe_moment_{index}", self.c.moment - moment, "N mm")
            self.report("best_direction", PROBE_DIRECTIONS[int(np.argmax(changes))], "")
        return "probed"

    def load_rise(self):
        return LoadRise(self.c.force, tuple(self.b.relief_force_history))

    def shift(self, target, xy, budget):
        requested = float(np.linalg.norm(xy))
        limit = min(requested, budget)
        if limit <= 1e-10:
            return "travel_limit", 0.
        direction = xy / requested
        traveled = 0.
        rise = self.load_rise()
        while traveled < limit - 1e-10:
            prior = self.load
            if self.hard_stop:
                return "cap", traveled
            if prior >= FEED_ENVELOPE_N:
                return "load_blocked", traveled
            step = min(limit - traveled, .1 * self.b.dt)
            if not self.time_left:
                return "time_limit", traveled
            result = self.step(np.r_[direction * step, self.axial_delta(target)])
            traveled += step
            if result:
                return result, traveled
            if rise.update(self.c.force):
                return "rising_load", traveled
        return ("shifted" if limit >= requested - 1e-10 else "travel_limit"), traveled

    def turn(self, target, axis, angle, accept_if_falling):
        achieved = 0.
        direction = np.array([axis == "roll", axis == "pitch", 0.])
        step_limit = min(.05, .3 * self.b.dt)
        # Wait for the axial admittance to reach the requested low-load band.
        while self.time_left:
            if self.hard_stop:
                return "cap", achieved
            if max(abs(self.c.raw_force[2] - target), abs(self.c.force[2] - target)) <= .15:
                break
            if self.axial_travel >= .10 - 1e-10:
                return "load_blocked", achieved
            result = self.step(np.r_[0., 0., self.axial_delta(target)])
            if result:
                return result, achieved
        rise = self.load_rise() if accept_if_falling else None
        recent_turns = []
        while abs(angle - achieved) > 1e-10 or (rise is not None and rise.ticks):
            if self.hard_stop:
                return "cap", achieved
            if self.load >= FEED_ENVELOPE_N:
                return "load_blocked", achieved
            # Reserve enough time to retrace the three suspect ticks.
            reserve = RISE_TICKS if rise is not None else 0
            if self.b.sim_time() + (1 + reserve) * self.b.dt > self.end + 1e-10:
                return "time_limit", achieved
            step = math.copysign(min(abs(angle - achieved), step_limit), angle)
            turn = direction * step
            dz = self.axial_delta(target) if step else 0.
            result = self.step(np.r_[0., 0., dz], turn)
            achieved += step
            if result:
                return result, achieved
            if rise is None:
                continue
            recent_turns.append(step)
            recent_turns = recent_turns[-RISE_TICKS:]
            if rise.update(self.c.force, lateral=True):
                for previous in reversed(recent_turns):
                    if not previous:
                        continue
                    if self.load >= FEED_ENVELOPE_N:
                        return "load_blocked", achieved
                    result = self.step(turn=-direction * previous)
                    achieved -= previous
                    if result:
                        return result, achieved
                return "turn_undone", achieved
        return "turned", achieved

    def _recovery_moment(self):
        # At deep entry, lateral Fy acting near the rim accounts for a bounded
        # part of the tip-referenced roll moment. Follow any unexplained roll.
        moment = self.c.moment[:2].copy()
        depth = -self.b.tip_est_mm()[2]
        if depth >= ve.DEEP_INSERT_DEPTH_MM:
            wall_roll = -depth * self.c.force[1]
            if wall_roll * moment[0] > 0.:
                moment[0] -= math.copysign(min(abs(wall_roll), abs(moment[0]), 6.), moment[0])
        return moment

    def comply(self, target, budget, *, then_feed=False, travel=0., ticks=1, stroke=None,
               recovery=False, pull=False, pull_rise=False, release_tension=False):
        c = self.c
        self.achieved_turn = np.zeros(3)
        self.turn_travel = 0.
        relax_start = None
        window_start = None
        window_moment = 0.
        tension_start = None
        self.report("moment_start", c.moment[:2].copy(), "N mm")
        self.report("lateral_start", c.raw_force[:2].copy(), "N")
        try:
            while self.time_left:
                if self.hard_stop:
                    return "cap"
                now = self.b.sim_time()
                moment = self._recovery_moment() if recovery or pull_rise else c.moment[:2]
                if (recovery or pull) and not np.isfinite(moment).all():
                    return "cap"
                magnitude = np.linalg.norm(moment)
                if pull_rise and magnitude < PULL_TILT_MOMENT_NMM:
                    return "relaxed"
                raw_axial, filtered_axial = c.raw_force[2], c.force[2]
                paused = self.load >= PULL_PAUSE_N
                # Pause on any tensile sample. An isolated raw excursion is
                # common during a low-load turn and does not end relief.
                tension = raw_axial < -.15 or filtered_axial < -.15
                if tension and tension_start is None:
                    tension_start = now
                elif not tension:
                    tension_start = None
                if not pull and tension_start is not None and now - tension_start >= .10 - 1e-10:
                    return "sustained_tension" if recovery else "load_blocked"
                paused |= tension
                # Use the filtered signal for the target band and keep an
                # independent instantaneous ceiling for turns.
                unloaded = (filtered_axial <= min(.25, target + .10)
                            and raw_axial <= .30 and not paused)
                if unloaded and magnitude < 3. and (not pull or self.load < PULL_RESUME_N):
                    if relax_start is None:
                        relax_start = now
                else:
                    relax_start = None
                if relax_start is not None and now - relax_start >= .25 - 1e-10:
                    break
                dz = 0.
                turn = ve.ZERO
                if not unloaded:
                    if tension and (pull or (release_tension and self.load < PULL_PAUSE_N)):
                        # Reverse the tensile displacement before attempting another turn.
                        remaining = PULL_UNLOAD_MM - self.axial_travel
                        speed = PULL_SPEED_MM_S if pull else .10
                        dz = -max(0., min(remaining, speed * self.b.dt))
                        self.axial_travel -= dz
                        if pull and dz == 0.:
                            return "load_blocked"
                    elif not paused:
                        dz = max(0., self.axial_delta(target, speed=0., budget=.10))
                        if dz == 0. and self.axial_travel >= .10 - 1e-10:
                            return "unload_budget" if recovery else "load_blocked"
                    window_start = None
                elif magnitude >= 3.:
                    remaining = budget - self.turn_travel
                    if remaining <= 1e-10:
                        return "turn_limit"
                    if window_start is None or now - window_start >= 1. - 1e-10:
                        if window_start is not None and magnitude > .90 * window_moment:
                            return "no_relief"
                        window_start, window_moment = now, magnitude
                    step = min(remaining, .3 * self.b.dt, ve.PIVOT_GAIN_DEG_S_NMM * magnitude * self.b.dt)
                    turn = np.r_[moment * (step / magnitude), 0.]
                    self.turn_travel += step
                    self.achieved_turn += turn
                if pull and dz > 0.:
                    bounded = _bounded_pull_lift(self.load, dz)
                    self.axial_travel -= dz - bounded
                    dz = bounded
                result = self.step(np.r_[0., 0., dz], turn)
                if result:
                    return result
            else:
                return "time_limit"
        finally:
            self.report("achieved_turn_vector", self.achieved_turn, "deg")
            self.report("moment_end", c.moment[:2].copy(), "N mm")
            self.report("lateral_end", c.raw_force[:2].copy(), "N")
        if not then_feed:
            return "relaxed"
        self.report("comply_relaxed", True)
        self.axial_travel = 0.
        self.end = self.b.sim_time() + FEED_TIME_S
        return self.feed(1.5, .1, "off", 3., travel, ticks, stroke)

    def _pause_pull(self, reason, seconds, turn_budget):
        start = self.b.sim_time()
        z = self.b.tip_est_mm()[2]
        moment = self.c.moment[:2].copy()
        load = self.load
        end = self.end
        self.end = min(end, start + seconds)
        self.axial_travel = 0.
        result = "interrupted"
        try:
            result = self.comply(.15, turn_budget, pull=True, pull_rise=reason == "load_rise")
            return result
        finally:
            self.end = end
            self.c.report("pull_pause", result, start, reason=reason, load_start_n=load,
                          load_end_n=self.load, moment_start=moment, moment_end=self.c.moment[:2].copy(),
                          achieved_turn_vector=self.achieved_turn, lift_mm=self.b.tip_est_mm()[2] - z)

    def _pull_pause_stop(self, result):
        if result in ("cap", "grasp_guard", "sim_time_limit", "missing_pose"):
            return result
        if not self.time_left:
            return "time_limit"
        return None

    def compliant_extract(self):
        """Relax before lifting, then pause for tilt while limiting raw pull load."""
        self.phase = "withdraw"
        realized_tip = getattr(self.b, "realized_tip_est_mm", None)
        if realized_tip is None:
            return "missing_pose"
        initial = float(realized_tip()[2])
        if not np.isfinite(initial):
            return "missing_pose"
        budget = COMPLY_CALL_DEG
        result = self._pause_pull("before_pull", PULL_ENTRY_RELIEF_S, budget)
        if stop := self._pull_pause_stop(result):
            return stop
        budget -= self.turn_travel
        if result in ("no_relief", "turn_limit"):
            budget = 0.
        best = min(self.b.tip_est_mm()[2], float(realized_tip()[2]))
        progressed = self.b.sim_time()
        clear_since = None
        pause_armed = True
        while self.time_left:
            if self.hard_stop:
                return "cap"
            command, realized = float(self.b.tip_est_mm()[2]), float(realized_tip()[2])
            if not np.isfinite([command, realized]).all():
                return "missing_pose"
            height = min(command, realized)
            now = self.b.sim_time()
            self.report("commanded_lift", command - self.origin[2], "mm")
            self.report("realized_lift", realized - initial, "mm")
            if height >= best + .025:
                best, progressed = height, now
            load = self.load
            moment = self._recovery_moment()
            if not np.isfinite(moment).all():
                return "cap"
            magnitude = np.linalg.norm(moment)
            needs_relief = load >= PULL_RELIEF_N and magnitude >= PULL_TRIGGER_MOMENT_NMM
            if load < PULL_RELIEF_N or magnitude < PULL_TILT_MOMENT_NMM:
                pause_armed = True
            if needs_relief and pause_armed and budget > 1e-10:
                result = self._pause_pull("load_rise", PULL_PAUSE_RELIEF_S, budget)
                if stop := self._pull_pause_stop(result):
                    return stop
                pause_armed = False
                budget -= self.turn_travel
                if result in ("no_relief", "turn_limit"):
                    budget = 0.
                clear_since = None
            elif height >= PULL_CLEARANCE_MM:
                filtered_load = np.linalg.norm(self.c.force)
                clear_load = max(load, filtered_load)
                if not np.isfinite(filtered_load) or clear_load > PULL_CLEAR_LOAD_N:
                    clear_since = None
                else:
                    # A settled residual can persist after a long contact.
                    if clear_since is None:
                        clear_since, clear_low, clear_high = now, clear_load, clear_load
                    else:
                        clear_low = min(clear_low, clear_load)
                        clear_high = max(clear_high, clear_load)
                        if clear_high - clear_low > PULL_CLEAR_RANGE_N:
                            clear_since, clear_low, clear_high = now, clear_load, clear_load
                if clear_since is not None and now - clear_since >= PULL_CLEAR_HOLD_S - 1e-10:
                    self.report("rim_clearance", height, "mm")
                    return "extracted"
                result = self.step()
                if result:
                    return result
            else:
                clear_since = None
                remaining = PULL_CLEARANCE_MM + .25 - command
                lift = _bounded_pull_lift(load, max(0., min(remaining, PULL_SPEED_MM_S * self.b.dt)))
                result = self.step(np.array([0., 0., lift]))
                if result:
                    return result
            if self.b.sim_time() - progressed >= PULL_ENTRY_RELIEF_S:
                return "lift_absorbed" if height < PULL_CLEARANCE_MM else "loaded_at_clearance"
        return "time_limit"

    def feed(self, target, speed, pivot, stall_s, travel, ticks, stroke, *, floor_target=None):
        best = self.b.tip_est_mm()[2]
        progressed = self.b.sim_time()
        stroke.floor_stall = False
        stroke.seat_ticks = 0
        pivot_travel = 0.
        fed = 0.
        while self.time_left:
            z = self.b.tip_est_mm()[2]
            now = self.b.sim_time()
            if self.hard_stop:
                return "cap"
            if z <= best - .025:
                best, progressed = z, now
            supported = min(self.c.raw_force[2], self.c.force[2]) > ve.SEAT_FORCE_N
            stroke.seat_ticks = stroke.seat_ticks + 1 if supported and -z >= ve.SEAT_DEPTH_MM else 0
            stalled = now - progressed >= stall_s - 1e-10
            stroke.best, stroke.progressed = best, progressed
            if stroke.seat_ticks >= 3 * ticks:
                return "floor_evidence"
            if stalled:
                if supported and -z >= ve.SEAT_DEPTH_MM - ve.SEAT_STALL_BAND_MM:
                    stroke.floor_stall = True
                    return "floor_evidence" if -z >= MIN_SEAT_DEPTH_MM else "shallow_floor"
                return "stalled"
            if fed >= travel - 1e-10 and not stroke.seat_ticks:
                return "travel_limit"
            dz = 0.
            turn = ve.ZERO
            if not stroke.seat_ticks and self.load < FEED_ENVELOPE_N:
                near_floor = -z >= ve.SEAT_DEPTH_MM - ve.SEAT_STALL_BAND_MM
                effort = floor_target if floor_target is not None and near_floor else target
                dz = self.axial_delta(effort, speed, budget=travel)
                if (pivot == "on" and -z >= ve.DEEP_INSERT_DEPTH_MM
                        and .30 <= self.c.force[2] <= .5 and abs(self.c.raw_force[2]) <= .5):
                    _, turn = self.c.in_hole_command(.5, np.zeros(2), pivot_travel, deep=True)
                    turn *= min(1., max(0., .8 - pivot_travel) / max(1e-9, np.linalg.norm(turn)))
                    pivot_travel += np.linalg.norm(turn)
                    if np.any(turn):
                        dz = 0.
                fed += max(0., -dz)
            result = self.step(np.r_[0., 0., dz], turn)
            if result:
                return result
        return "time_limit"

    def extract(self, speed, *, legacy=False):
        self.phase = "withdraw"
        axis_read = getattr(self.b, "plug_axis_estimate", None)
        realized_read = getattr(self.b, "realized_tip_est_mm", None)
        if axis_read is None or realized_read is None:
            return "missing_pose"
        axis = axis_read()
        if axis is None or not np.isfinite(axis).all() or axis[2] < .9:
            return "missing_pose"
        realized = realized_read()
        if not np.isfinite(realized).all():
            return "missing_pose"
        start_realized = realized.copy()
        window = math.ceil(.5 / self.b.dt)
        clear_window = window if legacy else window + 1
        clearance = .25 if legacy else EXTRACT_CLEARANCE_MM
        lift_target = None
        commanded = 0.
        last_relief = self.origin.copy()
        anchor = realized.copy()
        window_lift = 0.
        clear_ticks = pull_ticks = reliefs = 0
        while self.time_left:
            if self.hard_stop:
                return "cap"
            pose = self.b.tip_est_mm()
            realized = realized_read()
            if not np.isfinite(realized).all():
                return "missing_pose"
            self.report("commanded_lift", commanded, "mm")
            self.report("realized_lift", float((realized - start_realized) @ axis), "mm")
            height = min(pose[2], realized[2])
            rate = speed if legacy else float(np.interp(self.load, [1., 1.5], [.2, .05]))
            increment = min(.002, rate * self.b.dt)
            if lift_target is not None:
                lifted = min(pose[2] - lift_target[0], realized[2] - lift_target[1])
                self.report("post_extract_lift", lifted, "mm")
                if lifted >= POST_EXTRACT_LIFT_MM - 1e-10 and self.load <= .15 and np.linalg.norm(self.c.force) <= .15:
                    return "extracted"
                dz = min(max(0., POST_EXTRACT_LIFT_MM + .25 - (pose[2] - lift_target[0])),
                         increment) if self.load < PULL_PAUSE_N else 0.
                # Do not advance the command more than 0.25 mm beyond the target
                # while waiting for the realized pose to catch up.
                if lifted >= POST_EXTRACT_LIFT_MM - 1e-10:
                    dz = 0.
                result = self.step(np.array([0., 0., dz]))
                if result:
                    return result
                continue
            if height >= clearance and self.load < PULL_PAUSE_N:
                low = self.load <= .15 and np.linalg.norm(self.c.force) <= .15
                clear_ticks = clear_ticks + 1 if low else 0
                if clear_ticks >= clear_window:
                    if legacy:
                        return "extracted"
                    lift_target = (pose[2], realized[2])
                    self.report("rim_clearance", height, "mm")
                    continue
                result = self.step()
                if result:
                    return result
                continue
            clear_ticks = 0
            absorbed = pull_ticks >= window and (realized - anchor) @ axis < .25 * window_lift
            if self.load >= PULL_PAUSE_N or absorbed:
                if reliefs >= 3:
                    return "lift_absorbed" if absorbed else "load_blocked"
                result = self.step()  # Pause before adding any motion.
                if result:
                    return result
                result = self._relieve_pull(last_relief, axis, increment, legacy=legacy)
                if result:
                    return result
                reliefs += 1
                last_relief = self.b.tip_est_mm().copy()
                anchor, pull_ticks, window_lift = realized_read(), 0, 0.
                continue
            if self.load <= 1.8:
                last_relief = pose.copy()
            if pull_ticks >= window:
                anchor, pull_ticks, window_lift = realized.copy(), 0, 0.
            if commanded + increment > 11. or height > (.75 if legacy else clearance + .5):
                return "travel_limit"
            result = self.step(axis * increment)
            commanded += increment
            window_lift += increment
            pull_ticks += 1
            if result:
                return result
        return "time_limit"

    def _relieve_pull(self, last_relief, axis, increment, *, legacy):
        # Retrace only the recent pull, at most 0.05 mm. Abort a rollback that
        # increases load. The lateral probe starts only after the raw load falls.
        remaining = float((self.b.tip_est_mm() - last_relief) @ axis)
        if remaining > .05 + 1e-9:
            return "no_relief_pose"
        rise = None if legacy else self.load_rise()
        while remaining > 1e-9:
            prior = self.load
            step = min(remaining, increment)
            result = self.step(-step * axis)
            if result:
                return result
            if (self.load > prior + 1e-9 if legacy else rise.update(self.c.force)):
                return "rising_load"
            remaining -= step
        self.axial_travel = 0.
        # Use a single lateral tick in each direction at the probe speed.
        # A paused pull has less margin for side loading than a standalone probe.
        result = self.probe(0., .1 * self.b.dt, pause_n=PULL_PAUSE_N, hold_z=True)
        return None if result == "probed" else result


RESEAT_AXIAL_LIMIT_N = 2.
RESEAT_SPRING_N_MM = 5.
RESEAT_RADIUS_MM = 8.  # Round up the maximum CAD corner distance from the tip pivot.
RESEAT_RATIO_MM = 6.5
RESEAT_DWELL_S = .25
RESEAT_RAMP_N_S = .6
RESEAT_TARGET_N = 1.8
RESEAT_RELAX_N = .15
RESEAT_TURN_SPEED_DEG_S = .30
RESEAT_TURN_BUDGET_DEG = 1.5
RESEAT_FOLLOW_ABS_TURN_BUDGET_DEG = 2.5
RESEAT_ATTEMPT_S = 10.
RESEAT_AXIAL_TRAVEL_MM = .85
RESEAT_FOLLOW_RETREAT_MM = .40
RESEAT_FOLLOW_TIME_S = 8.
RESEAT_FOLLOW_GAIN_DEG_S_MM = .20
RESEAT_MOMENT_NOISE_NMM = .278  # Flat low-axial raw-minus-EMA transverse residual p95.
RESEAT_FLIP_DWELL_S = .10
# The model cutoff (4.924 mm) overlaps flat data (p75 5.195 mm). Use the flip stop.
RESEAT_LEVER_OFF_MM = None


def seat_moment_ratios(rows, now, dt):
    """Read exactly the six completed physics samples ending at the decision."""
    if len(rows) != 6:
        return None
    ratios = []
    for index, (stamp, force, moment) in enumerate(rows):
        expected = now - (5 - index) * dt
        if not math.isfinite(stamp) or abs(stamp - expected) > 1e-7:
            return None
        if not (np.isfinite(force).all() and np.isfinite(moment).all()):
            return None
        axial = force[2]
        ratios.append(float(np.linalg.norm(moment[:2]) / axial) if axial > 1. else None)
    return ratios


def cocked_seat(ratios):
    return ratios is not None and all(r is not None and r >= RESEAT_RATIO_MM for r in ratios)


def reseat_motion_scale(force, dz, angle_deg):
    # Under the spring bound, the norm of the wrench-force change cannot
    # exceed stiffness times tip displacement plus the corner's arc length.
    # Use a quarter of the remaining headroom, including on unload and turns.
    displacement = abs(dz) + RESEAT_RADIUS_MM * np.deg2rad(abs(angle_deg))
    if displacement == 0.:
        return 1.
    headroom = min(RESEAT_AXIAL_LIMIT_N - abs(force[2]), FEED_ENVELOPE_N - np.linalg.norm(force))
    return float(np.clip(headroom / (4. * RESEAT_SPRING_N_MM * displacement), 0., 1.))


class CockedSeatRelief(InHoleRelief):
    def __init__(self, controller, time_s, turn_budget, *, follow=False, d0=None, turn_origin=None):
        super().__init__(controller, None, time_s)
        self.phase = "reseat"
        self.turn_budget = turn_budget
        self.turn_travel = 0.
        self.peak_axial = abs(float(controller.raw_force[2]))
        self.follow = follow
        if follow:
            self.d0 = np.asarray(d0, dtype=float)
            self.lever_start = None
            self.follow_stop_reason = None
            self.lever_at_stop = None
            self.turn_vector = np.zeros(3)
            self.turn_origin = turn_origin
            self.retreat = self.repush = 0.

    def read(self):
        history = self.b.seat_wrench_history
        if not history:
            return None
        stamp, force, moment = history[-1]
        if (not math.isfinite(stamp) or abs(stamp - self.b.sim_time()) > 1e-7
                or not np.isfinite(force).all() or not np.isfinite(moment).all()):
            return None
        return force, moment

    def guarded_step(self, force, dz, turn=ve.ZERO, *, ramp=False):
        scale = reseat_motion_scale(force, dz, np.linalg.norm(turn))
        dz, turn = dz * scale, turn * scale
        if self.follow:
            if ramp and self.repush + abs(dz) > RESEAT_AXIAL_TRAVEL_MM:
                return "travel_limit"
            if not ramp:
                dz = min(dz, max(0., RESEAT_FOLLOW_RETREAT_MM - self.retreat))
        elif self.axial_travel + abs(dz) > RESEAT_AXIAL_TRAVEL_MM:
            return "travel_limit"
        if scale == 0.:
            return "load_blocked"
        previous = self.b.sim_time()
        result = self.step(np.array([0., 0., dz]), turn)
        if self.b.sim_time() == previous:
            return result or "stale_wrench"
        self.axial_travel += abs(dz)
        self.turn_travel += float(np.linalg.norm(turn))
        if self.follow:
            self.turn_vector += turn
            if ramp:
                self.repush += abs(dz)
            else:
                self.retreat += max(0., dz)
        row = self.read()
        if row is None:
            return result or "stale_wrench"
        self.peak_axial = max(self.peak_axial, abs(float(row[0][2])))
        return "cap" if self.peak_axial >= RESEAT_AXIAL_LIMIT_N else result

    def ema_lever(self):
        moment = self.c.moment[:2]
        magnitude = float(np.linalg.norm(moment))
        return moment, magnitude, magnitude / max(float(self.c.force[2]), .10)

    def follow_turn_remaining(self, direction):
        remaining = self.turn_budget - self.turn_travel
        if self.turn_origin is None:
            return remaining
        # Solve |net + direction * angle| <= limit for the forward step.
        # A reversed direction can spend travel while reducing the net turn.
        net = self.turn_origin + self.turn_vector
        along = float(net[:2] @ direction)
        across = net[:2] - along * direction
        discriminant = RESEAT_TURN_BUDGET_DEG ** 2 - float(across @ across)
        return min(remaining, max(0., math.sqrt(max(0., discriminant)) - along))

    def run(self):
        result = self._run()
        if self.follow and self.follow_stop_reason is None:
            self.follow_stop_reason = result
            lever = self.ema_lever()[2]
            self.lever_at_stop = lever if math.isfinite(lever) else None
        return result

    def _run(self):
        dt = self.b.dt
        fade = flipped = supported = relieved = 0.
        follow_start = None
        target = None
        while self.time_left:
            row = self.read()
            if row is None:
                return "stale_wrench"
            force, moment = row
            axial = float(force[2])
            if abs(axial) >= RESEAT_AXIAL_LIMIT_N or self.hard_stop:
                return "cap"
            if axial < -.15 or self.c.force[2] < -.15:
                return "tension"
            if self.load >= FEED_ENVELOPE_N:
                return "load_blocked"
            turn = ve.ZERO
            if target is None:
                magnitude = float(np.linalg.norm(moment[:2]))
                dz = min(.4 * dt, max(0., axial - RESEAT_RELAX_N) / RESEAT_SPRING_N_MM)
                unloaded = axial <= .25 and self.c.force[2] <= .25
                if self.follow:
                    now = self.b.sim_time()
                    if follow_start is None and unloaded:
                        follow_start = now
                    if follow_start is not None:
                        dz = float(np.clip((axial - RESEAT_RELAX_N) / RESEAT_SPRING_N_MM,
                                           -.4 * dt, .4 * dt))
                        ema_moment, ema_magnitude, lever = self.ema_lever()
                        projection = float(ema_moment @ self.d0)
                        flipped = flipped + dt if projection < 0. else 0.
                        below_off = RESEAT_LEVER_OFF_MM is not None and lever < RESEAT_LEVER_OFF_MM
                        fade = fade + dt if below_off else 0.
                        if self.lever_start is None:
                            self.lever_start = lever
                        direction = self.d0
                        if ema_magnitude > RESEAT_MOMENT_NOISE_NMM and projection >= .5 * ema_magnitude:
                            direction = ema_moment / ema_magnitude
                        remaining = self.follow_turn_remaining(direction)
                        if flipped >= RESEAT_FLIP_DWELL_S - 1e-10:
                            self.follow_stop_reason = "moment_flip"
                        elif fade >= RESEAT_DWELL_S - 1e-10:
                            self.follow_stop_reason = "lever_fade"
                        elif remaining <= 1e-10:
                            self.follow_stop_reason = "turn_limit"
                        elif now - follow_start >= RESEAT_FOLLOW_TIME_S - 1e-10:
                            self.follow_stop_reason = "follow_time_limit"
                        if self.follow_stop_reason is not None:
                            self.lever_at_stop = lever
                            target = RESEAT_RELAX_N
                            continue
                        if unloaded:
                            angle = min(remaining, RESEAT_TURN_SPEED_DEG_S * dt,
                                        RESEAT_FOLLOW_GAIN_DEG_S_MM * lever * dt)
                            turn = np.r_[direction * angle, 0.]
                    result = self.guarded_step(force, dz, turn)
                    if result:
                        return result
                    continue
                fade = fade + dt if unloaded and magnitude < ve.PIVOT_DEADBAND_NMM else 0.
                if unloaded and magnitude >= ve.PIVOT_DEADBAND_NMM:
                    remaining = self.turn_budget - self.turn_travel
                    if remaining <= 1e-10:
                        return "turn_limit"
                    angle = min(remaining, RESEAT_TURN_SPEED_DEG_S * dt,
                                ve.PIVOT_GAIN_DEG_S_NMM * magnitude * dt)
                    turn = np.r_[moment[:2] * (angle / magnitude), 0.]
                if fade >= RESEAT_DWELL_S - 1e-10:
                    target = RESEAT_RELAX_N
            else:
                target = min(RESEAT_TARGET_N, target + RESEAT_RAMP_N_S * dt)
                dz = -min(RESEAT_RAMP_N_S * dt, max(0., target - axial)) / RESEAT_SPRING_N_MM
                if axial > target:
                    dz = min(RESEAT_RAMP_N_S * dt, axial - target) / RESEAT_SPRING_N_MM
                loaded = (target == RESEAT_TARGET_N and axial >= RESEAT_TARGET_N - .05
                          and self.c.force[2] >= RESEAT_TARGET_N - .10)
                supported = supported + dt if loaded else 0.
                relieved = (relieved + dt if loaded and np.linalg.norm(moment[:2]) < RESEAT_RATIO_MM * axial
                            else 0.)
                if supported >= RESEAT_DWELL_S - 1e-10:
                    return "recheck" if relieved >= RESEAT_DWELL_S - 1e-10 else "persistent_moment"
            result = (self.guarded_step(force, dz, turn, ramp=True) if self.follow
                      else self.guarded_step(force, dz, turn))
            if result:
                return result
        return "time_limit"
