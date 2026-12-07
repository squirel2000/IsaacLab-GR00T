"""CPU checks of the F0 ForceHarness-style HDMI primitives against a simple fake plant (no Isaac imports).

Fake plant (hole frame, mm): stiff arm, the tip follows the command except where the gel is compressed.
Rim face at z = 0 with the hole centre at `hole_xy`; the plug drops in only when its centre is within
`clear` of the hole centre; inside, lateral motion beyond the clearance meets a 24 N/mm wall and the floor is
at -9.9 mm. Gel axial stiffness 40 N/mm, rim friction mu = 0.2.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hdmi_gates'))
import fh_prims as FP

K_AX, K_LAT, MU, FLOOR = 40., 24., .2, -9.9


class FakePlant:
    dt = 1 / 120
    substeps = 6
    period_s = dt * substeps

    def __init__(self, start_offset=(0., 0.), clear=.3, z0=1.5, cap=45., creep_mm=0., deadband_mm=0.,
                 post_move_burst=None, ipc_rim=False, xy_creep_mm=0., x_limit_mm=None):
        self.hole = -np.asarray(start_offset, dtype=float)  # episode xy starts at 0; hole sits at -offset
        self.cmd = np.array([0., 0., z0])
        self.clear, self.cap, self.t = clear, cap, 0.
        self.inside = False
        self.f = np.zeros(3)
        # creep_mm: each rim touch pushes the plug up this much in the grasp (F1 batch: touch heights rose
        # 0.15-0.2 mm over a few probes); the tip estimate (commanded) does not see it
        self.creep_mm, self.rim, self._touching = creep_mm, 0., False
        # deadband_mm: commands smaller than this do not move the arm (an IK that stops at a tolerance and
        # reports the FK pose: v2 rerun, tip stuck 1e-4 mm short of a probe target for 180 s)
        self.deadband_mm = deadband_mm
        self.post_move_burst, self.ipc_rim = post_move_burst, ipc_rim
        self.xy_creep_mm, self.x_drift = xy_creep_mm, 0.
        self.x_limit_mm = x_limit_mm
        self._was_moving_xy, self._moves = False, 0
        self.peak_rim_force = 0.

    def _force(self):
        x, y, z = self.cmd
        z = z - self.rim
        rel = np.array([x + self.x_drift, y]) - self.hole
        if self.ipc_rim:
            # Approximate the asymmetric Q5 capture region in translation space.
            rel -= [.126, .438]
        aligned = np.all(np.abs(rel) <= self.clear)
        if z < 0 and (aligned or self.inside):
            self.inside = True
            excess = np.sign(rel) * np.maximum(np.abs(rel) - self.clear, 0)
            f_lat = K_LAT * excess  # env pushes the plug back toward the hole centre; reported as f_env
            f_ax = K_AX * max(0., FLOOR - z)
            return np.r_[-f_lat, f_ax]
        if z < 0:
            f_ax = K_AX * (-z) + (1.2 if self.ipc_rim else 0.)
            return np.r_[0., 0., f_ax]
        self.inside = False
        if self.ipc_rim:
            return np.array([0., 0., 6. * max(0., .2 - z)])
        return np.zeros(3)

    def tip_est_mm(self):
        return self.cmd.copy()

    def step(self, d_pos, d_rv):
        d_pos = np.asarray(d_pos, dtype=float)
        if self.deadband_mm:
            # lands 0.2 % short of each command, and ignores commands below the deadband
            d_pos = np.zeros(3) if np.linalg.norm(d_pos) < self.deadband_mm else d_pos * .998
        prev = self.cmd.copy()
        if self.x_limit_mm is not None:
            d_pos = d_pos.copy()
            d_pos[0] = min(prev[0] + d_pos[0], self.x_limit_mm) - prev[0]
        moving_xy = np.any(d_pos[:2])
        burst = None
        if self.post_move_burst and self._was_moving_xy and not moving_xy:
            self._moves += 1
            axial, lateral, every = self.post_move_burst
            if (self._moves - 1) % every == 0:
                burst = np.array([lateral, 0., axial])
        self._was_moving_xy = moving_xy
        out = []
        for j in range(1, self.substeps + 1):
            self.cmd = prev + d_pos * j / self.substeps
            self.t += self.dt
            f = self._force()
            if self.cmd[2] < 0 and not self.inside and np.linalg.norm(d_pos[:2]) > 0:
                f[:2] = -MU * f[2] * d_pos[:2] / np.linalg.norm(d_pos[:2])  # friction opposes sliding
            if not self.inside:
                self.peak_rim_force = max(self.peak_rim_force, float(np.linalg.norm(f)))
            if not self.inside and f[2] >= .5:
                self._touching = True  # a real touch (>= 0.5 N) ...
            elif self._touching and self.cmd[2] - self.rim > self.creep_mm + (.2 if self.ipc_rim else .05):
                self._touching = False  # ... creeps once, after lift-off: shows on the next touch, no load step
                self.rim += self.creep_mm
                self.x_drift += self.xy_creep_mm
            if burst is not None:
                f += burst
            self.f = f
            out.append((f.copy(), np.zeros(3)))
            if np.linalg.norm(f) >= self.cap:
                return out, "cap"
            if self.seated():
                return out, "seated"
        return out, None

    def seated(self):
        return self.inside and self.cmd[2] <= FLOOR + .1

    def sim_time(self):
        return self.t


def test_contact_records_rim_height():
    p = FP.Primitives(FakePlant((.6, 0.)))
    r = p.move_until_contact()
    assert r.flag == "contact"
    assert -0.06 < p.contact_z_mm < 0.0
    assert r.q("F_axial") < 1.0


@pytest.mark.parametrize("offset", [(1.0, 0.0), (-0.7, 0.9), (0.0, -1.5), (0.5, 0.5)])
def test_search_finds_offset_hole(offset):
    plant = FakePlant(offset)
    p = FP.Primitives(plant)
    p.move_until_contact()
    s = p.search()
    assert s.flag in ("dropped_in", "lateral_block"), s.text()
    assert np.all(np.abs(np.asarray(s.q("found_at")) - plant.hole) <= plant.clear + .2), s.text()


def test_search_reports_not_found_beyond_radius():
    p = FP.Primitives(FakePlant((3.0, 0.)))
    p.move_until_contact()
    s = p.search(radius_max_mm=1.0)
    assert s.flag == "not_found"
    assert np.linalg.norm(s.q("lateral_moved")) <= 1.0 + .1


@pytest.mark.parametrize("offset", [(0., 0.), (1.0, 0.), (-1.2, 0.8)])
def test_f1_program_seats(offset):
    plant = FakePlant(offset)
    p = FP.Primitives(plant)
    out = FP.f1_fixed(p)
    assert out["outcome"] == "seated", [c.text() for c in p.calls]
    assert plant.seated()
    names = [c.name for c in p.calls]
    assert names[0] == "move_until_contact" and "insert" in names
    if np.linalg.norm(offset) > plant.clear:
        assert names[1] == "peck_search"


def test_f1_program_gives_up_cleanly():
    p = FP.Primitives(FakePlant((4.0, 0.)))
    out = FP.f1_fixed(p)
    assert out["outcome"] == "fail"
    assert all(c.termination != "force_cap" for c in p.calls)
    assert max(np.linalg.norm(c.q("lateral_moved")) for c in p.calls) <= FP.Guard().max_lateral_mm + 1e-6


def test_guard_clips_lateral_total():
    p = FP.Primitives(FakePlant(), FP.Guard(max_lateral_mm=.5))
    rep = FP.Report("probe", {})
    p._run(rep, lambda s: ([.1, 0, 0], [0, 0, 0], None), max_s=3)
    assert np.linalg.norm(rep.q("lateral_moved")) <= .5 + 1e-9


def test_report_text_has_quantities_with_sigma():
    p = FP.Primitives(FakePlant((.6, 0.)))
    r = p.move_until_contact()
    txt = r.text()
    assert "contact_height=" in txt and "F_axial=" in txt and "+-" in txt


def test_fh_protocol_adapter_members():
    a = FP.FHProtocolAdapter(FakePlant())
    for name in FP.FH_BACKEND_MEMBERS:
        assert hasattr(a, name), name
    w = a.step(np.array([0., 0., -.002]))
    assert a.reaction_force(w).shape == (3,)


@pytest.mark.parametrize("off", [(.5, 0.), (0., -1.), (1.5, 0.), (-1., .9), (1.1, -1.2)])
def test_peck_search_finds_opening_without_sliding(off):
    p = FP.Primitives(FakePlant(off))
    assert p.move_until_contact().flag == "contact"
    r = p.peck_search()
    assert r.flag == "dropped_in", r.text()
    found = np.asarray(r.q("found_at"))  # episode coordinates; the hole sits at -offset
    assert np.all(np.abs(found + np.asarray(off)) <= .3 + 1e-6)
    assert r.q("peak_force") < 3.
    rows = [e for e in r.events if e["event"] == "probe_map"][0]["rows"]
    assert len(rows) == r.q("probes")


@pytest.mark.parametrize("off", [(1.2, .9), (-1.4, .35)])
def test_peck_search_stays_soft_when_the_touch_height_creeps(off):
    # F1 batch: touches rose ~0.17 mm above the first rim contact; a lift/slow band fixed to that contact
    # then hit the rim at 1 mm/s (2-4 N) and dragged across it (7-9 N lateral)
    p = FP.Primitives(FakePlant(off, creep_mm=.04))
    p.move_until_contact(speed_mm_s=.5)
    r = p.peck_search()
    assert r.flag == "dropped_in", r.text()
    assert r.q("probes") >= 6
    assert r.q("peak_force") < 1.5, r.q("peak_force")


def test_peck_search_arrives_despite_a_motion_deadband():
    # the probe target is reached within 0.01 mm, not 1e-6 mm: a residual below the arm's resolution must not
    # leave peck_search re-commanding it until time_limit (v2 rerun: 3/3 guided runs stuck, 0 probes)
    pl = FakePlant((1.0, .2), deadband_mm=2e-3)
    p = FP.Primitives(pl)
    p.move_until_contact(speed_mm_s=.5)
    r = p.peck_search(max_s=60.)
    assert r.flag == "dropped_in", r.text()
    assert r.q("probes") >= 1


def test_peck_search_not_found_outside_grid():
    p = FP.Primitives(FakePlant((3.5, 0.)))
    p.move_until_contact()
    r = p.peck_search(radius_max_mm=.8)
    assert r.flag == "not_found"


@pytest.mark.parametrize("offset,burst", [
    ((0., 1.), (.66, 2.1, 5)),
    ((.0011, .0014), (.62, 1.5, 5)),
])
def test_peck_search_confirms_ipc_entry(offset, burst):
    # Q2/Q3/Q5: force bursts, slow in-hand drift, and an asymmetric capture region with tilt omitted.
    plant = FakePlant(offset, clear=(.37, .66), post_move_burst=burst, ipc_rim=True,
                      creep_mm=.010, xy_creep_mm=-.004)
    p = FP.Primitives(plant)
    assert p.move_until_contact(speed_mm_s=.5).flag == "contact"
    plant.peak_rim_force = 0.
    r = p.peck_search()
    assert r.flag == "dropped_in" and plant.inside, r.text()
    assert r.q("peak_force") >= np.linalg.norm(burst[:2])
    assert not any(e["event"] == "move_blocked_climb" for e in r.events)
    rows = next(e["rows"] for e in r.events if e["event"] == "probe_map")
    assert all(0. <= row[2] <= .25 for row in rows)
    if len(rows) == 1:
        assert r.q("stop_tip_height") > p.contact_z_mm - .2  # release precedes the depth threshold
    assert plant.peak_rim_force <= 2.5


def test_peck_retry_prioritizes_unevaluated_inner_points():
    plant = FakePlant((-1.4, -.7), clear=.18)

    class ShortFirstPeck(FP.Primitives):
        def peck_search(self, **kw):
            if not any(call.name == "peck_search" for call in self.calls):
                # The original retry starts at (-1.05, -.70), 2.548 mm from its second ring target.
                kw["max_s"] = 44.
            return super().peck_search(**kw)

    p = ShortFirstPeck(plant)
    outcome = FP.f1_fixed(p)["outcome"]
    first, retry = [call for call in p.calls if call.name == "peck_search"]
    assert first.termination == "time_limit", first.text()
    assert retry.flag == "dropped_in" and outcome == "seated", retry.text()
    first_rows = next(e["rows"] for e in first.events if e["event"] == "probe_map")
    retry_rows = next(e["rows"] for e in retry.events if e["event"] == "probe_map")
    assert math.hypot(*retry_rows[0][:2]) <= 1.9
    assert {tuple(row[:2]) for row in first_rows}.isdisjoint(tuple(row[:2]) for row in retry_rows)
    assert max(math.dist(row["tip"][:2], first.q("found_at")) for row in retry.trace) <= 2.45 + 1e-4
    assert plant.peak_rim_force <= 2.5


def test_peck_search_skips_stalled_target_inside_guard_disk():
    plant = FakePlant((0., -.35), clear=.1, x_limit_mm=.25)
    p = FP.Primitives(plant)
    assert p.move_until_contact(speed_mm_s=.5).flag == "contact"
    r = p.peck_search()
    assert r.flag == "dropped_in", r.text()
    assert any(e["event"] == "target_unreachable" for e in r.events)
    assert plant.peak_rim_force <= 2.5


def test_lift_stops_at_height_and_log_sees_final_flags():
    seen = []
    p = FP.Primitives(FakePlant((.6, 0.)), log=lambda r: seen.append(r.flag))
    p.move_until_contact()
    r = p.lift(height_mm=.8)
    assert r.termination == "clear"
    assert abs(r.q("tip_height") - (p.contact_z_mm + .8)) < .1
    assert seen == ["contact", "clear"]


def _peck(off, planner=None):
    p = FP.Primitives(FakePlant(off))
    assert p.move_until_contact().flag == "contact"
    return p.peck_search(center_xy_mm=(0., 0.), planner=planner)


@pytest.mark.parametrize("off", [(1.0, 0.), (-1.5, 0.), (1., 1.), (0., -1.4)])
def test_guided_peck_beats_blind_with_a_rough_camera(off):
    hole = -np.asarray(off)
    a = np.deg2rad(30.)
    est = 1.5 * np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) @ hole  # 30 deg, +50 % off
    blind = _peck(off)
    guided = _peck(off, FP.BeliefPlanner(est, FP.camera_prior_cov(est)))
    assert guided.flag == blind.flag == "dropped_in"
    assert np.all(np.abs(np.asarray(guided.q("found_at")) - hole) <= .3 + 1e-6)
    assert guided.q("probes") < blind.q("probes"), (guided.q("probes"), blind.q("probes"))
    assert guided.q("peak_force") < 3.
    assert "hole_est" in guided.quantities


def test_guided_peck_survives_a_wrong_camera():
    off = (1.0, 0.)
    est = np.array([1.5, 0.])  # opposite side of the true hole (-1, 0)
    r = _peck(off, FP.BeliefPlanner(est, FP.camera_prior_cov(est, along_frac=.2, across_deg=10.)))
    assert r.flag == "dropped_in"
    assert np.all(np.abs(np.asarray(r.q("found_at")) + np.asarray(off)) <= .3 + 1e-6)


def test_belief_moment_cue_pulls_toward_lever_direction():
    b = FP.BeliefPlanner(moment_map=np.eye(2), kappa=2.)
    b.observe((0., 0.), 0., np.array([0., 0., 1.]), np.array([1., 0., 0.]))  # lever (1, 0) mm per N
    mu, _ = b.estimate()
    assert mu[0] > .3 and abs(mu[1]) < .1
    nxt = b.next((0., 0.))
    assert nxt[0] > 0


def test_camera_prior_cov_is_anisotropic():
    c = FP.camera_prior_cov([2., 0.], along_frac=.5, across_deg=10.)
    assert c[0, 0] > c[1, 1] and abs(c[0, 1]) < 1e-12
