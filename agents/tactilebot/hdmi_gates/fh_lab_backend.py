"""F0: UniVTAC isaac51 plant behind the fh_prims.HdmiBackend protocol (used by hdmi_lab --skill-insert-mode fh).

Built inside hdmi_lab.run_g2b from its closures, so this module never imports Isaac itself. The arm update
is the S1(d) one (compliant_insert.compose_arm_update about the tip estimate, damped least-squares IK, linear
joint interpolation over the 6 physics steps of one 0.05 s update); the wrench is the summed pad attachment
wrench moved to the tip estimate, hole frame, free-air tared once (identical to compliant_push).

Privileged inputs, all inherited unchanged from the S1(d) oracle stage: the hole frame orientation and top
face height (from the kinematic slot pose; vision in N0 later), ONE free-air tip measurement fixed in the
commanded EE frame, and the seated handover. Plug truth is never read by the primitives.

``truth_free=True`` (the vision_entry program) forbids every hole-truth fallback: the hole frame and the tip
estimate must come from ``frame_pose`` (vision), else construction / ``tip_est_mm`` raise ``TruthFallbackError``.
The default (F1 peck routes) keeps the ``task.hole_pose`` fallback unchanged.
"""
from __future__ import annotations

import numpy as np

if __package__:
    from . import compliant_insert as CI
else:
    import compliant_insert as CI


def rotation_log(M, t3d=None):
    """Rotation vector (rad) of a rotation matrix. Accurate near identity, where
    transforms3d.mat2axangle picks an arbitrary eigenvector axis and divides by its small z component:
    on float32 FK it returned spurious angles up to 10 deg (0.7 % of near-identity calls), which made
    the IK jump the wrist 0.01-0.07 deg in one tick (2-3 N, 50-70 N*mm pad spikes; r8e diagnosis)."""
    M = np.asarray(M, dtype=float)
    w = .5 * np.array([M[2, 1] - M[1, 2], M[0, 2] - M[2, 0], M[1, 0] - M[0, 1]])
    s, c = np.linalg.norm(w), (np.trace(M) - 1.) / 2.
    if c < -.9 and t3d is not None:  # near 180 deg the skew part vanishes; fall back
        ax, ang = t3d.axangles.mat2axangle(M)
        return np.asarray(ax) * ang
    return w * (np.arctan2(s, c) / s) if s > 1e-15 else w


class TruthFallbackError(RuntimeError):
    """A truth-free backend was asked for a quantity that only simulator truth (task.hole_pose) could supply."""


class VisionSafetyStop(RuntimeError):
    """Simulator-only abort for external plug contact during free-air motion."""


class VisionEntryGuard:
    # Free-air net pad load is the difference of two ~200 N gel squeezes; in this sim it reaches
    # p95 13.4 N / max 15.1 N with zero external contact (F2e-fix2), so it is not a contact signal.
    # Free air relies on the simulator external-contact stop (2 N); this is only a gross sanity bound.
    FREE_AIR_SANITY_N = 60.
    FREE_AIR_PHASES = {
        "observation_rise", "observation_transfer", "observation_lower", "observe_hold",
        "verification_approach", "align_above", "align_tilt_lift", "align_tilt", "approach", "pre_descent_hold",
    }

    def __init__(self, external_load_n, log):
        self.external_load_n = external_load_n
        self.log = log
        self.samples = []
        self.peak_external_n = 0.

    def check_external(self):
        """SIM-ONLY SAFETY STOP (decided 2026-11-25): reads privileged simulator contact on the plug, which a real
        cell does not have. Abort-only: it can end an episode as ``external_contact`` (a failure) but never makes or
        steers a success; 0 triggers in 54 F2 episodes (r7, r8c/d, r8e). Not replaced by a pad-load guard because
        free-air pad load is not a contact signal here (see the class comment; ~1 N per mm/s velocity lag).
        Real hardware: replace with a wrist F/T free-air contact guard (f4_schedule.md)."""
        load_n = self.external_load_n()
        self.peak_external_n = max(self.peak_external_n, load_n)
        if not np.isfinite(load_n) or load_n > 2.:
            raise VisionSafetyStop(f"external plug contact {load_n:.3f} N (limit 2 N)")
        return load_n

    def check(self, phase, load_n, pad_squeeze_n, contact_cap_n):
        if phase.removeprefix("fh_") in self.FREE_AIR_PHASES:
            # Record the pad load even if the simulator interlock aborts this tick.
            self.samples.append((load_n, *pad_squeeze_n))
            self.check_external()
            if not np.isfinite(load_n) or load_n > self.FREE_AIR_SANITY_N:
                return "free_air_cap"
        elif not np.isfinite(load_n) or load_n >= contact_cap_n:
            return "cap"
        return None

    def finish(self, phase):
        if not self.samples:
            return None
        net, left, right = np.percentile(self.samples, [50, 95, 100], axis=0).T.tolist()
        self.log(dict(phase=phase, ticks=len(self.samples), net_load_n=net,
                      left_squeeze_n=left, right_squeeze_n=right,
                      peak_external_n=self.peak_external_n))
        self.samples.clear()
        self.peak_external_n = 0.
        return net[1]


class LabBackend:
    substeps = 6
    vision_guard = None
    diagnostics = None
    marker_tick = None
    capture_settle_enabled = False
    # Strict mode: never fall back to task.hole_pose (simulator truth). Opt-in; F1 keeps the fallback.
    truth_free = False

    def __init__(self, *, task, robot, dt, top, normal, cap_n, commanded_ee_pose, jacobian, tip, force,
                 from_command, seated, zero_steps=12, frame_pose=None, settle_steps=0, diagnostics=None,
                 truth_free=False, marker_tick=None):
        self.truth_free = bool(truth_free)
        if self.truth_free and frame_pose is None:
            raise TruthFallbackError("truth_free LabBackend needs a perceived frame_pose; "
                                     "refusing the task.hole_pose (simulator truth) hole frame")
        import torch
        import transforms3d as t3d
        self._torch, self._t3d = torch, t3d
        self.task, self.robot, self.dt, self.top, self.cap_n = task, robot, float(dt), float(top), float(cap_n)
        self.period_s = self.dt * self.substeps
        self._fk, self._jac, self._force, self._seated = commanded_ee_pose, jacobian, force, seated
        self.frame_pose = frame_pose
        self.diagnostics = diagnostics
        self.marker_tick = marker_tick
        H = np.asarray((task.hole_pose if frame_pose is None else frame_pose).R, dtype=float)
        if np.dot(H[:, 2], normal) < 0:
            H = H @ np.diag([1., -1., -1.])  # hole z = out of the hole
        self.H = H
        self.Rb, self.pb = np.asarray(robot.root_pose.R, dtype=float), np.asarray(robot.root_pose.p, dtype=float)
        task._update_render()
        q0 = task._q_cmd if from_command and hasattr(task, "_q_cmd") else robot.robot.data.joint_pos[0, robot._arm_ids]
        self.q = q0.detach().clone()
        ee = commanded_ee_pose(self.q)
        self.p, self.R = np.asarray(ee.p, dtype=float), np.asarray(ee.R, dtype=float)
        tp, _ = tip()
        self.tip_in_ee = self.R.T @ (self.Rb.T @ (np.asarray(tp) - self.pb) - self.p)
        self.t0 = float(task.step_count) * self.dt
        self.start_xy = np.zeros(2)
        self.start_xy = self.tip_est_mm()[:2].copy()
        self.rezero_bias(zero_steps, settle_steps=settle_steps)
        self.phase = "fh"

    def rezero_bias(self, steps=12, *, settle_steps=0):
        """Hold the current command in free air and average the settled wrench."""
        samples = []
        for tick in range(settle_steps + steps):
            settling = tick < settle_steps
            guard = self.vision_guard
            self.task.phase = self.phase if guard is not None else ("fh_grasp_settle" if settling else "fh_zero")
            self.robot.set_arm(self.q, self._torch.zeros_like(self.q), force=False)
            self.task._step(False)
            if self.marker_tick is not None:
                self.marker_tick(self.task.step_count, self.task.phase)
            if guard is not None or not settling:
                raw = self._sensed_raw()
            if self.diagnostics is not None:
                self.diagnostics.capture(self, self.q)
            if guard is not None:
                flag = guard.check(self.phase, np.linalg.norm(raw[0] - self.bias[0]),
                                   self.pad_squeeze_n, self.cap_n)
                if flag is not None:
                    return flag
            if not settling:
                samples.append(raw)
        force, moment = np.mean(samples, axis=0)
        self.bias = (force, moment)

    # ---- geometry -----------------------------------------------------------------------------------
    def _tip_world(self, p=None, R=None):
        p = self.p if p is None else p
        R = self.R if R is None else R
        return self.pb + self.Rb @ (np.asarray(p) + np.asarray(R) @ self.tip_in_ee)

    def tip_est_mm(self):
        tw = self._tip_world()
        if self.frame_pose is not None:
            return self.H.T @ (tw - np.asarray(self.frame_pose.p, dtype=float)) * 1000.
        if self.truth_free:
            raise TruthFallbackError("truth_free LabBackend: tip_est_mm has no frame_pose; refusing the "
                                     "task.hole_pose (simulator truth) fallback")
        rel = self.H.T @ (tw - np.asarray(self.task.hole_pose.p, dtype=float)) * 1000.
        return np.r_[rel[:2] - self.start_xy, (tw[2] - self.top) * 1000.]

    plug_axis_in_ee = None

    def plug_axis_estimate(self):
        """Unit outward plug axis from accepted RGB-D registration and commanded FK."""
        if self.plug_axis_in_ee is None:
            return None
        axis = self.H.T @ self.Rb @ self.R @ self.plug_axis_in_ee
        return axis / np.linalg.norm(axis)

    def _measured_ee(self):
        q = self.robot.robot.data.joint_pos[0, self.robot._arm_ids]
        return self._fk(q)

    def capture_settle_sample(self):
        ee = self._measured_ee()
        return ee.p, ee.R, self.capture_pad_wrench

    def measured_plug_axis_estimate(self):
        """Carry the installed RGB-D plug axis through measured-joint FK."""
        if self.plug_axis_in_ee is None:
            return None
        return self.H.T @ self.Rb @ self._measured_ee().R @ self.plug_axis_in_ee

    def realized_tip_est_mm(self):
        """Apply the fixed RGB-D tip offset to measured-joint FK."""
        ee = self._measured_ee()
        tip = self._tip_world(ee.p, ee.R)
        return self.H.T @ (tip - self.frame_pose.p) * 1000.

    def _sensed_raw(self):
        fs, ts, os_ = [], [], []
        for side in ("left", "right"):
            sensor = self.task._tactile_manager.tactiles[f"{side}_tactile"]
            f, t = sensor.get_attachment_wrench()
            fs.append(np.asarray(f, dtype=float))
            ts.append(np.asarray(t, dtype=float))
            os_.append(np.asarray(sensor.get_attach_pose().p, dtype=float))
        if self.vision_guard is not None:
            self.pad_squeeze_n = np.linalg.norm(fs, axis=1)
        if self.capture_settle_enabled:
            self.capture_pad_wrench = np.column_stack((fs, ts))
        return CI.wrench_at_tip(fs, ts, os_, self._tip_world(), self.H, None)

    def _sensed(self):
        f, m = self._sensed_raw()
        return f - self.bias[0], m - self.bias[1]

    def bias_info(self):
        return {"bias_f_N": self.bias[0].tolist(), "bias_m_Nmm": self.bias[1].tolist()}

    # ---- protocol -----------------------------------------------------------------------------------
    def set_phase(self, name):
        if self.vision_guard is not None and self.phase != f"fh_{name}":
            self.vision_guard.finish(self.phase)
        self.phase = f"fh_{name}"

    def sim_time(self):
        return float(self.task.step_count) * self.dt - self.t0

    def seated(self):
        return bool(self._seated())

    def _ik(self, q, p1, R1, iters=2):
        torch, t3d = self._torch, self._t3d
        for _ in range(iters):
            J, p, R = self._jac(q)
            e = np.r_[p1 - p, rotation_log(R1 @ R.T, t3d)]
            q = q + torch.as_tensor(J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), e), device=q.device, dtype=q.dtype)
        return q

    def motion_target(self, d_pos_mm, d_rotvec_deg):
        d_pos = self.Rb.T @ (self.H @ (d_pos_mm / 1000.))
        d_rvb = self.Rb.T @ (self.H @ d_rotvec_deg)
        return CI.compose_arm_update(self.p, self.R, self.tip_in_ee, d_rvb, d_pos)

    def remaining_motion(self, target):
        p, R = target
        delta = self.H.T @ (self._tip_world(p, R) - self._tip_world()) * 1000.
        axis, angle = self._t3d.axangles.mat2axangle(R @ self.R.T)
        turn = self.H.T @ self.Rb @ axis * np.rad2deg(angle)
        return delta, turn

    def step(self, d_pos_mm, d_rotvec_deg):
        torch = self._torch
        d_pos_mm, d_rv = np.asarray(d_pos_mm, dtype=float), np.asarray(d_rotvec_deg, dtype=float)
        moving = bool(np.any(d_pos_mm) or np.any(d_rv))
        if moving:
            p1, R1 = self.motion_target(d_pos_mm, d_rv)
            q1 = self._ik(self.q, p1, R1)
        else:
            p1, R1, q1 = self.p, self.R, self.q
        self.task.phase = self.phase
        out = []
        for j in range(1, self.substeps + 1):
            if not self.task.plan_success:
                raise RuntimeError("fh: task failed during a primitive")
            qj = self.q + (q1 - self.q) * (j / self.substeps) if moving else self.q
            self.robot.set_arm(qj, torch.zeros_like(qj), force=False)
            self.task._q_cmd = qj
            self.task._step(False)
            if self.marker_tick is not None:
                self.marker_tick(self.task.step_count, self.phase)
            out.append(self._sensed())
            if self.diagnostics is not None:
                self.diagnostics.capture(self, qj, sensed=out[-1])
            if self.vision_guard is not None:
                try:
                    flag = self.vision_guard.check(self.phase, np.linalg.norm(out[-1][0]),
                                                   self.pad_squeeze_n, self.cap_n)
                except VisionSafetyStop:
                    self._commit(qj)
                    raise
            else:
                load_n = np.linalg.norm(out[-1][0]) if self.frame_pose is not None else self._force()[1]
                flag = "cap" if load_n >= self.cap_n else None
            if flag is not None:
                self.robot.set_arm(qj, torch.zeros_like(qj), force=False)
                self._commit(qj)
                return out, flag
            if self.seated():
                self._commit(qj)
                return out, "seated"
        self.q, self.p, self.R = q1, np.asarray(p1, dtype=float), np.asarray(R1, dtype=float)
        return out, None

    def _commit(self, q):
        self.q = q.detach().clone()
        ee = self._fk(self.q)
        self.p, self.R = np.asarray(ee.p, dtype=float), np.asarray(ee.R, dtype=float)

    # ---- pre-contact checkpoint ------------------------------------------------------------------
    STATE_FIELDS = ("p", "R", "tip_in_ee", "H", "t0", "start_xy", "bias", "phase", "cap_n", "substeps",
                    "pad_squeeze_n")

    def export_state(self):
        """Picklable controller-side state (numpy only). ``frame_pose`` is stored as position + wxyz."""
        state = {key: getattr(self, key) for key in self.STATE_FIELDS if hasattr(self, key)}
        state = {key: (tuple(np.array(v, copy=True) for v in value) if key == "bias"
                       else np.array(value, copy=True) if isinstance(value, np.ndarray) else value)
                 for key, value in state.items()}
        state["q"] = self.q.detach().cpu().numpy().copy()
        if self.frame_pose is not None:
            state["frame_pose"] = (np.asarray(self.frame_pose.p, dtype=float).copy(),
                                   np.asarray(self.frame_pose.q, dtype=float).copy())
        return state

    def restore_state(self, state, pose_type):
        """Inverse of ``export_state``. ``pose_type`` builds the frame pose from (p, wxyz)."""
        torch = self._torch
        for key in self.STATE_FIELDS:
            if key in state:
                value = state[key]
                setattr(self, key, tuple(np.array(v, copy=True) for v in value) if key == "bias"
                        else np.array(value, copy=True) if isinstance(value, np.ndarray) else value)
        self.q = torch.as_tensor(state["q"], dtype=self.q.dtype, device=self.q.device)
        if "frame_pose" in state:
            self.frame_pose = pose_type(*state["frame_pose"])
