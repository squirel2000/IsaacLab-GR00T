"""CPU extraction plant calibrated on the three archived F2 r7 withdrawals."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from contextlib import nullcontext
from unittest.mock import patch

from hdmi_gates import vision_entry_skill as r7

# r8 is live since 2026-11-25; these values restore the archived r7 withdrawal/feed behaviour.
R7_RESTORE = dict(COMPLIANT_WITHDRAW=False, FAST_IN_HOLE_SPEED_MM_S=0., LOW_LOAD_ENTRY_SPEED_MM_S=.25,
                  UNLOAD_RELIEF_SPEED_MM_S=.25, UNLOAD_RELIEF_GAIN=2.)

ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
ARCHIVED_F2_ROOT = ROOT / "fh_f3f/f10/stage/var/hdmi_gates/skill"


def f2_evidence(relative):
    path = ROOT / relative
    return path if path.exists() else ARCHIVED_F2_ROOT / relative
LABELS = ("o0.5_d0_t0", "o1.5_d180_t0", "o0_t1_d0")
DT = 1 / 120
AXIAL_STIFFNESS = 40.
LATERAL_STIFFNESS = 24.


@dataclass(frozen=True)
class Trace:
    label: str
    hand: np.ndarray
    plug: np.ndarray
    wrench: np.ndarray
    depth_mm: float
    contact_s: float


def load_trace(label):
    path = f2_evidence(Path("fh_f2_r7_smoke") / label / "attempt1/vision_entry_s1/diagnostic.npz")
    with np.load(path, allow_pickle=False) as data:
        phase = data["phase_names"][data["phase"]]
        pulling = np.flatnonzero(phase == "fh_withdraw")
        ids = np.r_[pulling[0] - 1, pulling]
        assert np.all(np.diff(data["tick"][ids]) == 1) and np.isclose(data["dt_s"], DT)
        socket = data["socket_world_m_wxyz"]
        normal = Rotation.from_quat(socket[3:], scalar_first=True).as_matrix()[:, 2]
        hand = data["hand_world_m_wxyz"][ids]
        plug = data["plug_in_hand_m_wxyz"][ids]
        hand_r = Rotation.from_quat(hand[:, 3:], scalar_first=True)
        plug_r = Rotation.from_quat(plug[0, 3:], scalar_first=True)
        tip = hand[0, :3] + hand_r[0].apply(plug[0, :3] + plug_r.apply(data["plug_tip_points_m"]))
        depth = -float(((tip - socket[:3]) @ normal).max() * 1000)
        plug_world = hand[:, :3] + hand_r.apply(plug[:, :3])
        hand_mm = (hand[:, :3] - hand[0, :3]) @ normal * 1000
        plug_mm = (plug_world - plug_world[0]) @ normal * 1000
        first = np.flatnonzero(data["socket_primitive_peak_N"] > 0)[0]
        unload = np.flatnonzero(phase == "fh_unload")[-1]
        return Trace(label, hand_mm, plug_mm, data["tared_wrench"][ids], depth, (unload - first) * DT)


@dataclass(frozen=True)
class Profile:
    lateral: tuple
    lateral_growth: float
    moment: tuple
    depth_mm: float
    wedged: bool


def profile_from(trace):
    f = trace.wrench
    wedge = trace.label == LABELS[-1]
    direction = f[2:, :2].mean(axis=0)
    direction /= np.linalg.norm(direction)
    z = trace.plug if not wedge else trace.hand
    offsets = np.linalg.norm(f[1:, :2], axis=1)
    slope, start = np.polyfit(z[1:], offsets, 1)
    # Use the unload-end magnitude for the initial tip moment. The extraction
    # coupling below accounts for the first-tick moment increase in the wedge.
    moment = f[0, 3:5]
    return Profile(tuple(direction * max(start, .02)), max(0., slope), tuple(moment),
                   trace.depth_mm, wedge)


class Extraction:
    """Bingham sliding plus a high-resistance, moment-dependent breakaway state."""

    def __init__(self, profile, parameters):
        self.profile = profile
        self.viscosity, self.lateral_gain, self.moment_gain, self.wedge_viscosity, self.wedge_moment = parameters
        self.dt = DT
        self.plug = 0.
        self.wedged = profile.wedged
        self.tension = 0.
        self.force = np.array([*profile.lateral, 0.])
        self.moment = np.array([*profile.moment, 0.])

    def step(self, z, xy, turn):
        p = self.profile
        moment = np.asarray(p.moment) - 20. * turn
        if self.wedged and np.linalg.norm(moment) <= 2.5:
            self.wedged = False
        clearance = np.clip((p.depth_mm - self.plug) / .7, 0., 1.)
        base = np.asarray(p.lateral)
        direction = base / np.linalg.norm(base)
        rise = max(0., z if self.wedged else self.plug)
        growth = min(p.lateral_growth, .08) if p.wedged and not self.wedged else p.lateral_growth
        lateral = (base + direction * growth * rise - LATERAL_STIFFNESS * xy) * clearance
        trial = max(0., (z - self.plug) * AXIAL_STIFFNESS)
        if self.wedged and trial >= 3.6 + .10 * np.linalg.norm(moment):
            self.wedged = False
        viscosity = self.wedge_viscosity if self.wedged else self.viscosity
        static = .06 + self.lateral_gain * np.linalg.norm(lateral) + self.moment_gain * np.linalg.norm(moment)
        if self.wedged:
            # Restricted creep below breakaway. The wedge loses this branch
            # once the restoring tip moment has been sufficiently relieved.
            static = 0.
            moment *= 1. + self.wedge_moment * min(1., trial / .6)
        static *= clearance
        damping = viscosity * clearance / self.dt
        slip = max(0., (trial - static) / (AXIAL_STIFFNESS + damping))
        self.plug += slip
        self.tension = max(0., trial - AXIAL_STIFFNESS * slip)
        self.force = np.r_[lateral, -self.tension]
        self.moment = np.r_[moment * clearance, 0.]
        return self.force, self.moment


def fit(traces):
    profiles = [profile_from(t) for t in traces]

    def residual(parameters):
        errors = []
        for trace, profile in zip(traces, profiles):
            model = Extraction(profile, parameters)
            zeros = np.zeros(2)
            outputs = []
            for z in trace.hand[1:]:
                force, moment = model.step(z, zeros, zeros)
                outputs.append((-force[2], np.linalg.norm(moment[:2])))
            predicted = np.asarray(outputs)
            # Weight the 11 wedge ticks independently of the much longer
            # straight traces. Moment outside the wedge is a representative load.
            errors.extend((predicted[:, 0] + trace.wrench[1:, 2]) / np.sqrt(len(predicted)))
            if not profile.wedged:
                # Resolve the endpoint as well as the mean trajectory. The
                # archived cap stopped on a transient above the sustained load.
                errors.append(2. * (predicted[-1, 0] + trace.wrench[-1, 2] - .03))
            if profile.wedged:
                errors.extend((predicted[:, 1] - np.linalg.norm(trace.wrench[1:, 3:5], axis=1))
                              / np.sqrt(len(predicted)))
        return errors

    result = least_squares(residual, [.45, 3., .08, 4., .3],
                           bounds=([.05, 0., .005, .2, 0.], [2., 8., .35, 30., 2.]))
    return profiles, result.x


class WithdrawReplay:
    """Backend for the real controller's unload hold and subsequent extraction."""
    dt, substeps, period_s = DT, 1, 6 * DT

    def __init__(self, profile, parameters):
        self.model = Extraction(profile, parameters)
        self.xyz = np.array([0., 0., -profile.depth_mm])
        self.initial = self.xyz.copy()
        self.turn = np.zeros(2)
        self.steps = 0
        self.history = []

    def sim_time(self):
        return self.steps * self.dt

    def tip_est_mm(self):
        return self.xyz

    def set_phase(self, name):
        self.phase = name

    def step(self, delta, turn):
        self.xyz += delta
        self.turn += turn[:2]
        self.steps += 1
        z = self.xyz[2] - self.initial[2]
        if self.phase == "unload":
            force, moment = self.model.force, self.model.moment
        else:
            force, moment = self.model.step(z, self.xyz[:2], self.turn)
            self.history.append((z, self.model.plug, -force[2], np.linalg.norm(force[:2]),
                                 np.linalg.norm(moment[:2]), np.linalg.norm(force)))
        return [(force, moment)], None


def replay(skill_type, profile, parameters):
    backend = WithdrawReplay(profile, parameters)
    skill = skill_type(backend, None)
    outcome = skill.unload_withdraw(0.)
    return skill, backend, outcome


def reproduction(traces, profiles, parameters):
    rows = {}
    for trace, profile in zip(traces, profiles):
        with patch.multiple(r7, **R7_RESTORE) if hasattr(r7, "COMPLIANT_WITHDRAW") else nullcontext():
            skill, backend, outcome = replay(r7.VisionEntrySkill, profile, parameters)
        measured_n = np.linalg.norm(trace.wrench[1:, :3], axis=1)
        h = np.asarray(backend.history)
        matched = min(len(h), len(measured_n))
        error = h[:matched] - np.c_[trace.hand[1:], trace.plug[1:], -trace.wrench[1:, 2],
                                   np.linalg.norm(trace.wrench[1:, :2], axis=1),
                                   np.linalg.norm(trace.wrench[1:, 3:5], axis=1), measured_n][:matched]
        rows[trace.label] = dict(outcome=outcome, model_s=len(h)*DT, measured_s=len(measured_n)*DT,
                                 model_hand_mm=h[-1, 0], measured_hand_mm=trace.hand[-1],
                                 model_plug_mm=h[-1, 1], measured_plug_mm=trace.plug[-1],
                                 model_cap_n=h[-1, -1], trace_cap_n=measured_n[-1],
                                 rmse=dict(zip(("hand_mm", "plug_mm", "axial_n", "lateral_n",
                                                "moment_nmm", "resultant_n"),
                                               np.sqrt(np.mean(error**2, axis=0)).tolist())),
                                 measured_contact_s=trace.contact_s,
                                 unload=skill.calls[0].termination)
    return rows


def reproduction_pass(rows):
    for label, row in rows.items():
        wedge = label == LABELS[-1]
        if row["outcome"] != "cap" or abs(row["model_s"] - row["measured_s"]) > (.025 if wedge else .6):
            return False
        if wedge and row["model_s"] > .11:
            return False
        if not wedge and not 5. <= row["model_plug_mm"] <= 7.8:
            return False
    return True


if __name__ == "__main__":
    import json

    traces = [load_trace(label) for label in LABELS]
    profiles, parameters = fit(traces)
    rows = reproduction(traces, profiles, parameters)
    print(json.dumps(dict(parameters=parameters.tolist(), reproduction=rows,
                          passed=reproduction_pass(rows)), indent=2))
    raise SystemExit(0 if reproduction_pass(rows) else 1)
