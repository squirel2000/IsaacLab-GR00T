"""L3: an LLM repairs a failed hybrid episode.

The hybrid (runner.run_hybrid) runs at 0 tokens. Only when it fails does the agent get a cell loop with a few
coarse tools: the same skill-to-approach / VLA segments the hybrid uses, plus re-estimating the mug, releasing,
nudging a handoff point and re-running the pour. It cannot see simulator poses: the mug estimate carries the same
per-seed perception error the skills got (--pose_error_mm), and check() reports only what a real robot could
judge from its sensors (heights, tilts, the env's success terms).
"""

import functools
from pathlib import Path

import numpy as np

from openarm_agent.llm.agent_runner import extract_code, guard_cell, run_cell
from openarm_agent.runtime.errors import BudgetExceeded, NotExecuted, PerceptionFailed
from openarm_agent.runtime.results import api_call
REPAIR_API = ("check", "show", "estimate", "release", "to_pick_approach", "vla_pick", "to_place_approach",
              "vla_place", "skill_pick", "skill_place", "shake_check", "pour")
# Smoke seed 18 (2026-11-13): the agent re-ran vla_pick four times on a mug the policy had pushed onto the mat
# (83k tokens). Each grasp/place tool is limited to two calls per repair.
MAX_TOOL_CALLS = 2
GRASP = "mug_grasp"
HANDOFF_LIFT_M = 0.02
UPRIGHT_MAX_TILT_DEG = 30.0
MAX_NUDGE_M = 0.03
PLACE_RETRY_M = 0.008
PICK_LIFT_M = 0.03
PROPRIO_TAKEUP_M = 0.01  # fixed grip take-up allowance; no object-state feedback
RELEASE_LIFT_M = 0.03  # clear of the mug rim; was 0.05 (P4), plus the harness's own 0.08 before perceiving


def handoff_lifted(check: dict) -> bool:
    return check["mug_dz_m"] >= HANDOFF_LIFT_M and check["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG


class RepairTools:
    """What the repair agent may call. Every tool returns status() afterwards, so one cell = one decision."""

    def __init__(self, api, subtasks: dict, pose_offsets, handoff_offsets, segment_steps: int,
                 object_poses: dict | None, perceive=None, grasp_residual=None, place_mode="open",
                 mug_prompt_fallback=False, clear_view_v2=False, proprio_lift=False, reach_guard=False,
                 clearance_geometry=None, verifier_log=None, calib_pick_offset=None, deploy_verifiers=False,
                 pour_poses=None):
        if place_mode not in ("open", "measure", "vla"):
            raise ValueError("place_mode must be open, measure or vla")
        if calib_pick_offset is not None and verifier_log is None:
            raise ValueError("calib_pick_offset requires verifier_log")
        self.deploy_verifiers = deploy_verifiers
        self._lift_completed = False
        self._deploy_capture = {}
        self._poured = False
        if deploy_verifiers:
            api.deploy_verifiers = True
            if perceive is None or not object_poses or any(object_poses.get(k) is None for k in ("mug", "mat")):
                raise _MissingResetPose("deploy_verifiers requires perceived reset mug and mat poses")
        self._verifier_log = verifier_log
        self._calib_pick_offset = calib_pick_offset
        self.place_mode = place_mode
        self.mug_prompt_fallback = mug_prompt_fallback
        self.clear_view_v2 = clear_view_v2
        self.proprio_lift = proprio_lift
        self.reach_guard = reach_guard
        self._reach_seed = None
        if reach_guard:
            from openarm_agent.recovery.r3_fixes import arm_seed
            self._reach_seed = arm_seed(api)
            self._reach_seed_pos = np.asarray(api.hand_pose('left')['measured_pos'], float).copy()
        self._clearance_geometry = clearance_geometry
        self.fix_events = []
        self._held_residual = grasp_residual
        self.place_feedback = []
        self._api = api
        self._pick, self._place, *self._retract = subtasks["PICK_AND_PLACE_MUG"]
        self._pour = subtasks["POUR_BOTTLE"]
        self._pour_poses = pour_poses
        self._pose_offsets = pose_offsets
        self._handoff_offsets = handoff_offsets
        self._steps = segment_steps
        data = {} if deploy_verifiers else api._obs_data()
        # P3.4: estimate = true pose + this seed's fixed offset (zero without --pose_error_mm).
        # Phase 4: perceive() -> {"mug": pose|None, "mat": pose|None, "_err": ...} from ZED 2i + SAM3 (live_perception).
        self._perceive = perceive
        # R3: rl_grasp.deploy.ResidualGrasp; skill_pick then plays the pick skill plus the learned residual.
        self._grasp_residual = grasp_residual
        self._residual_held = False  # the mug in hand was picked by the residual (place compensation applies)
        self._error = {name: (np.asarray(object_poses[name]["pos"], float) - np.asarray(data[f"{name}_pos"], float))
                       if object_poses and not deploy_verifiers else np.zeros(3) for name in ("mug", "mat")}
        self._est = {name: (dict(object_poses[name]) if object_poses and object_poses.get(name) else self._estimate(name, data))
                     for name in ("mug", "mat")}
        self._reference_mat_xy = np.asarray(self._est["mat"]["pos"][:2], float).copy()
        self._holding = False if deploy_verifiers else bool(api.poses.get("left_grasp_active"))
        self._released = False
        self.used = []
        self.trace = []  # (tool, kwargs) of every call, for distilling a recovery skill
        self.perception_err = []

    def _verifier(self, gate, stage, capture=False):
        if self.deploy_verifiers:
            self._deploy_gate(gate, stage)
        if self._verifier_log is not None:
            self._verifier_log.gate(self, gate, stage, capture=capture)

    def _deploy_state(self):
        from openarm_agent.verify.deploy_verifiers import status
        robot = self._api.backend.env.scene['robot']
        i = list(robot.joint_names).index('L_thumb_cmc_pitch')
        gap = float(robot.data.joint_pos_target[0, i].detach().cpu().numpy() -
                    robot.data.joint_pos[0, i].detach().cpu().numpy())
        active = bool(self._api.poses.get('left_grasp_active'))
        inputs = dict(mug_xy=self._deploy_capture.get('xy'), reference_mat_xy=self._reference_mat_xy,
                      circle_fraction=self._deploy_capture.get('circle_inlier_fraction'),
                      grasp_active=active, gap=gap, lift_completed=self._lift_completed)
        return status(**inputs), inputs

    def _deploy_gate(self, gate, stage):
        from openarm_agent.verify.calibration import deploy_diagnostic
        state, inputs = self._deploy_state()
        self._holding = state['holding_est']
        deploy_diagnostic(self._api, gate, stage, state, inputs)

    # ------------------------------------------------------------------ helpers
    def _estimate(self, name, data=None):
        data = data or self._api._obs_data()
        return {"pos": np.asarray(data[f"{name}_pos"], float) + self._error[name],
                "quat": np.asarray(data[f"{name}_quat"], float)}

    def _shifted(self, name, d):
        nudge = np.clip(np.asarray(d, float), -MAX_NUDGE_M, MAX_NUDGE_M)
        poses = {k: dict(v) for k, v in self._est.items()}
        poses[name]["pos"] = poses[name]["pos"] + nudge
        return poses

    def _count(self, name):
        if self.used.count(name) >= MAX_TOOL_CALLS:
            raise BudgetExceeded(f"{name} already used {MAX_TOOL_CALLS} times in this repair: try another tool or GIVE_UP")

    def _done(self, name, extra=None):
        self.used.append(name)
        return {**(extra or {}), **self.check()}

    def call(self, name: str, **kwargs) -> dict:
        """Run one tool by name and record it with its arguments (the agent's view and recovery skills use this)."""
        if name not in REPAIR_API:
            raise KeyError(f"unknown tool {name!r}")
        self.trace.append([name, dict(kwargs)])
        debug = getattr(self._api.backend, "debug_pick_trace", None)
        if debug is not None:
            debug.mark(name, active=True)
        try:
            return getattr(self, name)(**kwargs)
        finally:
            if debug is not None:
                debug.mark(name + ":end", active=True)
                debug.active = False

    # ------------------------------------------------------------------ tools
    @api_call("state", "free")
    def check(self) -> dict:
        """Task state: env success terms, mug/bottle height change (cm) and tilt (deg), whether the hand holds."""
        if self.deploy_verifiers:
            self._verifier("G6", "check")
            return self._deploy_state()[0]
        self._verifier("G6", "check")
        c = self._api.check_quiet()
        return {"mug_placed": c["subtask"]["mug_placed"], "task_done": bool(c.get("task_done")),
                "mug_dz_cm": round(100 * c["mug_dz_m"], 1), "mug_tilt_deg": round(c["mug_tilt_deg"], 1),
                "bottle_dz_cm": round(100 * c["bottle_dz_m"], 1), "bottle_tilt_deg": round(c["bottle_tilt_deg"], 1),
                "holding_mug": self._holding}

    @api_call("perception", "free")
    def show(self, camera: str = "head") -> str:
        """Image path of 'head' or 'wrist_L' (attached to your next message)."""
        if camera not in ("head", "wrist_L"):
            raise ValueError("camera must be 'head' or 'wrist_L'")
        self.used.append("show")
        return self._api.show(camera)["path"]

    @api_call("perception", "free")
    def estimate(self) -> dict:
        """Re-estimate the mug and mat from the cameras (after the mug moved). Returns the estimated xy (m)."""
        if self._perceive is not None:
            missed = [] if self._perceive_mug() else ["mug"]
            extra = {"not_found": missed} if missed else {}
        else:
            self._est = {name: self._estimate(name) for name in ("mug", "mat")}
            extra = {}
        return self._done("estimate", {**extra, **{f"{name}_xy_m": [round(float(v), 4) for v in self._est[name]["pos"][:2]]
                                                   for name in ("mug", "mat")}})

    def _perceive_mug(self):
        found = self._perceive()
        self.perception_err.append(found.get("_diag") if self.deploy_verifiers else found.get("_err"))
        if self.deploy_verifiers:
            self._deploy_capture = found.get("_deploy", {}).get("mug", {})
        self._last_xy = (found.get("_xy") or {}).get("mug")
        # Keep the static mat's reset estimate: a mug standing on it hides part of it.
        if found.get("mug") is None:
            return False
        self._est["mug"] = found["mug"]
        return True

    @api_call("motion", "steps")
    def release(self, lift_m: float = RELEASE_LIFT_M, back_m: float = 0.0) -> dict:
        """Open the left hand, raise it by lift_m (<= 0.10 m) and move it back toward the robot's left by back_m
        (<= 0.10 m). A hand that is already open and empty stays where it is (P4b: stacked releases lifted the
        hand 8 + 5 cm before every re-pick; skill_pick approaches from wherever the hand is)."""
        api = self._api
        if self._released and not self._holding:
            return self._done("release", {"note": "hand already open"})
        api.set_grasp_state("left", None)
        api.set_fingers("left", "open")
        pose = api.hand_pose("left")
        back = float(np.clip(back_m, 0.0, 0.10)) * np.array([-1.0, 1.0, 0.0]) / np.sqrt(2.0)
        target = np.asarray(pose["measured_pos"], float) + back + [0.0, 0.0, float(np.clip(lift_m, 0.0, 0.10))]
        api.move_hand("left", {"pos": target, "quat": pose["measured_quat"]})
        self._holding = False
        self._released = True
        return self._done("release")

    @api_call("motion", "steps")
    def to_pick_approach(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> dict:
        """Skill moves the open hand to the pick approach above the estimated mug, nudged by (dx, dy, dz) m (|d| <= 0.03)."""
        poses = self._shifted("mug", [dx, dy, dz])
        r = self._api.run_skill_to_approach(self._pick, continuation=True, pose_offsets=self._handoff_offsets,
                                            object_poses=poses)
        return self._done("to_pick_approach", {"reach_err_mm": round(1000 * r.get("pos_err_m", 0.0), 1)})

    @api_call("policy", "steps")
    def vla_pick(self, steps: int | None = None) -> dict:
        """VLA grasps and lifts the mug (stops when lifted 2 cm upright, or placed). steps <= 600."""
        self._count("vla_pick")
        self._released = False
        self._residual_held = False
        api = self._api
        placed = lambda b: bool(b.subtask_terms()["mug_placed"])  # noqa: E731
        r = api.vla_act(int(min(steps or self._steps, 600)), until=lambda b: placed(b) or handoff_lifted(api.check_quiet()))
        if handoff_lifted(api.check_quiet()):
            api.set_grasp_state("left", GRASP)
            self._holding = True
        return self._done("vla_pick", {"vla_steps": r["steps"], "stopped": r["stopped"]})

    @api_call("motion", "steps")
    def to_place_approach(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> dict:
        """Skill carries the held mug to the place approach above the estimated mat, nudged by (dx, dy, dz) m."""
        if not self._holding:
            raise NotExecuted("not holding the mug: vla_pick first")
        poses = self._shifted("mat", [dx, dy, dz])
        r = self._api.run_skill_to_approach(self._place, continuation=True, pose_offsets=self._handoff_offsets,
                                            object_poses=poses)
        return self._done("to_place_approach", {"reach_err_mm": round(1000 * r.get("pos_err_m", 0.0), 1)})

    @api_call("policy", "steps")
    def vla_place(self, steps: int | None = None) -> dict:
        """VLA lowers and releases the mug on the mat (stops when mug_placed). steps <= 600."""
        self._count("vla_place")
        return self._done("vla_place", self._vla_place(steps))

    def _vla_place(self, steps=None):
        self._released = False
        api = self._api
        r = api.vla_act(int(min(steps or self._steps, 600)), until=lambda b: bool(b.subtask_terms()["mug_placed"]))
        return {"vla_steps": r["steps"], "stopped": r["stopped"]}

    @api_call("motion", "steps")
    def skill_pick(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> dict:
        """Scripted skill grasps and lifts the mug at its estimated pose, nudged by (dx, dy, dz) m. No VLA."""
        self._count("skill_pick")
        self._pick_mug([dx, dy, dz])
        return self._done("skill_pick")

    def _pick_mug(self, shift):
        if self._verifier_log is not None:
            self._verifier_log.capture("pre_pick")
        if self.deploy_verifiers:
            self._lift_completed = False
            self._verifier("G1", "pre_pick")
        else:
            self._dz0 = self._api.check_quiet()["mug_dz_m"]  # mug height before the pick (0.8 cm when on the mat)
        api = self._api
        if not self._released:  # a failed grasp leaves the fingers closed on nothing: open them in place
            api.set_grasp_state("left", None)
            api.set_fingers("left", "open")
        self._released = False
        poses = self._shifted("mug", shift)
        if self._calib_pick_offset is not None:
            poses["mug"]["pos"] = np.asarray(poses["mug"]["pos"]).copy()
            poses["mug"]["pos"][:2] += self._calib_pick_offset
        self._residual_held = self._grasp_residual is not None
        if self.proprio_lift or self.reach_guard or self.deploy_verifiers:
            from openarm_agent.recovery import r3_fixes as r3_fixes
            from openarm_agent.recovery.r3_fixes import PickMonitor, ReachBlocked, rotated_grasp, restore_arm_seed
            runner = self._grasp_residual
            for attempt in range(2):
                monitor = PickMonitor(api, guard=self.reach_guard, events=self.fix_events)
                if self._verifier_log is not None:
                    self._calib_monitor = monitor
                try:
                    if runner is not None:
                        runner.run(api, self._pick, poses['mug'], pose_offsets=self._handoff_offsets,
                                   pick_monitor=monitor)
                    else:
                        api.run_skills([self._pick], continuation=True, pose_offsets=self._handoff_offsets,
                                       object_poses=poses, pick_monitor=monitor)
                    self._residual_held = runner is not None
                    self._held_residual = runner
                    if self.proprio_lift or self.deploy_verifiers:
                        try:
                            monitor.finish_lift(PICK_LIFT_M + PROPRIO_TAKEUP_M)
                        except RuntimeError:
                            if self.deploy_verifiers:
                                self._verifier("G1", "lift_failed")
                            raise
                        self._lift_completed = True
                    break
                except ReachBlocked:
                    api.set_grasp_state('left', None)
                    api.set_fingers('left', 'open')
                    self.fix_events.append(r3_fixes.safe_backoff(api, self._reach_seed_pos))
                    if attempt:
                        self._holding = False
                        raise ReachBlocked('reach_guard: both pick approaches rejected')
                    self.fix_events.append(restore_arm_seed(api, self._reach_seed))
                    poses['mug'] = rotated_grasp(poses['mug'])
                    self.fix_events.append({'event': 'reach_retry', 'variant': 'measured_joint_seed_yaw_plus30', 'yaw_deg': 30.})
        elif self._grasp_residual is not None:
            self._grasp_residual.run(api, self._pick, poses["mug"], pose_offsets=self._handoff_offsets)
        else:
            api.run_skills([self._pick], continuation=True, pose_offsets=self._handoff_offsets, object_poses=poses)
        # The skill's leave move is DR-randomized (+-3 cm in z): P4.2 verify of recover.mug_near_mat.v1 had 7/16
        # grasps that held the mug but rose only 1.1-1.9 cm, below the 2 cm "holding" check. Finish the lift.
        if self.deploy_verifiers:
            self._verifier("G1", "post_lift")
            if not self._holding:
                api.set_grasp_state("left", None)
            return
        c = api.check_quiet()
        if not self.proprio_lift and 0.003 <= c["mug_dz_m"] - self._dz0 < PICK_LIFT_M and c["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG:
            pose = api.hand_pose("left")
            rise = PICK_LIFT_M - (c["mug_dz_m"] - self._dz0)
            api.move_hand("left", {"pos": np.asarray(pose["measured_pos"], float) + [0.0, 0.0, rise],
                                   "quat": pose["measured_quat"]})
        self._verifier("G1", "post_lift", capture=True)
        self._holding = api.check_quiet()["mug_dz_m"] - self._dz0 >= HANDOFF_LIFT_M and \
            api.check_quiet()["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG
        if not self._holding:
            self._api.set_grasp_state("left", None)

    @api_call("motion", "steps")
    def skill_place(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> dict:
        """Place at the estimated mat plus (dx, dy, dz) m, using the configured placement mode."""
        self._verifier("G1", "before_skill_place")
        if not self._holding:
            raise NotExecuted("not holding the mug: vla_pick or skill_pick first")
        self._count("skill_place")
        shift = np.asarray([dx, dy, dz], float)
        if self.place_mode == "vla":
            api = self._api
            if api.vla is None:
                raise RuntimeError("place_mode='vla' requires a VLA policy attached to the API")
            api.run_skill_to_approach(self._place, continuation=True, pose_offsets=self._handoff_offsets,
                                      object_poses=self._place_poses(shift))
            extra = self._vla_place()
            api.set_grasp_state("left", None)
            api.set_fingers("left", "open")
            self._holding = False
            return self._done("skill_place", extra)
        self._open_place(shift)
        if self.place_mode == "measure":
            feedback = {"initial_err_mm": None, "retried": False, "final_err_mm": None}
            err = self._place_error()
            if err is not None:
                feedback["initial_err_mm"] = feedback["final_err_mm"] = (1000 * err).tolist()
                c = None if self.deploy_verifiers else self._api.check_quiet()
                self._verifier("G2", "measure_retry")
                # Retry only a mug that is not placed yet: re-picking a placed one risks a success.
                from openarm_agent.verify.deploy_verifiers import retry
                should_retry = retry(self._deploy_state()[0]) if self.deploy_verifiers else (
                    np.linalg.norm(err) > PLACE_RETRY_M and not c["subtask"]["mug_placed"]
                    and c["mug_tilt_deg"] <= UPRIGHT_MAX_TILT_DEG)
                if should_retry:
                    feedback["retried"] = True
                    self._pick_mug([0.0, 0.0, 0.0])
                    self._verifier("G1", "before_retry_place")
                    if self._holding:
                        self._open_place(shift - np.r_[err, 0.0])
                    err = self._place_error()
                    feedback["final_err_mm"] = (1000 * err).tolist() if err is not None else None
            self.place_feedback.append(feedback)
            return self._done("skill_place", feedback)
        return self._done("skill_place")

    def _place_error(self):
        """Perceived xy error, or None if feedback is unavailable or the mug is tipped."""
        self._verifier("G3", "place_upright", capture=True)
        if self._perceive is None or (not self.deploy_verifiers and self._api.check_quiet()["mug_tilt_deg"] > UPRIGHT_MAX_TILT_DEG):
            return None
        self._verifier("G4", "before_clearance")
        if not self._holding:
            self._clear_view()
        # Position only: a mug set down with its handle turned away has no full pose (R3-E smoke, 2/2), but its
        # centre is enough to correct the place.
        if not self._perceive_mug() and self._last_xy is None:
            self._verifier("G4", "before_extra_capture")
            if not self.clear_view_v2 or self._holding:
                return None
            self._clear_view(extra=True)
            self.fix_events.append({'event': 'clear_view_extra_capture'})
            if not self._perceive_mug() and self._last_xy is None:
                return None
        # Use exactly the accepted feedback capture after clearance, without another capture.
        self._verifier("G3", "G3-post")
        if self.deploy_verifiers and self._deploy_state()[0]["upright_est"] is not True:
            # A hand still at the mug's edge breaks the circle fit of an upright mug (M1-3 eval 3598 R2: 0.44,
            # inside the tipped range): retreat further and look once more before treating it as tipped.
            if not self.clear_view_v2 or self._holding:
                return None
            self._park_view()
            self.fix_events.append({'event': 'clear_view_extra_capture', 'reason': 'upright_unconfirmed'})
            self._perceive_mug()
            self._verifier("G3", "G3-post-extra")
            if self._deploy_state()[0]["upright_est"] is not True:
                return None
        xy = self._last_xy if self._last_xy is not None else self._est["mug"]["pos"]
        # A retry re-picks at the estimate: move it to the seen centre (orientation kept when the pose is missing).
        self._est["mug"] = {**self._est["mug"], "pos": np.r_[np.asarray(xy, float)[:2], np.asarray(self._est["mug"]["pos"], float)[2]]}
        return np.asarray(xy, float)[:2] - np.asarray(self._est["mat"]["pos"], float)[:2]

    def _park_view(self):
        """Second look for an unconfirmed upright: back to above the pre-approach hand position, where the reset
        estimate saw the mug. M1-4 fresh 3674 R2: after the 4 cm extra step the forearm still covered the mug
        (circle fraction 0.49, then 0.55). Falls back to the extra step without a recorded seed."""
        if getattr(self, '_reach_seed_pos', None) is None:
            return self._clear_view(extra=True)
        from openarm_agent.recovery.r3_fixes import safe_backoff
        self.fix_events.append(safe_backoff(self._api, self._reach_seed_pos))
        # safe_backoff stops 10 cm above the seed; drop to the seed itself so the raised arm is not in the view.
        self._api.move_hand('left', {'pos': self._reach_seed_pos, 'quat': self._api.hand_pose('left')['measured_quat']})

    def _clear_view(self, extra=False):
        """Open hand up 3 cm and 8 cm back, as the harness does before estimating: right after the place skill the
        hand still covers the mug in the head camera (R3-E smoke 2026-11-18: SAM3 found no mug, 2/2)."""
        api = self._api
        pose = api.hand_pose("left")
        if self.clear_view_v2 and self._clearance_geometry is not None:
            from openarm_agent.recovery.r3_fixes import clearance_target
            try:
                camera, mug = self._clearance_geometry()
                target = clearance_target(pose['measured_pos'], camera, mug, extra)
                result = api.move_hand('left', {'pos': target, 'quat': pose['measured_quat']})
                error = float(np.linalg.norm(np.asarray(api.hand_pose('left')['measured_pos']) - target))
                event = {'event': 'clear_view_v2', 'extra': extra, 'target': target.tolist(),
                         'pos_err_mm': error * 1000, 'fallback_old': error > .010}
                self.fix_events.append(event)
                api.log.call('clear_view_v2', {}, event, 0)
                if error <= .010:
                    return
                achieved = api.hand_pose('left')
                api.poses.update(left_eef_pos=np.asarray(achieved['measured_pos']).copy(),
                                 left_eef_quat=np.asarray(achieved['measured_quat']).copy())
            except ValueError as exc:
                self.fix_events.append({'event': 'clear_view_v2', 'fallback_old': True, 'reason': str(exc)})
        back = 0.08 * np.array([-1.0, 1.0, 0.0]) / np.sqrt(2.0)
        api.move_hand("left", {"pos": np.asarray(pose["measured_pos"], float) + back + [0.0, 0.0, RELEASE_LIFT_M],
                               "quat": pose["measured_quat"]})

    def _place_poses(self, shift):
        poses = self._shifted("mat", shift)
        shift = self._place_compensation()
        if shift is not None:
            poses["mat"]["pos"] = np.asarray(poses["mat"]["pos"], float) - shift
        return poses

    def _open_place(self, shift):
        poses = self._place_poses(shift)
        self._api.run_skills([self._place], continuation=True, pose_offsets=self._handoff_offsets, object_poses=poses)
        self._holding = bool(self._api.poses.get("left_grasp_active"))

    def _place_compensation(self):
        """R3: world offset of the mug from where the place skill expects it, for a residual grasp.

        The place skill is open loop and assumes the base grasp's mug-in-hand pose. A residual grasp holds the
        mug at a consistent other pose (ResidualGrasp.in_hand_offset_m, EEF frame); rotating it by the measured
        hand orientation and moving the place target back by it lands the mug where the base grasp would.
        """
        offset = getattr(self._held_residual, "in_hand_offset_m", None)
        if not self._residual_held or offset is None:
            return None
        from scipy.spatial.transform import Rotation

        q = np.asarray(self._api.hand_pose("left")["measured_quat"] if self.deploy_verifiers
                       else self._api._obs_data()["left_eef_quat"], float)
        return Rotation.from_quat(q[[1, 2, 3, 0]]).apply(np.asarray(offset, float))

    @api_call("state", "free")
    def shake_check(self) -> dict:
        """Kept so P4 library skills still run; does not move the hand. P4b: grasp robustness is verified once, on
        the grasp skill (grasp_verify.perturb_test), not at recovery time (two P4.1 grasps fell while shaking)."""
        self._verifier("G1", "before_shake_check")
        if not self._holding:
            raise NotExecuted("not holding the mug")
        return self._done("shake_check", {"passed": True, "skipped": "grasp verified at the skill stage"})

    @api_call("motion", "steps")
    def pour(self, *, retracted=False) -> dict:
        """Open and retract the left hand, then the right hand runs the whole pour skill. Needs mug_placed."""
        api = self._api
        if not self.deploy_verifiers:
            self._verifier("G5", "before_pour", capture=True)
        if self.deploy_verifiers:
            self._perceive_mug()
        self._verifier("G5", "final_perceived") if self.deploy_verifiers else None
        if self.deploy_verifiers and not self._deploy_state()[0]['mug_placed_est']:
            raise NotExecuted("pour: mug is not placed yet (perceived)")
        if not self.deploy_verifiers and not api.check_quiet()["subtask"]["mug_placed"]:
            raise NotExecuted("mug is not placed yet")
        if not retracted:
            self.finish_place()
        kwargs = {"object_poses": self._pour_poses} if self._pour_poses is not None else {}
        api.run_skills(self._pour, continuation=True, pose_offsets=self._pose_offsets, **kwargs)
        self._poured = True
        return self._done("pour")

    # ------------------------------------------------------------------ harness only
    def finish_place(self):
        """Open the hand and play the retract skill (what the hybrid does after its place segment)."""
        api = self._api
        api.set_grasp_state("left", None)
        api.set_fingers("left", "open")
        if self._retract:
            api.run_skills(self._retract, continuation=True, pose_offsets=self._pose_offsets)
        self._holding = False


class _MissingResetPose(PerceptionFailed, ValueError):
    """Preserve the constructor's ValueError contract for unavailable reset estimates."""

    legacy_kind = "ValueError"


class ToolView:
    """The documented tools only; no attribute leads back to the api or the simulator."""

    __slots__ = REPAIR_API

    def __init__(self, tools: RepairTools):
        for name in REPAIR_API:
            method = getattr(tools, name)
            object.__setattr__(self, name, functools.wraps(method)(functools.partial(tools.call, name)))

    def __repr__(self):
        return f"api({', '.join(REPAIR_API)})"


def failure_message(reason: str, results: dict, status: dict, failure: str | None = None) -> str:
    """First user message: what failed, the hybrid's segment log and the current status."""
    lines = [f"The 0-token hybrid run failed: {reason}."]
    if failure:
        lines.append(f"Detected failure type: {failure}.")
    lines.append("Segments it played:")
    for s in results.get("segments", []):
        keys = ("skill_approach", "vla", "steps", "stopped", "mug_dz_m", "mug_tilt_deg")
        lines.append("  " + ", ".join(f"{k}={round(v, 3) if isinstance(v, float) else v}" for k, v in s.items() if k in keys))
    lines.append(f"Current status: {status}")
    return "\n".join(lines)


def system_prompt(path=None, *, extra=()):
    """Read a custom prompt or compose the default repair modules."""
    from openarm_agent.llm.prompt_modules import compose, with_references

    if path is not None:
        return with_references(Path(path).read_text(), extra)
    return compose("repair", extra=extra)


def repair(llm, api, log, tools: RepairTools, reason: str, results: dict, failure: str | None = None,
           *, result_format="dict") -> dict:
    """Cell loop until the agent says DONE (or GIVE_UP), a cap is hit; returns the outcome and what was used."""
    namespace = {"api": ToolView(tools), "np": np}
    if result_format == "summary":
        from openarm_agent.runtime.results import print_summary

        namespace["print"] = print_summary
    message, stop = failure_message(reason, results, tools.check(), failure), "max_cells"
    for cell in range(1, log.caps.max_cells + 1):
        reply = llm(message)
        log.llm(getattr(llm, "model_label", "llm"), reply.input_tokens + reply.cache_read_tokens + reply.cache_creation_tokens,
                reply.output_tokens, cache_read_tokens=reply.cache_read_tokens, wall_s=reply.wall_s, cell=cell)
        exceeded = log.budget_exceeded()
        if exceeded:
            stop = exceeded
            break
        code = extract_code(reply.text)
        words = reply.text.replace(code or "", "")
        if code is None:
            if "GIVE_UP" in words or "DONE" in words:
                stop = "give_up" if "GIVE_UP" in words else "agent_done"
                break
            message = "No ```python block found. Reply with exactly one python block, or DONE / GIVE_UP."
            continue
        output = guard_cell(code, REPAIR_API) or run_cell(code, namespace, result_format=result_format)
        log.cell(cell, code, output)
        message = f"Output of cell {cell}:\n{output}"
        if "GIVE_UP" in words or "DONE" in words:
            stop = "give_up" if "GIVE_UP" in words else "agent_done"
            break
    return {"stop": stop, "used": tools.used, "status": tools.check()}
