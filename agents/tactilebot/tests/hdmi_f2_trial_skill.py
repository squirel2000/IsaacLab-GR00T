"""Controller candidates for the offline F2 grid."""
import numpy as np

from hdmi_gates import vision_entry_skill as ve
from hdmi_gates.vision_entry_skill import (
    CAP_N, DEEP_INSERT_DEPTH_MM, FEED_STOP_N, FORCE_N, FREE_DEPTH_MM, FREE_PERIODS,
    IN_HOLE_CAP_N, IN_HOLE_DEPTH_MM, IN_HOLE_DESCENT_TIMEOUT_S, IN_HOLE_STALL_S,
    IN_HOLE_TARGET_MAX_N, INSERT_TARGET_N, SEAT_DEPTH_MM, SEAT_FORCE_N,
    SEAT_STALL_BAND_MM, STALL_S, ZERO, EntryEvidence,
)


class TrialSkill(ve.VisionEntrySkill):
    arm = "baseline"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.deep_best = np.inf
        self.deep_progress_s = 0.
        self.unload_end_tick = None

    def report(self, name, outcome, start, **params):
        if name == "unload" and outcome == "unloaded":
            self.unload_end_tick = self.b.steps
        return super().report(name, outcome, start, **params)

    def in_hole_command(self, target, lateral, pivot_travel, *, deep):
        pivot = deep
        if deep and self.arm == "pivot_stall":
            now, height = self.b.sim_time(), self.b.tip_est_mm()[2]
            if height <= self.deep_best - .025:
                self.deep_best, self.deep_progress_s = height, now
            pivot = (now - self.deep_progress_s >= STALL_S and
                     min(self.force[2], self.raw_force[2]) >= .30)
        delta, turn = super().in_hole_command(target, lateral, pivot_travel, deep=deep)
        if self.arm == "pivot_off" or not pivot:
            turn = ZERO
        if (self.arm == "faster_in_hole" and deep and np.linalg.norm(self.raw_force) < 1.
                and delta[2] < 0.):
            delta[2] = max(2. * delta[2], -ve.IN_HOLE_SPEED_MM_S * self.b.dt)
        return delta, turn

    def _descend(self, rim_z, ticks_per_period):
        if self.arm != "low_floor":
            return super()._descend(rim_z, ticks_per_period)
        return self._descend_low_floor(rim_z, ticks_per_period)

    def _descend_low_floor(self, rim_z, ticks_per_period):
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
            depth = -height
            at_depth = branch is not None and depth >= SEAT_DEPTH_MM
            near_floor = branch is not None and depth >= SEAT_DEPTH_MM - SEAT_STALL_BAND_MM
            floor_stall = near_floor and stalled
            supported = min(axial, raw_axial) > SEAT_FORCE_N
            seat_ticks = seat_ticks + 1 if (at_depth or floor_stall) and supported else 0
            if seat_ticks >= 3 * ticks_per_period:
                return self.report("seat_check", "seated", start, height_mm=float(height),
                                   axial_n=float(axial), floor_stall=not at_depth)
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
                stall_limit = IN_HOLE_STALL_S if in_hole else STALL_S
                if not seat_ticks and stall_time >= stall_limit:
                    return self.report("descent", "jam", start, height_mm=float(height), axial_n=float(axial))
                top_n = IN_HOLE_TARGET_MAX_N if in_hole else CAP_N
                target = INSERT_TARGET_N + (top_n - INSERT_TARGET_N) * min(1., stall_time / stall_limit)
                if near_floor:
                    target = 1.4
                if seat_ticks:
                    delta = ZERO
                elif in_hole:
                    delta, turn = self.in_hole_command(target, correction_xy, pivot_travel, deep=deep)
                    correction_xy += delta[:2]
                    pivot_travel += np.linalg.norm(turn)
                else:
                    delta = self.insert_delta(target)
                if height <= -SEAT_DEPTH_MM - 1.1 and delta[2] < 0:
                    return self.report("seat_check", "seat_unconfirmed", start, height_mm=float(height))
            if self.step("insert" if branch else "vertical_entry", delta, turn):
                return self.report("descent", "cap", start, height_mm=float(height), axial_n=float(axial))
            tick += 1
        return self.report("descent", "timeout", start, height_mm=float(height), axial_n=float(axial))

