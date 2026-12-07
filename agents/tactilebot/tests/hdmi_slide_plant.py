"""Quasi-static HDMI contact fixture. Coordinates are in the socket frame, mm and N."""

import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_gates import compliant_insert as CI

GEOMETRY = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
MU = .2
FLOOR_MM = -9.9
IPC_GAP_MM = .2
IPC_STIFFNESS_N_MM = 6.
F1_IPC_DISTANCE_MM = .5
CLEARANCE_MM = .015
_ZERO = np.zeros(3)
# A-only fit of modeled pad shear against the saved slide rotation peak.
# This equivalent shear enters the rotation model, never the controller's force.
PAD_SHEAR_FROM_NORMAL = .28521
EXTRACTION_N_PER_MM = 32.  # C diagnostic: first 0.05 mm command generates ~1.6 N tension
# F2d-r2 nominal-command fit to upright/low-tilt entry records.
MOUTH_PROFILE = (.07861, .13325, .36360, 1.01066, .16114, 2.14053, 1.32992,
                 .18457, .50117, .03989, 1.69611, 10.15299, .06334)
MOUTH_GUIDANCE = (.32169, 2.69335, 1.5)  # axial-to-shear ratio, effective lateral stiffness, lag

with (GEOMETRY / "s1c_geometry_evidence.json").open() as stream:
    cad = json.load(stream)
OPENING = np.array(cad["hole_polygon_mm"])
_PLUG = np.array(cad["plug_polygon_mm"]) - cad["tip_centroid_local_mm"][:2]
# The measured mouth is horizontally monotone. Keep the chamfer shape, including
# its nonconvex portions, by interpolating the actual right-hand boundary.
_RIGHT = OPENING[1:-1][::-1]
_EDGES = np.roll(_PLUG, -1, axis=0) - _PLUG
_PERIMETER = np.concatenate([
    p + np.linspace(0, 1, int(np.ceil(np.linalg.norm(d) / .12)), endpoint=False)[:, None] * d
    for p, d in zip(_PLUG, _EDGES)
])
_PERIMETER = np.c_[_PERIMETER, np.zeros(len(_PERIMETER))]
_FIXED_PERIMETER = _PERIMETER - [0., 0., cad["tip_centroid_local_mm"][2]]

with (GEOMETRY / "s1c_asset_geometry.json").open() as stream:
    assets = json.load(stream)
_PLUG_MESH = np.concatenate([mesh["points"] for mesh in assets["HDMI"]]) * 1000.
_SLOT_Z = np.concatenate([mesh["points"] for mesh in assets["HDMISlot"]])[:, 2] * 1000.
_F2E_DHAT_MM = .5
_F2E_FLOOR_MM = np.unique(_SLOT_Z)[-2] - _SLOT_Z.max() + _F2E_DHAT_MM
_F2E_MIN_SEAT_DEPTH_MM = 9.26
_SHOULDER = np.unique(_PLUG_MESH[np.isclose(_PLUG_MESH[:, 2], 10.)], axis=0)
_SHOULDER -= cad["tip_centroid_local_mm"]


class InHandRotation:
    """S2C5 wrench-response model. Calibration and assumptions are in the r4 report."""

    # Columns are pad-moment, tangential and axial slopes. The pooled slopes
    # supply the upright endpoint. S2C5 fit intercepts are not added together.
    _POOLED = (.00524, .09337, .00907)
    _TILTED = {90: (.02023, .66863, .15362), 180: (.00807, .16151, .04110)}
    _WEIGHTS = (.65, .25, .10)
    PAD_LEVER_MM = 24.57
    SLIDE_GAINS = (.23550456, .64431713, .13112107)  # rapid shear, retained saturation, shear rate

    def __init__(self, direction, start_tilt_deg=0.):
        if direction not in self._TILTED:
            raise ValueError("rotation direction must be d90 or d180")
        self.lift_gain = .026 if direction == 90 else .050
        self.loaded_intercept = .043 if direction == 90 else .144
        self.load_axis = np.array([.06, -1. if direction == 90 else 1., .10])
        self.load_axis /= np.linalg.norm(self.load_axis)
        self.upright = tuple(w * b for w, b in zip(self._WEIGHTS, self._POOLED))
        self.tilt_delta = tuple(w * (b - a) for w, a, b in zip(self._WEIGHTS, self._POOLED, self._TILTED[direction]))
        self.elastic = self.held = self.creep = 0.
        self.slide_elastic = self.slide_history = 0.
        self.start_tilt = min(1., abs(start_tilt_deg) / 10.)

    def update(self, lift_mm, tilt_deg, axial, tangent, moment, dt, *, sliding=False, slide_gains=None):
        tilt = min(1., abs(tilt_deg) / 10.)
        lift = self.lift_gain * min(2.3, max(0., lift_mm))
        motion = np.array([.060 * (tilt - self.start_tilt), -lift, .16 * lift])
        static = 0.
        if axial > .15:
            moment_slope, tang_slope, axial_slope = (
                base + tilt * delta for base, delta in zip(self.upright, self.tilt_delta)
            )
            static = (moment_slope * moment + tang_slope * tangent + axial_slope * axial
                      + self.loaded_intercept * tilt * min(1., axial / .6))
            self.creep += .049 * tangent * dt
        else:
            self.creep *= np.exp(-dt / .035)
        self.elastic += -np.expm1(-dt / .020) * (static - self.elastic)
        self.held = max(self.held, self.elastic)
        rapid, saturation, rate = self.SLIDE_GAINS if slide_gains is None else slide_gains
        shear = min(tangent, 1.) * np.clip(axial / .25, 0., 1.) if sliding else 0.
        self.slide_elastic += -np.expm1(-dt / .035) * (rapid * shear - self.slide_elastic)
        self.slide_history += -np.expm1(-rate * shear * dt) * (saturation - self.slide_history)
        return motion + self.load_axis * (
            .65 * self.elastic + .35 * self.held + self.creep + self.slide_elastic + self.slide_history
        )


def wall_gaps(xy):
    """Signed distances to the active mouth boundaries and their inward normals."""
    x, y = xy.T
    i = np.clip(np.searchsorted(_RIGHT[:, 1], y) - 1, 0, len(_RIGHT) - 2)
    lo, hi = _RIGHT[i], _RIGHT[i + 1]
    slope = (hi[:, 0] - lo[:, 0]) / (hi[:, 1] - lo[:, 1])
    norm = np.hypot(1, slope)
    right = np.interp(y, _RIGHT[:, 1], _RIGHT[:, 0])
    return np.array([x + 3., (right - x) / norm, y + 8., 8. - y]), slope, norm


def contain(xy, points):
    """Project a captured section against the unilateral walls."""
    xy = xy.copy()
    for _ in range(16):
        gaps, slope, norm = wall_gaps(xy + points)
        wall, index = np.unravel_index(np.argmin(gaps), gaps.shape)
        if gaps[wall, index] >= CLEARANCE_MM - 1e-8:
            break
        normals = ([1., 0.], np.array([-1., slope[index]]) / norm[index], [0., 1.], [0., -1.])
        xy += (CLEARANCE_MM - gaps[wall, index]) * np.asarray(normals[wall])
    return xy


def mouth_load(y, edge_z, lowest_z, clearance, profile=MOUTH_PROFILE):
    """Empirical shoulder loads and light drag from the upright entry recordings."""
    peak_z, width, tail, decay, rim, neg, pos, y_neg, y_pos, drag, edge_gain, tilt_loss, shift = profile
    edge_delta = edge_z - lowest_z
    height = lowest_z + edge_gain * edge_delta

    def shoulder(dz):
        bump = math.exp(-(dz / width)**2)
        return bump if dz >= 0. else (1. - tail) * bump + tail * math.exp(dz / decay)

    negative = neg * min(1.25, max(0., (y_neg - y) / .22)) * shoulder(height - peak_z)
    positive = (pos * min(1.25, max(0., (y - y_pos) / .16))
                * math.exp(-tilt_loss * edge_delta) * shoulder(height - peak_z - shift))
    running = drag * min(1., max(0., (.055 - height) / .12)) * math.exp(-max(0., -lowest_z - .9) / .7)
    near_wall = (rim * min(1.4, max(0., (.15 - clearance) / .16))
                 * min(1., max(0., (.24 - lowest_z) / .13))
                 * min(1., max(0., (lowest_z + 1.3) / .8)))
    return negative + positive + running + near_wall


class SlidePlant:
    dt = 1 / 120
    substeps = 6
    period_s = CI.PERIOD_S

    def __init__(self, start_offset=(0., 0.), *, tilt_deg=0., tilt_axis=(0., 1.), yaw_deg=0.,
                 disturbances=False, seed=0, legacy_handover=False, f1_contactdiag=False,
                 rotation_direction=None, air_lift_mm=0., slide_contact=False,
                 pad_shear_from_normal=PAD_SHEAR_FROM_NORMAL, mouth_entry=False,
                 housing_contact=False, inhand_tilt_deg=(0., 0.), insertion_growth_deg=(0., 0.)):
        self.slide_contact = slide_contact
        self.mouth_entry = mouth_entry
        self.housing_contact = housing_contact
        self.inhand_offset_deg = np.r_[inhand_tilt_deg, 0.]
        self.insertion_growth_deg = np.r_[insertion_growth_deg, 0.]
        self.insertion_growth_fraction = 0.
        self._mouth_xy_mm = 0.
        self._mouth_fully_captured = False
        self.pad_shear_from_normal = pad_shear_from_normal
        self.perimeter = _FIXED_PERIMETER if slide_contact else _PERIMETER
        self._catch_z = None
        self._last_command_z = None
        self.cmd = np.array([0., 0., 1.5])
        self.cmd[2] += air_lift_mm
        self.start_z = self.cmd[2]
        self.hole = -np.asarray(start_offset, dtype=float)
        self.rotation = (Rotation.from_rotvec(np.r_[np.asarray(tilt_axis) * tilt_deg, 0.], degrees=True)
                         * Rotation.from_euler("z", yaw_deg, degrees=True))
        self.start_rotation = self.rotation
        self.disturbances = disturbances
        self.legacy_handover = legacy_handover
        self.f1_contactdiag = f1_contactdiag
        self._peck_travel = 0.
        self._peck_burst = False
        self.rng = np.random.default_rng(seed)
        self.steps = 0
        self.drift = np.zeros(3)
        self.slip_mm = 0.
        self.contact_cycles = 0
        self._touched = False
        self._moving = False
        self._surface_xy = None
        self._captured = np.zeros(len(_PERIMETER), dtype=bool)
        self._inside = False
        self._physical_xy = self.cmd[:2] - self.hole
        self._physical_z = self.cmd[2]
        self._floor_z = FLOOR_MM
        self.peak_rim_force = 0.
        self.peak_rim_by_phase = {}
        self.peak_lateral = 0.
        self.burst_count = 0
        self.raw_false_touch_times = []
        self.false_touch_gaps_mm = []
        self._phase = None
        self.inhand = None if rotation_direction is None else InHandRotation(rotation_direction, tilt_deg)
        self._has_inhand = (self.inhand is not None or np.any(self.inhand_offset_deg)
                            or np.any(self.insertion_growth_deg))
        self.inhand_deg = self.inhand_offset_deg.copy()
        self.inhand_trace = []
        self.lowest_gap_mm = float("inf")
        self.peak_contact_n = 0.
        self.peak_contact_by_phase = {}

    def set_phase(self, name):
        self._phase = name

    def tip_est_mm(self):
        return self.cmd.copy()

    def measured_slip_mm(self):
        """Idealized in-hand tracking readout, relative to the start of the episode."""
        return float(np.linalg.norm(self.drift))

    def sim_time(self):
        return self.steps * self.dt

    def seated(self):
        if self.housing_contact:
            return self._inside and self.min_tip_depth_mm() >= _F2E_MIN_SEAT_DEPTH_MM
        return self._inside and self._physical_z <= self._floor_z + .08

    def physical_attitude(self):
        return self.rotation * Rotation.from_rotvec(self.inhand_deg, degrees=True)

    def min_tip_depth_mm(self):
        return -(self._physical_z + self.physical_attitude().apply(self.perimeter)[:, 2].max())

    def _contact(self, points, axis, shoulder=None):
        cmd = self.cmd + self.drift
        xy = cmd[:2] - self.hole
        activation = F1_IPC_DISTANCE_MM if self.f1_contactdiag or self.slide_contact else IPC_GAP_MM
        previous_z = self._last_command_z
        rising = previous_z is not None and cmd[2] > previous_z + 1e-9
        self._last_command_z = cmd[2]
        if cmd[2] + points[:, 2].min() > activation:
            self._mouth_xy_mm = 0.
            self._mouth_fully_captured = False
            self._surface_xy = None
            self._catch_z = None
            self._captured[:] = False
            self._inside = False
            self._physical_xy = xy
            self._physical_z = cmd[2]
            self.physical_min_gap_mm = cmd[2] + points[:, 2].min()
            return _ZERO.copy(), _ZERO, cmd[2] + points[:, 2].min(), True

        mouth_axial = mouth_shear = 0.
        guided_xy = xy
        if self.mouth_entry:
            gaps = wall_gaps(xy + points[:, :2])[0]
            vertex_z = cmd[2] + points[:, 2]
            lowest_z = vertex_z.min()
            mouth_axial = mouth_load(xy[1], vertex_z[np.argmin(gaps[1])], lowest_z, gaps.min())
            ratio, lateral_stiffness, tau = MOUTH_GUIDANCE
            mouth_shear = ratio * mouth_axial * np.clip((.126 - xy[0]) / .09, -1., 1.)
            fraction = -math.expm1(-self.dt / tau)
            self._mouth_xy_mm += fraction * (mouth_shear / lateral_stiffness - self._mouth_xy_mm)
            guided_xy = xy + [self._mouth_xy_mm, 0.]

        # Captured points stay on the inside of the wall while they remain submerged.
        active = self._captured & (cmd[2] + points[:, 2] < -.025)
        entry_xy = contain(guided_xy, points[active, :2]) if active.any() else guided_xy
        floor = _F2E_FLOOR_MM if self.housing_contact else FLOOR_MM
        floor_z = floor - points[:, 2].min()

        def support(candidate):
            outside = wall_gaps(candidate + points[:, :2])[0].min(axis=0) < CLEARANCE_MM - 1e-8
            limit = max(floor_z, -points[outside, 2].min()) if outside.any() else floor_z
            return outside, limit

        outside, limit = support(entry_xy)
        physical_xy = entry_xy
        # If the next commanded XY would lift the plug abruptly onto the rim,
        # compare with sticking at the previous actual XY. Select the feasible
        # pose that stores less axial and lateral spring energy.
        if limit - cmd[2] > .025 and np.any(xy != self._physical_xy):
            previous = contain(self._physical_xy, points[active, :2]) if active.any() else self._physical_xy
            previous_outside, previous_limit = support(previous)
            current_energy = (CI.K_LAT_N_PER_MM * np.sum((physical_xy - xy)**2)
                              + CI.K_AX_N_PER_MM * max(0., limit - cmd[2])**2)
            previous_energy = (CI.K_LAT_N_PER_MM * np.sum((previous - xy)**2)
                               + CI.K_AX_N_PER_MM * max(0., previous_limit - cmd[2])**2)
            if previous_energy < current_energy:
                physical_xy, outside, limit = previous, previous_outside, previous_limit

        # If the whole tip fits, allow lateral gel compliance to accommodate
        # the tilted shank at the rim before attributing the bind to axial load.
        if not outside.any() and cmd[2] < 0 and np.linalg.norm(axis[:2]) > 1e-5:
            depth = min(-cmd[2], -floor_z)

            def shank_at(depth):
                swept = np.r_[points[:, :2], points[:, :2] + np.maximum(0., depth - points[:, 2, None]) * axis[:2] / axis[2]]
                for start in (physical_xy, self._physical_xy):
                    candidate = contain(start, swept)
                    gaps, _, norm = wall_gaps(candidate + swept)
                    if gaps.min() >= CLEARANCE_MM - 1e-6:
                        return candidate
                    if self.housing_contact:
                        # Correct a residual at a piecewise-linear wall kink.
                        # At fixed Y the feasible X interval is exact.
                        left = (CLEARANCE_MM - gaps[0]).max()
                        right = ((gaps[1] - CLEARANCE_MM) * norm).min()
                        if left <= right and gaps[2:].min() >= CLEARANCE_MM - 1e-8:
                            return candidate + [np.clip(0., left, right), 0.]
                return None

            candidate = shank_at(depth)
            if candidate is not None:
                physical_xy = candidate
            else:
                low, high = 0., depth
                feasible_xy = physical_xy
                # Resolve below the 120 Hz feed increment for vertical entry.
                # Eight divisions can quantize a 10 mm bracket into 1.6 N load steps.
                for _ in range(14 if self.mouth_entry else 8):
                    mid = (low + high) / 2
                    candidate = shank_at(mid)
                    if candidate is None:
                        high = mid
                    else:
                        low, feasible_xy = mid, candidate
                limit, physical_xy = -low, feasible_xy

        support_points = None
        if shoulder is not None and not outside.any():
            # The housing projects beyond the socket. Its low edge can
            # contact the top face before the metal tip reaches the floor.
            outside_housing = wall_gaps(physical_xy + shoulder[:, :2])[0].min(axis=0) < 0.
            housing = shoulder[outside_housing]
            housing_z = _F2E_DHAT_MM - housing[:, 2].min()
            if housing_z >= limit:
                limit, support_points = housing_z, housing
            elif limit == floor_z:
                support_points = points

        gap = cmd[2] - limit
        f_axial = (CI.K_AX_N_PER_MM * max(0., -gap)
                   + IPC_STIFFNESS_N_MM * np.clip(IPC_GAP_MM - gap, 0., IPC_GAP_MM))
        legacy_edge_load = False
        if self.f1_contactdiag or self.slide_contact:
            # The IPC barrier acts across the mouth clearance as well as
            # above the face. Include the closest edge of an otherwise
            # fitting footprint, which the hard-support model omits.
            clearances = wall_gaps(physical_xy + points[:, :2])[0].min(axis=0)
            vertex_gap = cmd[2] + points[:, 2]
            if not self.mouth_entry and vertex_gap.max() > 0:
                reach = np.sqrt(np.maximum(0., activation**2 - np.maximum(0., clearances)**2))
                penetration = np.maximum(0., reach - np.maximum(0., vertex_gap))
                # A submerged vertex loses upward support as contact runs down
                # the wall. Nearby above-plane vertices can still ride the rim.
                if self.slide_contact:
                    penetration *= np.clip(1. + vertex_gap / .20, 0., 1.)
                precursor = IPC_STIFFNESS_N_MM * penetration.max()
                f_axial = max(f_axial, precursor)
                legacy_edge_load = precursor > 0.
        shear = CI.K_LAT_N_PER_MM * (physical_xy - guided_xy)
        f_axial = max(f_axial, mouth_axial) if self.mouth_entry else f_axial
        self._physical_xy = physical_xy
        self._physical_z = max(limit, cmd[2] + mouth_axial / CI.K_AX_N_PER_MM)
        self.physical_min_gap_mm = self._physical_z + points[:, 2].min()
        submerged = self._physical_z + points[:, 2] < -.035
        # Engage each newly submerged part of the tip. It remains constrained
        # by a wall until it rises back through the mouth.
        self._captured = (submerged & ~outside) | active
        if self.mouth_entry and self._captured.all():
            self._mouth_fully_captured = True
        self._inside = not outside.any()
        self._floor_z = floor_z

        rim = legacy_edge_load or limit > floor_z + 1e-7
        shear[0] += mouth_shear
        if rim and f_axial > 0 and not active.any():
            if self._surface_xy is None:
                self._surface_xy = xy.copy()
            drag = CI.K_LAT_N_PER_MM * (self._surface_xy - xy)
            magnitude = np.linalg.norm(drag)
            friction = MU * f_axial
            if magnitude > friction:
                drag *= friction / magnitude
                self._surface_xy = xy + drag / CI.K_LAT_N_PER_MM
            shear += drag
        else:
            self._surface_xy = None
        rim |= mouth_axial > .01 and cmd[2] + points[:, 2].min() >= -1.3
        contact_point = points[np.argmin(np.where(outside, points[:, 2], np.inf))] if outside.any() else _ZERO
        if self.slide_contact:
            near_rim = (np.abs(clearances) < .5 * activation) & (vertex_gap < 0.)
            # The r5 tensile law models extraction from a partial dip.
            # An upright tip leaving full capture is not a fresh partial entry.
            caught = (not self._mouth_fully_captured and submerged.any()
                      and not submerged.all() and near_rim.any())
            if not caught:
                self._catch_z = None
            elif rising and self._catch_z is None:
                self._catch_z = max(limit, previous_z)
            if self._catch_z is not None:
                extension = max(0., cmd[2] - self._catch_z)
                if extension:
                    f_axial = -EXTRACTION_N_PER_MM * extension / (1. + 2. * extension)
                    rim = True
                elif not rising:
                    self._catch_z = None
        force = np.r_[shear, f_axial]
        moment = np.cross(contact_point, force)
        if support_points is not None and f_axial > 0.:
            # Spread the normal reaction over the nearby supporting surface.
            weights = np.maximum(0., .10 - (support_points[:, 2] - support_points[:, 2].min()))
            arm = np.average(support_points, axis=0, weights=weights)
            moment += np.cross(arm, [0., 0., f_axial])
        return force, moment, cmd[2] + points[:, 2].min(), rim

    def step(self, d_pos, d_rv):
        start, initial = self.cmd.copy(), self.rotation
        d_pos, d_rv = np.asarray(d_pos), np.asarray(d_rv)
        moving = bool(np.linalg.norm(d_pos[:2]) > 1e-9)
        burst = _ZERO
        if self.disturbances and self._moving and not moving:
            burst = np.array([self.rng.uniform(1.5, 2.1), 0., .62])
            self.burst_count += 1
        if self.f1_contactdiag and self.disturbances and self._phase == "peck_search":
            # One moving-load pulse per traverse. A climb interrupts the
            # move, and descent into the next probe rearms the pulse.
            if moving:
                self._peck_travel += np.linalg.norm(d_pos[:2])
                if self._peck_travel >= .15 and not self._peck_burst:
                    burst = np.array([self.rng.uniform(1.5, 2.1), 0., 0.])
                    self.burst_count += 1
                    self._peck_burst = True
            elif d_pos[2] < 0. and self._moving:
                gap = start[2] + d_pos[2] + self.drift[2] + initial.apply(self.perimeter)[:, 2].min()
                if .35 <= gap <= 1.75:
                    burst = np.array([0., 0., self.rng.uniform(.54, .66)])
                else:
                    burst = _ZERO
                self._peck_travel = 0.
                self._peck_burst = False
            elif d_pos[2] < 0.:
                self._peck_travel = 0.
                self._peck_burst = False
            elif self._moving:
                burst = _ZERO
        self._moving = moving
        turning = bool(np.any(d_rv))
        if not turning:
            points = initial.apply(self.perimeter)
            axis = initial.apply([0., 0., 1.])
        samples = []
        for k in range(1, self.substeps + 1):
            fraction = k / self.substeps
            self.cmd = start + fraction * d_pos
            if turning:
                self.rotation = Rotation.from_rotvec(fraction * d_rv, degrees=True) * initial
                points = self.rotation.apply(self.perimeter)
                axis = self.rotation.apply([0., 0., 1.])
            shoulder = None
            if self._has_inhand:
                # Compose in-hand perturbation with the commanded footprint and
                # shank. The prior substep's wrench sets this substep's attitude.
                physical = self.physical_attitude()
                contact_points = physical.apply(self.perimeter)
                contact_axis = physical.apply([0., 0., 1.])
            else:
                physical = self.rotation
                contact_points, contact_axis = points, axis
            if self.housing_contact and self.cmd[2] < -7.:
                shoulder = physical.apply(_SHOULDER)
            self.steps += 1
            f, m, lowest_gap, rim = self._contact(contact_points, contact_axis, shoulder)
            modeled_rotation = _ZERO
            if self.inhand is not None:
                tilt = np.rad2deg(np.arctan2(np.hypot(*axis[:2]), axis[2]))
                # Shift the contact wrench from the tip to the pad midpoint.
                pad_m = m - self.inhand.PAD_LEVER_MM * np.cross(contact_axis, f)
                tangent = float(np.hypot(*f[:2]))
                sliding = self.slide_contact and moving and self._phase in ("directed_slide", "local_contact_search")
                pad_shear = tangent + self.pad_shear_from_normal * max(0., f[2]) if sliding else tangent
                modeled_rotation = self.inhand.update(
                    float(self.cmd[2] - self.start_z), tilt, float(f[2]),
                    pad_shear, float(np.linalg.norm(pad_m)), self.dt, sliding=sliding,
                )
            if self._has_inhand:
                if self._phase == "insert" and f[2] > .15:
                    # Retain the measured growth through the last loaded 1.8 mm.
                    progress = float(np.clip((-self.physical_min_gap_mm - 7.) / 1.8, 0., 1.))
                    self.insertion_growth_fraction = max(self.insertion_growth_fraction, progress)
                self.inhand_deg = (modeled_rotation + self.inhand_offset_deg
                                   + self.insertion_growth_fraction * self.insertion_growth_deg)
                self.inhand_trace.append(self.inhand_deg)
            if self._has_inhand or self.housing_contact:
                self.lowest_gap_mm = min(self.lowest_gap_mm, lowest_gap)
            contact_n = float(np.linalg.norm(f))
            self.peak_contact_n = max(self.peak_contact_n, contact_n)
            self.peak_contact_by_phase[self._phase] = max(self.peak_contact_by_phase.get(self._phase, 0.), contact_n)
            # Wall shear loads the mouth even when the axial support is the
            # seat floor. Exclude only the axial floor load from the rim metric.
            magnitude = float(np.linalg.norm(f if rim else f[:2]))
            self.peak_rim_force = max(self.peak_rim_force, magnitude)
            self.peak_rim_by_phase[self._phase] = max(self.peak_rim_by_phase.get(self._phase, 0.), magnitude)
            self.peak_lateral = max(self.peak_lateral, float(np.linalg.norm(f[:2])))
            if self.disturbances:
                if rim and f[2] >= .5:
                    self._touched = True
                elif self._touched and f[2] < .08:
                    self._touched = False
                    self.contact_cycles += 1
                    # The diagnosed F1 attempts accumulated drift toward -x.
                    drift_x = -.004 if self.f1_contactdiag else .004
                    increment = np.array([drift_x, 0., .009])
                    self.slip_mm += float(np.linalg.norm(increment))
                    self.drift += increment
                f = f + burst + self.rng.normal(0., .03, 3)
                if (k == self.substeps and self._phase == "peck_search"
                        and lowest_gap > (F1_IPC_DISTANCE_MM if self.f1_contactdiag else IPC_GAP_MM) and f[2] >= .6):
                    self.raw_false_touch_times.append(self.sim_time())
                    self.false_touch_gaps_mm.append(float(lowest_gap))
            samples.append((f, m))
            if np.linalg.norm(f) >= 45.:
                return samples, "cap"
            if self.legacy_handover and self.seated():
                return samples, "seated"
        return samples, None
