"""F0: ForceHarness-style self-terminating force primitives for the HDMI insertion (pure; no simulator imports).

Design taken from ForceHarness (showlab/ForceHarness, MIT; arXiv 2611.21099): the caller (a fixed program
now, an LLM agent later) only picks a primitive and its parameters; inside a primitive the harness closes the
loop every control period, stops on its own events (contact, drop-in, stall, lateral block, force cap, time
limit), unloads, and returns a report of physical quantities (value +- standard error, window, flags) with no
task thresholds.

Why not run ForceHarness' own ``primitives/library.py`` on this plant: its force-through-lead law
(-F ~ K (p* - p), lead clamps 8-30 mm, k_f 1.5e-3..4.5e-3 m/s/N) assumes a 0.5-3 N/mm impedance-controlled arm.
Here the arm is stiff (PD 1.25e6, tracks within a step) and the compliance is the gel grasp: 40 N/mm axial,
24 N/mm lateral, 320 N*mm/deg rotational (compliant_insert.py). With K = 40 N/mm their push gain gives a loop gain
k_f K T = 4.5e-3 * 4e4 * 0.05 = 9 per update (unstable) and a 12 mm lead is 480 N. The primitives below keep
their structure and report format but use the loop gains derived in compliant_insert (loop gain 0.3).

Frames and units (all primitives): the HOLE frame, z out of the hole (+z = up / away), mm, N, N*mm, deg, s.
The backend reports the tip estimate from the arm command plus ONE free-air calibration (never live plug
truth): xy relative to where the episode started, z relative to the socket top face (negative = inside).
The only privileged signal is ``backend.seated()`` (the existing truth seated handover of S1(d)); it is
reported as such and replaced by a sensed check in F4.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import functools
import math
from typing import Callable, Dict, List, Optional, Protocol, Sequence, Tuple

import numpy as np

try:
    import compliant_insert as CI
except ImportError:  # pragma: no cover - package-style import
    from . import compliant_insert as CI


# --------------------------------------------------------------------------------------------- backend
class HdmiBackend(Protocol):
    """What the primitives need from a plant (simulation or real arm)."""

    period_s: float  # one control update (0.05 s = 6 physics steps at 120 Hz)
    substeps: int
    dt: float  # physics / sensor sample period

    def tip_est_mm(self) -> np.ndarray:
        """Estimated tip position, hole frame: xy from the episode start, z above the socket top face."""

    def step(self, d_pos_mm: Sequence[float], d_rotvec_deg: Sequence[float]) -> Tuple[List[Tuple[np.ndarray, np.ndarray]], Optional[str]]:
        """Move the arm command by d_pos (hole frame, mm) and rotate it about the tip estimate by d_rotvec
        (hole frame, deg), spread over one control period. Returns the per-substep tared (f_env N, m_env N*mm
        about the tip) samples and a guard flag: None, 'cap' (|F| above the fixed hard cap, arm frozen) or
        'seated' (privileged seated handover fired)."""

    def seated(self) -> bool:
        """Privileged seated handover (truth); the only truth any primitive reads."""

    def sim_time(self) -> float:
        """Seconds since the episode started."""


# ------------------------------------------------------------------------------------------ reporting
@dataclass
class Quantity:
    value: object
    sigma: Optional[float] = None
    unit: str = ""
    window_s: Optional[float] = None

    def as_dict(self):
        out = {"value": _r(self.value), "unit": self.unit}
        if self.sigma is not None:
            out["sigma"] = _r(self.sigma)
        if self.window_s is not None:
            out["window_s"] = _r(self.window_s)
        return out


def _r(x, nd=4):
    if isinstance(x, (list, tuple, np.ndarray)):
        if isinstance(x, np.ndarray):
            x = x.tolist()
        return [_r(float(v), nd) if isinstance(v, (float, int, np.number)) else _r(v, nd) for v in x]
    if isinstance(x, (float, np.floating)):
        return round(float(x), nd)
    return x


@dataclass
class Report:
    """One primitive call: what the caller (program or agent) reads back."""
    name: str
    params: Dict[str, object]
    termination: str = "running"  # the event that ended the call
    duration_s: float = 0.
    flags: List[str] = field(default_factory=list)
    quantities: Dict[str, Quantity] = field(default_factory=dict)
    events: List[Dict[str, object]] = field(default_factory=list)
    trace: List[Dict[str, object]] = field(default_factory=list)  # per update, for the monitor
    allowed_next: List[str] | None = None

    @property
    def flag(self) -> str:
        return self.flags[0] if self.flags else self.termination

    def q(self, key, default=None):
        return self.quantities[key].value if key in self.quantities else default

    def as_dict(self, with_trace=True):
        out = {"name": self.name, "params": {k: _r(v) for k, v in self.params.items()},
               "termination": self.termination, "duration_s": _r(self.duration_s, 3), "flags": list(self.flags),
               "quantities": {k: v.as_dict() for k, v in self.quantities.items()}, "events": self.events}
        if with_trace:
            out["trace"] = self.trace
        if self.allowed_next is not None:
            out["allowed_next"] = list(self.allowed_next)
        return out

    def text(self) -> str:
        """The one-paragraph tool result an agent reads (ForceHarness L2 'quantities' format)."""
        parts = [f"{self.name}: {self.termination} after {self.duration_s:.1f} s"]
        if self.flags:
            parts.append("flags=" + ",".join(self.flags))
        for k, v in self.quantities.items():
            if isinstance(v.value, (list, tuple, np.ndarray)):
                val = "(" + ", ".join(f"{x:+.2f}" for x in np.asarray(v.value, dtype=float)) + ")"
            elif isinstance(v.value, (float, int, np.floating)):
                val = f"{float(v.value):.3g}"
            else:
                val = str(v.value)
            sig = f" +- {v.sigma:.2g}" if v.sigma is not None else ""
            parts.append(f"{k}={val}{sig} {v.unit}".rstrip())
        return "; ".join(parts)


def mean_se(rows: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Mean and standard error over axis 0 (SE of a constant window; n >= 2)."""
    rows = np.asarray(rows, dtype=float)
    if len(rows) < 2:
        return rows.mean(0), np.full(rows.shape[1:], np.nan)
    return rows.mean(0), rows.std(0, ddof=1) / math.sqrt(len(rows))


# ------------------------------------------------------------------------------------------------ guard
@dataclass(frozen=True)
class Guard:
    """Fixed per-call limits the caller cannot change (the backend adds the hard |F| cap)."""
    force_max_n: float = 8.  # primitive-level |F| stop (hard cap stays in the backend, e.g. 45 N)
    lateral_block_n: float = 3.  # a lateral motion that builds this much |F_xy| is blocked
    max_lateral_mm: float = 2.5  # per call, from the call's start
    max_rot_deg: float = 1.  # per call
    max_speed_mm_s: float = 2.
    max_call_s: float = 180.  # peck_search probes up to ~90 grid points at ~1 s each


# --------------------------------------------------------------------------------------------- planners
class GridPlanner:
    """Blind peck order: a fixed list of probe points (episode coordinates)."""

    def __init__(self, pts):
        self.pts, self.k = list(pts), 0

    def next(self, xy_now):
        return self.pts[self.k] if self.k < len(self.pts) else None

    def observe(self, point, z_rel, f, m):
        self.skip()

    def skip(self):
        self.k += 1

    def summary(self):
        return {"planner": "grid", "points": len(self.pts)}


class BeliefPlanner:
    """Where is the opening? A probability map over hole-centre hypotheses (episode coordinates, res_mm cells
    inside radius_mm of the episode start) that every probe updates; the next probe goes where it would capture
    the most probability mass.

    prior: Gaussian (mean_xy, cov 2x2, e.g. from a camera estimate, anisotropic along the viewing ray) mixed with
    a uniform floor so a wrong camera can only slow the search, never stop it. A probe that touched the rim makes
    every hypothesis it would have captured (|probe - h| <= capture_mm per axis) unlikely (factor miss_p).
    Optional contact-moment cue: lever = (m_x, m_y) / F_z mapped by a calibrated 2x2 `moment_map` to a direction
    toward the opening; likelihood ~ exp(kappa * cos(angle between (h - probe) and that direction)).
    Exhausted (best capture < min_mass of what is left) -> None, the caller falls back to the blind grid."""

    def __init__(self, mean_xy=None, cov=None, radius_mm=2.6, reach_mm=2.4, res_mm=.1, capture_mm=.2,
                 uniform_w=.15, miss_p=.05, moment_map=None, kappa=1.5, min_lever_mm=.5, min_mass=.01,
                 max_probes=60):
        n = int(round(radius_mm / res_mm))
        ax = np.arange(-n, n + 1) * res_mm
        self.X, self.Y = np.meshgrid(ax, ax, indexing="ij")
        inside = np.hypot(self.X, self.Y) <= radius_mm + 1e-9
        self.res, self.cap_cells = res_mm, int(round(capture_mm / res_mm))
        self.reach = np.hypot(self.X, self.Y) <= reach_mm + 1e-9
        b = inside / inside.sum()
        if mean_xy is not None:
            cov = np.asarray(cov if cov is not None else np.eye(2) * .5 ** 2, dtype=float)
            d = np.stack([self.X - mean_xy[0], self.Y - mean_xy[1]], -1)
            g = np.exp(-.5 * np.einsum("...i,ij,...j->...", d, np.linalg.inv(cov), d)) * inside
            b = (1 - uniform_w) * g / max(g.sum(), 1e-300) + uniform_w * b
        self.b = b / b.sum()
        self.miss_p, self.moment_map, self.kappa, self.min_lever = miss_p, moment_map, kappa, min_lever_mm
        self.min_mass, self.max_probes, self.n_obs = min_mass, max_probes, 0
        self.prior = {"mean_xy": None if mean_xy is None else _r(mean_xy),
                      "cov": None if mean_xy is None else _r(np.asarray(cov).ravel())}
        self.history = []

    def _box(self, a):
        """Sum of a over the (2c+1)^2 cell box around every cell (zero padded)."""
        c = self.cap_cells
        p = np.pad(a, c)
        S = np.zeros((p.shape[0] + 1, p.shape[1] + 1))
        S[1:, 1:] = p.cumsum(0).cumsum(1)
        k = 2 * c + 1
        return S[k:, k:] - S[:-k, k:] - S[k:, :-k] + S[:-k, :-k]

    def next(self, xy_now, *, excluded=()):
        if self.n_obs >= self.max_probes:
            return None
        mass = np.where(self.reach, self._box(self.b), -1.)
        for x, y in excluded:
            mass[(self.X == x) & (self.Y == y)] = -1.
        if mass.max() < 0.:
            return None
        # small travel tie-break: prefer the nearer of two nearly equal choices
        dist = np.hypot(self.X - xy_now[0], self.Y - xy_now[1])
        score = mass - 1e-3 * dist * mass.max()
        i = np.unravel_index(int(np.argmax(score)), score.shape)
        if mass[i] < self.min_mass:
            return None
        return (float(self.X[i]), float(self.Y[i]))

    def observe(self, point, z_rel, f, m):
        self.n_obs += 1
        c = self.cap_cells * self.res + 1e-9
        hit = (np.abs(self.X - point[0]) <= c) & (np.abs(self.Y - point[1]) <= c)
        like = np.where(hit, self.miss_p, 1.)
        lever = None
        if self.moment_map is not None and f[2] > .3:
            lever = np.asarray(self.moment_map, dtype=float) @ (np.asarray(m[:2], dtype=float) / f[2])
            if np.linalg.norm(lever) >= self.min_lever:
                u = lever / np.linalg.norm(lever)
                dx, dy = self.X - point[0], self.Y - point[1]
                r = np.hypot(dx, dy) + 1e-9
                like = like * np.exp(self.kappa * (dx * u[0] + dy * u[1]) / r)
        self.b = self.b * like
        self.b /= self.b.sum()
        i = np.unravel_index(int(np.argmax(self.b)), self.b.shape)
        self.history.append({"probe": _r(point, 3), "lever": None if lever is None else _r(lever, 2),
                             "map_xy": [round(float(self.X[i]), 2), round(float(self.Y[i]), 2)]})

    def estimate(self):
        """Hole-centre estimate mean +- sigma (per axis) from the current map."""
        mx, my = float((self.b * self.X).sum()), float((self.b * self.Y).sum())
        sx = math.sqrt(max(float((self.b * (self.X - mx) ** 2).sum()), 0.))
        sy = math.sqrt(max(float((self.b * (self.Y - my) ** 2).sum()), 0.))
        return np.array([mx, my]), np.array([sx, sy])

    def summary(self):
        mu, sd = self.estimate()
        return {"planner": "belief", "prior": self.prior, "probes": self.n_obs, "hole_est": _r(mu, 3),
                "hole_sigma": _r(sd, 3), "moment_cue": self.moment_map is not None, "history": self.history}


def camera_prior_cov(est_xy, along_frac=.5, across_deg=30., floor_mm=.25):
    """Anisotropic covariance for a camera hole estimate: range error along the estimate's direction
    (along_frac of its length), bearing error across it (across_deg), never below floor_mm."""
    est = np.asarray(est_xy, dtype=float)
    r = float(np.linalg.norm(est))
    u = est / r if r > 1e-9 else np.array([1., 0.])
    v = np.array([-u[1], u[0]])
    s_al = max(floor_mm, along_frac * r)
    s_ac = max(floor_mm, r * math.sin(math.radians(across_deg)))
    return s_al ** 2 * np.outer(u, u) + s_ac ** 2 * np.outer(v, v)


# ---------------------------------------------------------------------------------------------- library
def _reported(fn):
    """Log a primitive's Report once it is final (flags set by the primitive itself, not just _run)."""
    @functools.wraps(fn)
    def wrapper(self, *a, **kw):
        rep = fn(self, *a, **kw)
        if self._log:
            self._log(rep)
        return rep
    return wrapper


class Primitives:
    """HDMI tool menu. Every call returns a Report; the arm is left unloaded and still."""

    def __init__(self, backend: HdmiBackend, guard: Guard = Guard(), gains: CI.Gains | None = None,
                 log: Optional[Callable[[Report], None]] = None):
        self.b, self.guard = backend, guard
        self.gains = gains or CI.Gains(dt=backend.dt, substeps=backend.substeps)
        self.contact_z_mm: Optional[float] = None  # rim height found by move_until_contact (tip estimate)
        self.calls: List[Report] = []
        self._log = log

    # ---- shared loop -------------------------------------------------------------------------------
    def _run(self, rep: Report, law, max_s: float, settle_s: float = .25, unload_to_n: Optional[float] = None,
             *, use_seated_handover: bool = True):
        """Run ``law(state) -> (d_pos_mm, d_rv_deg, stop_reason|None)`` once per control period.

        state = dict(t, f, m (filtered), tip (estimate), start_tip, cum_xy, cum_rv). Ends on the law's stop,
        the guard, the backend cap, optional seated handover, or max_s; then holds still for settle_s and fills the
        end-window statistics (f, m mean +- SE over the settle window)."""
        g, T = self.guard, self.b.period_s
        if hasattr(self.b, "set_phase"):
            self.b.set_phase(rep.name)
        filt = CI.LowPass(self.gains.filter_tau_s, self.b.dt)
        start_tip = self.b.tip_est_mm().copy()
        t0 = self.b.sim_time()
        cum_xy, cum_rv = np.zeros(2), np.zeros(2)
        peak = 0.
        samples, _ = self.b.step(np.zeros(3), np.zeros(3))  # one quiet period initialises the filter
        for f, m in samples:
            y = filt.update(np.r_[f, m])
        f_raw = np.asarray(samples[-1][0], dtype=float)
        stop = None
        for _ in range(int(math.ceil(min(max_s, g.max_call_s) / T))):
            state = dict(t=self.b.sim_time() - t0, f=y[:3], m=y[3:], f_raw=f_raw, tip=self.b.tip_est_mm(),
                         start_tip=start_tip, cum_xy=cum_xy.copy(), cum_rv=cum_rv.copy())
            d_pos, d_rv, stop = law(state)
            if stop:
                break
            d_pos, d_rv = np.asarray(d_pos, dtype=float), np.asarray(d_rv, dtype=float)
            # guard: speed, per-call lateral / rotation totals (moving back inside is always allowed)
            n = np.linalg.norm(d_pos)
            if n > g.max_speed_mm_s * T:
                d_pos = d_pos * (g.max_speed_mm_s * T / n)
            d_pos[:2] = CI.total_clip(d_pos[:2], cum_xy, g.max_lateral_mm)
            d_rv[:2] = CI.total_clip(d_rv[:2], cum_rv, g.max_rot_deg)
            cum_xy += d_pos[:2]
            cum_rv += d_rv[:2]
            samples, flag = self.b.step(d_pos, d_rv)
            for f, m in samples:
                y = filt.update(np.r_[f, m])
                peak = max(peak, float(np.linalg.norm(f)))
            f_raw = np.asarray(samples[-1][0], dtype=float)
            rep.trace.append({"t": round(self.b.sim_time() - t0, 3), "f": _r(y[:3], 3), "m": _r(y[3:], 2),
                              "tip": _r(self.b.tip_est_mm(), 4)})
            if flag == "cap":
                stop = "force_cap"
                rep.events.append({"t": rep.trace[-1]["t"], "event": "hard_cap"})
                break
            if use_seated_handover and flag == "seated":
                stop = "seated"
                break
            if np.linalg.norm(y[:3]) > g.force_max_n:
                stop = "force_max"
                break
        else:
            stop = "time_limit"
        rep.termination = stop
        rep.quantities["stop_tip_height"] = Quantity(float(self.b.tip_est_mm()[2]), None, "mm")
        # unload: after an early stop back off along +z (<= 0.3 mm) until the axial load is <= unload_to_n
        if unload_to_n is not None and stop not in ("seated", "force_cap"):
            backed = 0.
            while y[2] > unload_to_n and backed < .3:
                samples, flag = self.b.step(np.array([0., 0., .5 * T]), np.zeros(3))
                backed += .5 * T
                for f, m in samples:
                    y = filt.update(np.r_[f, m])
                if flag == "cap":
                    break
            rep.quantities["unloaded_by"] = Quantity(backed, None, "mm")
        # settle: hold the command still, average the end window
        win = []
        for _ in range(max(1, int(round(settle_s / T)))):
            samples, flag = self.b.step(np.zeros(3), np.zeros(3))
            win += [np.r_[f, m] for f, m in samples]
            if flag == "cap":
                rep.events.append({"event": "hard_cap_in_settle"})
                break
        mu, se = mean_se(np.asarray(win))
        rep.duration_s = self.b.sim_time() - t0
        tip = self.b.tip_est_mm()
        rep.quantities.update(
            F_axial=Quantity(mu[2], se[2], "N", settle_s), F_lat=Quantity(mu[:2], float(np.max(se[:2])), "N", settle_s),
            tip_moment=Quantity(mu[3:5], float(np.max(se[3:5])), "N*mm", settle_s),
            peak_force=Quantity(peak, None, "N"), tip_height=Quantity(tip[2], None, "mm"),
            lateral_moved=Quantity(cum_xy, None, "mm"), rotated=Quantity(cum_rv, None, "deg"))
        if self.contact_z_mm is not None:
            rep.quantities["advance"] = Quantity(self.contact_z_mm - tip[2], None, "mm")
        if use_seated_handover and self.b.seated() and "seated" not in rep.flags:
            rep.flags.insert(0, "seated")
        if abs(mu[2]) < .3 and float(np.linalg.norm(mu[:2])) < .1:
            rep.flags.append("unloaded")
        self.calls.append(rep)
        return rep

    def _axial(self, f_ref):
        return CI.AxialPI(CI.Gains(dt=self.b.dt, substeps=self.b.substeps, contact_n=min(1., f_ref), f_ref_n=f_ref))

    # ---- primitives ---------------------------------------------------------------------------------
    @_reported
    def move_until_contact(self, max_mm: float = 6., speed_mm_s: float = 1., contact_n: float = 1.) -> Report:
        """Straight along -z until the axial load reaches contact_n. Records the rim height."""
        rep = Report("move_until_contact", dict(max_mm=max_mm, speed_mm_s=speed_mm_s, contact_n=contact_n))
        T = self.b.period_s

        def law(s):
            if s["f"][2] >= contact_n:
                return 0, 0, "contact"
            if s["start_tip"][2] - s["tip"][2] >= max_mm:
                return 0, 0, "max_distance"
            return [0, 0, -speed_mm_s * T], [0, 0, 0], None

        rep = self._run(rep, law, max_s=max_mm / speed_mm_s + 2, unload_to_n=.3 * contact_n)
        if rep.termination == "contact":
            # the rim height is where the load crossed contact_n (gel compression ~ contact_n / 40 N/mm)
            self.contact_z_mm = float(rep.q("stop_tip_height"))
            rep.flags.insert(0, "contact")
            rep.quantities["contact_height"] = Quantity(self.contact_z_mm, None, "mm")
        else:
            rep.flags.insert(0, "no_contact")
        return rep

    @_reported
    def search(self, force_n: float = 1.5, radius_max_mm: float = 1.8, pitch_mm: float = .3,
               speed_mm_s: float = 1.5, drop_mm: float = .3, max_s: float = 45.) -> Report:
        """Press at force_n while following an Archimedean spiral (r = pitch * theta / 2 pi) around the start;
        stop when the tip estimate drops drop_mm below the rim height (dropped_in), the lateral motion is
        blocked (lateral_block: an edge caught the hole wall), or the spiral reaches radius_max (not_found)."""
        rep = Report("search", dict(force_n=force_n, radius_max_mm=radius_max_mm, pitch_mm=pitch_mm,
                                    speed_mm_s=speed_mm_s, drop_mm=drop_mm))
        if self.contact_z_mm is None:
            rep.termination = "no_contact_height"
            rep.flags.append("precondition_failed")
            return rep
        axial, T, th = self._axial(force_n), self.b.period_s, [0.]
        ref_z = self.contact_z_mm
        st = {"loaded": False, "drops": 0}

        def law(s):
            if ref_z - s["tip"][2] >= drop_mm:
                return 0, 0, "dropped_in"
            if np.linalg.norm(s["f"][:2]) >= self.guard.lateral_block_n:
                return 0, 0, "lateral_block"
            v, _ = axial.update(s["f"][2])
            st["loaded"] |= s["f"][2] >= .8 * force_n
            # resistance drop: the load fell away under the same feed -> part of the plug is over the opening.
            # Hold the spiral where it is and let the axial feed find out whether it drops in.
            if st["loaded"] and s["f"][2] < .4 * force_n:
                if not st.get("dropping"):
                    st["drops"] += 1
                    rep.events.append({"t": round(s["t"], 3), "event": "resistance_drop", "at": _r(s["cum_xy"])})
                st["dropping"] = True
                return [0, 0, -v * T], [0, 0, 0], None
            st["dropping"] = False
            r = pitch_mm * th[0] / (2 * math.pi)
            if r >= radius_max_mm:
                return 0, 0, "not_found"
            th[0] += speed_mm_s * T / max(r, pitch_mm)  # constant arc speed (capped near the centre)
            r1 = pitch_mm * th[0] / (2 * math.pi)
            goal = np.array([r1 * math.cos(th[0]), r1 * math.sin(th[0])])
            return [*(goal - s["cum_xy"]), -v * T], [0, 0, 0], None

        rep = self._run(rep, law, max_s=max_s, unload_to_n=.5 * force_n)
        term = rep.termination
        flag = term if term in ("dropped_in", "lateral_block", "seated") else (
            "not_found" if term in ("not_found", "time_limit") else term)
        if flag not in rep.flags:
            rep.flags.insert(0, flag)
        rep.quantities["found_at"] = Quantity(rep.q("lateral_moved"), None, "mm")
        return rep

    @_reported
    def insert(self, force_n: float = 3., max_s: float = 40., v_max_mm_s: float = 1.) -> Report:
        """S1(d) hybrid force/position admittance (compliant_insert.Controller): axial PI on force_n, lateral
        force and tip moment driven toward zero. Ends seated / jammed_inside (feed stall in the hole) /
        jammed_rim (rim_edge or stall at the rim)."""
        rep = Report("insert", dict(force_n=force_n, max_s=max_s, v_max_mm_s=v_max_mm_s))
        g = CI.Gains(dt=self.b.dt, substeps=self.b.substeps, contact_n=min(1., force_n), f_ref_n=force_n,
                     v_max_mm_s=v_max_mm_s)
        ctrl = CI.Controller(g, initial_depth_mm=-float(self.b.tip_est_mm()[2]))
        last = {}

        def law(s):
            ctrl.observe(s["f"], s["m"])
            cmd = ctrl.command()
            last.update(cmd)
            if cmd["terminal"]:
                return 0, 0, cmd["event"]
            return ([*cmd["d_lateral_mm"], -cmd["d_axial_into_mm"]], [*cmd["d_rotvec_deg"], 0.], None)

        rep = self._run(rep, law, max_s=max_s, unload_to_n=1.)
        depth = -float(self.b.tip_est_mm()[2])
        if rep.termination == "seated" or self.b.seated():
            flag = "seated"
        elif rep.termination == "rim_edge" or depth < .5:
            flag = "jammed_rim"
        elif rep.termination in ("feed_stall", "time_limit", "force_max"):
            flag = "jammed_inside"
        else:
            flag = rep.termination
        if flag not in rep.flags:
            rep.flags.insert(0, flag)
        rep.quantities["depth_est"] = Quantity(depth, None, "mm")
        if last:
            rep.quantities["lateral_correction"] = Quantity(last["cum_lateral_mm"], None, "mm")
            rep.quantities["tilt_correction"] = Quantity(last["cum_rotvec_deg"], None, "deg")
        return rep

    @_reported
    def wiggle(self, amp_deg: float = .3, cycles: int = 2, period_s: float = 2., force_n: float = 2.,
               advance_mm: float = .3) -> Report:
        """Press at force_n while rocking about the tip: +-amp on hole x, then on hole y, `cycles` times.
        Stops early when the tip advances advance_mm (advanced) or the plug seats."""
        rep = Report("wiggle", dict(amp_deg=amp_deg, cycles=cycles, period_s=period_s, force_n=force_n))
        axial, T = self._axial(force_n), self.b.period_s
        total = 2 * cycles * period_s
        z0 = [None]

        def law(s):
            if z0[0] is None:
                z0[0] = s["tip"][2]
            if z0[0] - s["tip"][2] >= advance_mm:
                return 0, 0, "advanced"
            if s["t"] >= total:
                # return to the rocking centre before stopping
                if np.linalg.norm(s["cum_rv"]) < 1e-3:
                    return 0, 0, "done"
                return [0, 0, 0], [*(-np.clip(s["cum_rv"], -amp_deg * .2, amp_deg * .2)), 0], None
            k = int(s["t"] // period_s) % 2  # axis: 0 -> hole x, 1 -> hole y
            phase = 2 * math.pi * (s["t"] % period_s) / period_s
            target = np.zeros(2)
            target[k] = amp_deg * math.sin(phase)
            v, _ = axial.update(s["f"][2])
            return [0, 0, -v * T], [*(target - s["cum_rv"]), 0], None

        rep = self._run(rep, law, max_s=total + 3)
        if rep.termination not in rep.flags:
            rep.flags.insert(0, rep.termination)
        return rep

    @_reported
    def peck_search(self, pitch_mm: float = .35, radius_max_mm: float = 1.9, lift_mm: float = .2,
                    touch_n: float = .6, drop_mm: float = .2, partial_mm: float = .08, approach_mm_s: float = 1.,
                    touch_mm_s: float = .3, move_mm_s: float = 2., slow_band_mm: float = .3, move_block_n: float = 1.5,
                    center_xy_mm: Optional[Sequence[float]] = None, radius_min_mm: float = 0.,
                    max_s: float = 180., planner=None, fallback_grid: bool = True, *,
                    settle_periods: int = 2, marginal_band_mm: float = .25, confirm_cap_n: float = 1.5,
                    confirm_mm: float = .3, evaluated_xy_mm: Sequence[Sequence[float]] = ()) -> Report:
        """Find the opening without sliding on the rim (the 24 N/mm gel sticks: 0.12 mm of stuck travel is
        3 N). Probe a square grid (pitch_mm, nearest the start first, out to radius_max_mm): lift lift_mm above
        the rim height, move in free air, descend (touch_mm_s inside slow_band_mm of the rim) until the axial
        load reaches touch_n for two consecutive periods, holding depth for the second reading. Wait
        settle_periods after XY stops. A move-block climb requires two consecutive lateral threshold readings.
        Stops dropped_in when the tip passes drop_mm below the rim unloaded or confirms a touch at least
        partial_mm below it. Within marginal_band_mm of the rim on its upper side, descend at touch_mm_s
        for up to confirm_mm, limited by axial headroom to confirm_cap_n at the nominal gel stiffness.
        Lift if the remaining cap-limited step cannot advance the tip.
        Reaching drop_mm below the rim or releasing to half touch_n with at least 0.1 mm of continued descent
        confirms entry. Otherwise lift and continue. The last five rim touches give the median local reference
        and maximum lift/slow-band reference, both seeded by the initial contact.
        The grid is centred on center_xy_mm in episode coordinates (default: where the call starts); points
        within radius_min_mm or previously evaluated on a timed-out call are skipped. Targets must be within
        the per-call lateral guard with 0.05 mm clearance. Less than 0.005 mm progress over ten move periods
        skips a stalled target. Reports the probe map [x, y, z - local rim, F_z, m_x, m_y].
        planner (e.g. BeliefPlanner) replaces the blind order; when it is exhausted the blind grid follows
        (fallback_grid). Exhausting the search returns not_found."""
        rep = Report("peck_search", dict(pitch_mm=pitch_mm, radius_max_mm=radius_max_mm, lift_mm=lift_mm,
                                         touch_n=touch_n, drop_mm=drop_mm, radius_min_mm=radius_min_mm,
                                         center_xy_mm=None if center_xy_mm is None else _r(center_xy_mm)))
        if self.contact_z_mm is None:
            rep.termination = "no_contact_height"
            rep.flags.append("precondition_failed")
            return rep
        ref, T = self.contact_z_mm, self.b.period_s
        n = int(radius_max_mm // pitch_mm)
        pts = [(i * pitch_mm, j * pitch_mm) for i in range(-n, n + 1) for j in range(-n, n + 1)]
        pts = sorted((p for p in pts if max(1e-9, radius_min_mm) < math.hypot(*p) <= radius_max_mm + 1e-9),
                     key=lambda p: (round(math.hypot(*p), 6), math.atan2(p[1], p[0])))
        origin = self.b.tip_est_mm()[:2].copy()
        c = origin if center_xy_mm is None else np.asarray(center_xy_mm, dtype=float)
        pts = [tuple(c + np.asarray(p)) for p in pts]
        reach_mm = self.guard.max_lateral_mm - .05
        pts = [pt for pt in pts if math.dist(pt, origin) <= reach_mm
               and all(math.dist(pt, seen) >= .011 for seen in evaluated_xy_mm)]
        grid = GridPlanner(pts)
        st = {"phase": "up", "probes": [], "plan": planner or grid, "target": None, "fallback_at": None,
              "rim": ref, "top": ref, "climb": 0., "rim_heights": [ref], "dwell": 0, "touch": False,
              "block_count": 0, "move_distances": [], "confirm_travel": 0., "excluded": set()}
        if planner is not None:
            rep.params["planner"] = type(planner).__name__
        still = [0, 0, 0]

        def record_touch():
            z, f, m = st["contact"]
            st["probes"].append([*_r(st["touch_xy"], 3), round(z - st["rim"], 3), round(float(f[2]), 2),
                                 *_r(m[:2], 2)])

        def rim_touch():
            record_touch()
            z, f, m = st["contact"]
            st["plan"].observe(st["target"], z - st["rim"], f, m)
            heights = st["rim_heights"]
            heights.append(z)
            del heights[:-5]
            st.update(rim=float(np.median(heights)), top=max(heights), target=None, climb=0., phase="up")

        def next_target(xy, t):
            while True:
                plan = st["plan"]
                if isinstance(plan, BeliefPlanner):
                    target = plan.next(xy, excluded=st["excluded"])
                else:
                    target = plan.next(xy)
                if target is not None:
                    target = tuple(target)
                    if target not in st["excluded"] and math.dist(target, origin) <= reach_mm:
                        return target
                    elif target not in st["excluded"]:
                        st["excluded"].add(target)
                        rep.events.append({"t": round(t, 3), "event": "target_unreachable", "xy": _r(target, 3)})
                    if isinstance(plan, BeliefPlanner):
                        continue
                    if plan is grid:
                        grid.skip()
                        continue
                if plan is grid or not fallback_grid:
                    return None
                st.update(plan=grid, fallback_at=len(st["probes"]))
                rep.events.append({"t": round(t, 3), "event": "planner_exhausted_fallback_grid"})

        def law(s):
            f, z, xy = s["f_raw"], float(s["tip"][2]), s["tip"][:2]
            if st["phase"] == "settle":
                if st["dwell"] > 0:
                    st["dwell"] -= 1
                    return still, still, None
                st["phase"] = "down"
                v = touch_mm_s if z <= st["top"] + slow_band_mm else approach_mm_s
                return [0, 0, -v * T], still, None
            if st["phase"] == "down":
                if f[2] >= touch_n:
                    if not st["touch"]:
                        st["touch"] = True
                        return still, still, None
                    st["contact"] = z, f.copy(), s["m"].copy()
                    st["touch_xy"] = xy.copy()
                    if st["rim"] - z >= partial_mm:
                        record_touch()
                        return 0, 0, "dropped_in"
                    if 0. <= z - st["rim"] <= marginal_band_mm:
                        st.update(phase="confirm", confirm_travel=0., confirm_z=z, cap_step=False)
                    else:
                        rim_touch()
                elif st["rim"] - z >= drop_mm:
                    return 0, 0, "dropped_in"
                else:
                    st["touch"] = False
                    v = touch_mm_s if z <= st["top"] + slow_band_mm else approach_mm_s
                    return [0, 0, -v * T], still, None
            if st["phase"] == "confirm":
                advancing = z < st["confirm_z"] - 1e-6
                released = f[2] < .5 * touch_n and advancing and st["contact"][0] - z >= .1
                if st["rim"] - z >= drop_mm or released:
                    record_touch()
                    return 0, 0, "dropped_in"
                # A shorter final step keeps the nominal peak below the force cap.
                headroom_mm = (confirm_cap_n - f[2]) / CI.K_AX_N_PER_MM - 1e-8
                requested = min(touch_mm_s * T, confirm_mm - st["confirm_travel"])
                travel = min(requested, headroom_mm)
                if travel > 1e-8 and (not st["cap_step"] or advancing):
                    st.update(confirm_z=z, cap_step=travel < requested)
                    st["confirm_travel"] += travel
                    return [0, 0, -travel], still, None
                rim_touch()
            if st["phase"] == "up":
                if st["target"] is None:
                    st["target"] = next_target(xy, s["t"])
                    if st["target"] is None:
                        return 0, 0, "not_found"
                if z < st["top"] + lift_mm + st["climb"]:
                    return [0, 0, approach_mm_s * T], still, None
                st.update(phase="move", move_distances=[], block_count=0)
            d = np.asarray(st["target"]) - xy
            dn = float(np.linalg.norm(d))
            if dn < .01:  # allow the arm's position deadband
                st.update(phase="settle", dwell=settle_periods - 1, touch=False)
                if settle_periods > 0:
                    return still, still, None
                st["phase"] = "down"
                v = touch_mm_s if z <= st["top"] + slow_band_mm else approach_mm_s
                return [0, 0, -v * T], still, None
            distances = st["move_distances"]
            if distances and math.hypot(f[0], f[1]) >= move_block_n:
                st["block_count"] += 1
            else:
                st["block_count"] = 0
            if st["block_count"] >= 2 and st["climb"] < 3 * lift_mm:
                st["climb"] += lift_mm
                st["phase"] = "up"
                rep.events.append({"t": round(s["t"], 3), "event": "move_blocked_climb", "F_lat": _r(f[:2], 2)})
                return [0, 0, approach_mm_s * T], still, None
            if len(distances) == 10 and distances.pop(0) - dn < .005:
                target = st["target"]
                st["excluded"].add(target)
                rep.events.append({"t": round(s["t"], 3), "event": "target_unreachable", "xy": _r(target, 3)})
                st.update(phase="up", target=None, climb=0.)
                return still, still, None
            distances.append(dn)
            return [*(d * min(1., move_mm_s * T / dn)), 0], still, None

        rep = self._run(rep, law, max_s=max_s, unload_to_n=.5 * touch_n)
        term = rep.termination
        flag = term if term in ("dropped_in", "seated", "force_cap") else (
            "not_found" if term in ("not_found", "time_limit") else term)
        if flag not in rep.flags:
            rep.flags.insert(0, flag)
        rep.quantities["found_at"] = Quantity(self.b.tip_est_mm()[:2], None, "mm")
        rep.quantities["probes"] = Quantity(len(st["probes"]), None, "")
        rep.events.append({"event": "probe_map", "cols": ["x", "y", "z_minus_rim", "F_z", "m_x", "m_y"],
                           "rows": st["probes"]})
        if planner is not None:
            rep.events.append({"event": "planner", **planner.summary(), "fallback_at_probe": st["fallback_at"]})
            mu, sd = planner.estimate()
            rep.quantities["hole_est"] = Quantity(mu, float(np.max(sd)), "mm")
        return rep

    @_reported
    def lift(self, height_mm: float = .8, speed_mm_s: float = 1.) -> Report:
        """Straight +z until the tip estimate is height_mm above the rim height (or the start) and unloaded."""
        rep = Report("lift", dict(height_mm=height_mm, speed_mm_s=speed_mm_s))
        T = self.b.period_s
        ref = self.contact_z_mm

        def law(s):
            goal = (ref if ref is not None else s["start_tip"][2]) + height_mm
            # height only: moving in free air the gel reads ~0.3-0.6 N of drag, so a force condition never clears
            if s["tip"][2] >= goal:
                return 0, 0, "clear"
            return [0, 0, speed_mm_s * T], [0, 0, 0], None

        rep = self._run(rep, law, max_s=(height_mm + 12) / speed_mm_s)
        rep.flags.insert(0, rep.termination)
        return rep

    def call(self, name: str, **kw) -> Report:
        if name not in TOOLS:
            raise KeyError(f"unknown primitive {name!r}; tools: {sorted(TOOLS)}")
        return getattr(self, name)(**kw)


TOOLS = {"move_until_contact", "search", "peck_search", "insert", "wiggle", "lift"}


# --------------------------------------------------------------------------------------------- programs
def f1_fixed(p: Primitives, attempts: int = 2, wiggles: int = 2, planner_factory=None) -> Dict[str, object]:
    """F1 fixed sequence (no LLM, no truth except the seated handover):
    contact -> peck_search -> insert -> [jammed_inside: wiggle -> insert]* ; jammed_rim / not found: lift,
    re-touch, peck again (wider). The sliding `search` is kept as a tool but not used: on the gel grasp it sticks
    and blocks at > 3 N within 0.2 mm (F1 smoke 2026-11-21). Returns {'outcome', 'calls': [...]}"""
    out = {"program": "f1_fixed" if planner_factory is None else "f1_guided", "outcome": "fail"}
    # 0.5 mm/s: at 1 mm/s the first touch overshot to 2.6 N (smoke2), too close to the 3 N rim gate
    r = p.move_until_contact(speed_mm_s=.5)
    if r.flag == "seated":
        out["outcome"] = "seated"
        return out
    if r.flag != "contact":
        # no rim contact over the whole approach: the plug went straight into the opening
        ins = p.insert()
        out["outcome"] = "seated" if ins.flag == "seated" else "no_contact"
        return out
    radius, r_min = 1.9, 0.
    planner, evaluated = None, ()
    for attempt in range(attempts):
        # guided: one belief map for the whole episode (later passes keep what earlier probes ruled out)
        if planner_factory is not None and attempt == 0:
            planner = planner_factory()
        s = p.peck_search(radius_max_mm=radius, radius_min_mm=r_min, center_xy_mm=(0., 0.),
                          planner=planner, evaluated_xy_mm=evaluated)
        if s.termination == "force_cap":
            out["outcome"] = "cap"
            return out
        if s.flag == "seated":
            out["outcome"] = "seated"
            return out
        if s.flag == "dropped_in":
            ins = p.insert()
            for _ in range(wiggles):
                if ins.flag != "jammed_inside":
                    break
                p.wiggle()
                ins = p.insert()
            if ins.flag == "seated":
                out["outcome"] = "seated"
                return out
            if ins.termination == "force_cap":
                out["outcome"] = "cap"
                return out
        # retry: back off above the rim, re-touch, search wider
        if s.flag == "not_found" and attempt:
            return out
        p.lift()
        r = p.move_until_contact(speed_mm_s=.5)
        if r.flag == "seated":
            out["outcome"] = "seated"
            return out
        if r.flag != "contact":
            ins = p.insert()  # nothing to touch over the whole approach: the plug is over the opening
            out["outcome"] = "seated" if ins.flag == "seated" else "no_contact"
            return out
        if s.termination == "time_limit":
            rows = next(e["rows"] for e in s.events if e["event"] == "probe_map")
            evaluated = [row[:2] for row in rows]
            planner = None  # resume the unevaluated inner grid in radius order
        elif s.flag == "not_found":
            r_min = radius  # the inner grid is known empty; probe only the ring outside it
        radius = min(p.guard.max_lateral_mm - .1, radius + .5)
    return out


# --------------------------------------------------------------------------- ForceHarness protocol adapter
class FHProtocolAdapter:
    """Expose an HdmiBackend through the 8 members of ForceHarness' ``backends.base.Backend`` (metres, the
    hole frame standing in for the world frame), so their runner / monitor tooling can drive this plant.
    Their primitives library needs re-tuned gains for this stiffness first (module docstring)."""

    action_dim = 6

    def __init__(self, backend: HdmiBackend):
        self.b = backend
        self.dt = backend.period_s
        self._last = (np.zeros(3), np.zeros(3))

    @property
    def eef_pos(self):
        return self.b.tip_est_mm() / 1000.

    @property
    def eef_quat(self):
        return np.array([0., 0., 0., 1.])

    @property
    def gripper_opening(self):
        return None

    @property
    def sim_time(self):
        return self.b.sim_time()

    def step(self, dpos, drot=None, grip=None):
        samples, _ = self.b.step(np.asarray(dpos) * 1000., np.rad2deg(np.zeros(3) if drot is None else np.asarray(drot)))
        self._last = samples[-1]
        return self.wrench()

    def hold(self, n=1, grip=None):
        for _ in range(n):
            self.step(np.zeros(3))
        return self.wrench()

    def wrench(self):
        f, m = self._last
        return {"force": np.asarray(f, dtype=float), "torque": np.asarray(m, dtype=float) / 1000.}

    def reaction_force(self, w):
        return np.asarray(w["force"], dtype=float)


FH_BACKEND_MEMBERS = ("dt", "action_dim", "eef_pos", "eef_quat", "gripper_opening", "sim_time", "step", "hold",
                      "wrench", "reaction_force")
