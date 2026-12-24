"""Small robo API a PyRUA-style agent calls cell by cell.

Every motion goes through the same code the collector uses, so a pose the agent finds
can be pasted into SKILLS unchanged:

- rel_pose      -> same math as UnifiedPickPlaceSkill._target_pose (object frame, xyz Euler deg)
- move_hand     -> utils.skills.create_waypoint + TrajectoryPlayer interpolation + Pink IK (env action)
- set_fingers   -> FINGER_PATTERNS / build_hand_joint_positions
- run_skills    -> utils.trajectory_generators.run_skill_sequence (exact collector path)

The backend hides Isaac Sim (see runtime/sim_backend.py); tests use a fake backend.
"""

import time
from typing import Callable, Sequence

import numpy as np

from openarm_agent import GR00T_SCRIPT_ROOT  # noqa: F401  (puts gr00t_script on sys.path)
from utils import constants as C
from utils.skills import _extract_final_poses, create_waypoint
from utils.trajectory_generators import run_skill_sequence
from utils.trajectory_player import TrajectoryPlayer

from openarm_agent.runtime import quat
from openarm_agent.runtime.action_coord import adjust_action_coord
from openarm_agent.runtime.errors import Blocked
from openarm_agent.runtime.results import api_call, call_result
from openarm_agent.runtime.run_log import RunLog, to_jsonable

SIDES = ("left", "right")
FINGER_KEYS = ("index", "middle", "ring", "pinky", "thumb_pitch", "thumb_yaw")
DEFAULT_THUMB_YAW = 1.05
CAMERAS = {
    "head": "rgb_image",
    "head_depth": "depth_image",
    "wrist_L": "wrist_L_image",
    "wrist_R": "wrist_R_image",
}
LIFT_THRESHOLD_M = 0.03
# A mug knocked onto its side raises its bottom-centre origin by ~its radius (3.5 cm), which passed the height test
# alone (tipped mugs at tilt ~91 deg counted as lifted). Lifted now also requires upright.
UPRIGHT_MAX_TILT_DEG = 30.0


def tilt_deg(q) -> float:
    """Angle between the object's z axis and world z (q in the simulator's quaternion order)."""
    return quat.tilt_deg(q)


REACH_POS_TOL_M = 0.01
REACH_ROT_TOL_DEG = 5.0
TRAJECTORY_PLAYER_CONFIG = {
    "steps_per_movement_segment": 75,
    "steps_per_shortshift_segment": 30,
    "steps_per_grasp_segment": 30,
}


class PacedTrajectoryPlayer(TrajectoryPlayer):
    """TrajectoryPlayer whose movement segments are lengthened so the smoothstep peak speed stays under a cap.

    Packing M2.3c (2026-12-08): a fixed 75-step movement segment over a long transport (0.36 m, peak ~7 mm/step)
    outran the env's Pink IK (lm_damping 10 caps its per-step correction); the wrist lagged up to 18 cm, then caught
    up in a fast low sweep into the tray, where the carried pouch clipped the wall and slipped in the pinch.
    ``max_step_m`` / ``max_step_rad`` cap the peak per-step position / rotation change of a movement segment
    (smoothstep peak = 1.5 x the mean): n = max(steps_per_movement_segment, ceil(1.5 d / max_step_m),
    ceil(1.5 theta / max_step_rad)). Grasp and short-shift segments are unchanged; both None = TrajectoryPlayer.
    """

    def __init__(self, env, initial_obs: dict, max_step_m: float | None = None, max_step_rad: float | None = None,
                 **kwargs):
        super().__init__(env, initial_obs=initial_obs, **kwargs)
        self.max_step_m = max_step_m
        self.max_step_rad = max_step_rad

    def _determine_segment_times(self, i, num_segments, left_grasp_actives, right_grasp_actives, left_eef_pos,
                                 right_eef_pos, left_rotations, right_rotations, steps_override=None):
        if steps_override is not None and steps_override[i + 1] is not None:  # a waypoint that sets its own length
            return super()._determine_segment_times(i, num_segments, left_grasp_actives, right_grasp_actives, left_eef_pos,
                                                    right_eef_pos, left_rotations, right_rotations, steps_override)
        times = super()._determine_segment_times(i, num_segments, left_grasp_actives, right_grasp_actives,
                                                 left_eef_pos, right_eef_pos, left_rotations, right_rotations)
        is_grasp = (left_grasp_actives[i] != left_grasp_actives[i + 1]
                    or right_grasp_actives[i] != right_grasp_actives[i + 1])
        if is_grasp or len(times) != self.steps_per_movement_segment or (self.max_step_m is None and self.max_step_rad is None):
            return times
        n = paced_segment_steps(
            self.steps_per_movement_segment,
            max(np.linalg.norm(left_eef_pos[i + 1] - left_eef_pos[i]), np.linalg.norm(right_eef_pos[i + 1] - right_eef_pos[i])),
            max((left_rotations[i + 1] * left_rotations[i].inv()).magnitude(),
                (right_rotations[i + 1] * right_rotations[i].inv()).magnitude()),
            self.max_step_m, self.max_step_rad)
        return np.linspace(0, 1, n, endpoint=(i == num_segments - 1))


def paced_segment_steps(base_steps: int, dist_m: float, angle_rad: float, max_step_m: float | None,
                        max_step_rad: float | None) -> int:
    """Movement segment length so the smoothstep peak (1.5 x mean step) stays within the caps."""
    n = base_steps
    if max_step_m:
        n = max(n, int(np.ceil(1.5 * dist_m / max_step_m)))
    if max_step_rad:
        n = max(n, int(np.ceil(1.5 * angle_rad / max_step_rad)))
    return n


def compose_rel_pose(obj_pos, obj_quat, xyz, rpy_deg) -> tuple[np.ndarray, np.ndarray]:
    """World EEF pose from an object pose and an object-frame offset (UnifiedPickPlaceSkill convention)."""
    return quat.compose_rel_pose(obj_pos, obj_quat, xyz, rpy_deg)


OBJECT_POSE_OBS_KEYS = {"mug": "mug_pose", "mat": "mug_mat_pose", "bottle": "bottle_pose", "cabinet": "cabinet_pose"}
# Pour-Water's cabinet observation is the fixed tabletop frame: WorkTable init pos (0.36, 0, 0) plus the
# table_frame "tabletop" offset (0, 0, 0.6) in pour_water_env_cfg.py. Not (0, 0, 0.6): that drops the table's x and
# put the bottle place target 361 mm off (v4 smoke 2026-12-16, arm flung the bottle off the table).
POUR_TABLE_POSE = {"pos": (.36, 0., .6), "quat": tuple(quat.identity())}


class _PoseRow:
    """Mimics obs["scene_obs"][key] for one env: [0].cpu().numpy() -> (7,) pos + quat (simulator order)."""

    def __init__(self, pos, q):
        self.row = np.concatenate([np.asarray(pos, dtype=float), np.asarray(q, dtype=float)])

    def __getitem__(self, index):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.row.copy()


def with_object_poses(obs: dict, object_poses: dict) -> dict:
    """Shallow obs copy whose scene poses for the named objects are replaced (the env is untouched)."""
    scene = dict(obs["scene_obs"])
    for name, pose in object_poses.items():
        if name.startswith("_"):  # live-perception diagnostics (_err, _diag, _deploy, _xy), not poses
            continue
        scene[OBJECT_POSE_OBS_KEYS[name]] = _PoseRow(pose["pos"], pose["quat"])
    return {**obs, "scene_obs": scene}


def clear_path(start: dict, final: dict, side: str, clear_m: float) -> list[dict]:
    """M4 approach from above: the intermediate poses (robo poses dicts) between start and final.

    z_clear = final z + clear_m. The hand first goes vertically to z_clear at its start xy and orientation (down from
    the look-away pose, which is far from the mug in y; up from a low start), then moves at z_clear to above the final
    xy, already in the final orientation; the caller's last waypoint (final) is a vertical descent of clear_m.
    Hand/grasp state stays the start's until the final waypoint.
    M4 smoke: a transit at the look-away height (~0.9 m) with the wrist turning there left the arm in another IK branch
    that missed the approach by 17-33 mm, so the transit height is not max(start z, z_clear).
    M4 bench: started at the look-away pose (or 0.10 m above idle) the arm is already at joint1 0.5-1.4 rad and the move
    over hits the joint1/joint6 limits (3/36 and 10/36 seeds missed); graph v2 keeps the look-back to idle and starts
    this path there (clear_m 0.03 on a 6-seed sweep: seed 49 still misses, idle joint1 1.32 rad), and on a proprio miss falls back
    to the v1 straight line from idle. Turning the wrist in place first was worse (3/6 missed).
    """
    key_pos, key_quat = f"{side}_eef_pos", f"{side}_eef_quat"
    p0 = np.asarray(start[key_pos], float)
    p1 = np.asarray(final[key_pos], float)
    z = float(p1[2]) + clear_m
    out = []
    if abs(p0[2] - z) > 1e-3:
        out.append({**start, key_pos: np.array([p0[0], p0[1], z])})
    out.append({**start, key_pos: np.array([p1[0], p1[1], z]), key_quat: np.asarray(final[key_quat], float)})
    return out


def finger_values(values: Sequence[float]) -> dict[str, float]:
    """5 values (index, middle, ring, pinky, thumb_pitch) or 6 (+ thumb_yaw) -> O6 pattern dict."""
    values = [float(v) for v in values]
    if len(values) == 5:
        values.append(DEFAULT_THUMB_YAW)
    if len(values) != 6:
        raise ValueError(f"set_fingers takes 5 or 6 values {FINGER_KEYS}, got {len(values)}")
    named = dict(zip(FINGER_KEYS, values))
    return {
        "index_mcp_pitch": named["index"],
        "middle_mcp_pitch": named["middle"],
        "ring_mcp_pitch": named["ring"],
        "pinky_mcp_pitch": named["pinky"],
        "thumb_cmc_pitch": named["thumb_pitch"],
        "thumb_cmc_yaw": named["thumb_yaw"],
    }


class RoboAPI:
    """Agent-facing API. All public calls are logged to calls.jsonl through RunLog."""

    def __init__(
        self,
        backend,
        log: RunLog,
        task: str = "Isaac-Pour-Water-OpenArm-DexHand-v0",
        pose_source: Callable[[str], dict] | None = None,
        settle_steps: int = 10,
        player_config: dict | None = None,
        vla=None,
        raise_on_failure=False,
    ):
        self.backend = backend
        self.raise_on_failure = raise_on_failure
        self.log = log
        self.task = task
        self.settle_steps = settle_steps
        self.player_config = player_config or TRAJECTORY_PLAYER_CONFIG
        # Phase 1: None -> simulator ground truth. Phase 2: a callable returning an estimated pose.
        self.pose_source = pose_source
        # Phase 3: a vla.VlaPolicy (or None); vla_act hands the robot to it for one segment.
        self.vla = vla
        # Phase 4: side the VLA must not move during its segments (vla.VlaPolicy.act hold_side), e.g. "right".
        self.vla_hold_side = None
        self._show_count = 0
        self._sync_from_obs()

    # ------------------------------------------------------------------ episode
    @api_call("state", "steps")
    def reset(self, seed=None, **info) -> dict:
        """Reset the env (backend handles stabilization), open a new logged episode."""
        self.backend.reset(seed)
        self._sync_from_obs()
        self.log.begin_episode(seed, objects={name: self._gt_pose(name) for name in self._object_names()}, **info)
        return {"objects": self._object_names()}

    def sync(self):
        """Re-read commanded poses and the TrajectoryPlayer from the current obs (after steps outside the API)."""
        self._sync_from_obs()

    def _sync_from_obs(self):
        obs = self.backend.obs
        data = TrajectoryPlayer.extract_task_specific_obs_data(obs)
        self.player = PacedTrajectoryPlayer(self.backend.env, initial_obs=obs, **self.player_config)
        self.poses = {
            "left_eef_pos": data["left_eef_pos"], "left_eef_quat": data["left_eef_quat"], "left_grasp_active": False,
            "left_grasp_pattern": None, "left_release_pattern": "open",
            "right_eef_pos": data["right_eef_pos"], "right_eef_quat": data["right_eef_quat"], "right_grasp_active": False,
            "right_grasp_pattern": None, "right_release_pattern": "open",
        }
        self._initial_obj_z = {name: float(data[f"{name}_pos"][2]) for name in self._object_names(data)}

    def _obs_data(self) -> dict:
        return TrajectoryPlayer.extract_task_specific_obs_data(self.backend.obs)

    def _object_names(self, data: dict | None = None) -> list[str]:
        data = data if data is not None else self._obs_data()
        return sorted(key[:-4] for key in data if key.endswith("_pos") and not key.endswith("eef_pos"))

    def _gt_pose(self, name: str) -> dict:
        data = self._obs_data()
        if f"{name}_pos" not in data:
            raise KeyError(f"Unknown object {name!r}. Known: {self._object_names(data)}")
        return {"pos": data[f"{name}_pos"], "quat": data[f"{name}_quat"]}

    # ------------------------------------------------------------------ perception
    @api_call("perception", "free")
    def obj_pose(self, name: str) -> dict:
        """Object pose in world: pos (m), quat (simulator order, see runtime/quat.py), yaw_deg. Source: ground truth
        or pose_source."""
        t0 = time.monotonic()
        pose = self.pose_source(name) if self.pose_source is not None else self._gt_pose(name)
        result = {
            "pos": np.asarray(pose["pos"], dtype=float),
            "quat": np.asarray(pose["quat"], dtype=float),
            "yaw_deg": quat.yaw_deg(pose["quat"]),
            "source": "estimate" if self.pose_source is not None else "ground_truth",
        }
        self.log.call("obj_pose", {"name": name}, result, time.monotonic() - t0)
        return result

    @api_call("state", "free")
    def rel_pose(self, obj: str, xyz: Sequence[float], rpy: Sequence[float]) -> dict:
        """Hand target relative to an object: xyz (m) in object frame, rpy = xyz Euler degrees.

        Same convention as rel_pose(...) in SKILLS, so the numbers can be pasted into constants.
        """
        pose = self.obj_pose(obj)
        pos, quat = compose_rel_pose(pose["pos"], pose["quat"], xyz, rpy)
        return {"obj": obj, "xyz": np.asarray(xyz, float), "rpy": np.asarray(rpy, float), "pos": pos, "quat": quat}

    # ------------------------------------------------------------------ motion
    @api_call("motion", "steps")
    def move_hand(self, side: str, target, *, dry_run: bool = False) -> dict:
        """Move one hand to target (rel_pose(...) result, {"pos","quat"} in world, or "home").

        The other hand holds its commanded pose. Returns how close the EEF actually got,
        so an unreachable target (IK limit, collision) is visible to the agent.
        dry_run uses a CPU Pink approximation without stepping the simulator.
        """
        self._check_side(side)
        t0 = time.monotonic()
        pos, quat = self._resolve_target(side, target)
        new_poses = dict(self.poses)
        new_poses[f"{side}_eef_pos"] = pos
        new_poses[f"{side}_eef_quat"] = quat
        waypoints = [self._waypoint(self.poses), self._waypoint(new_poses)]
        if dry_run:
            from openarm_agent.runtime.dry_run import preview

            args = {"side": side, "target": self._describe_target(target)}
            return preview(self, "move_hand", args, [(None, waypoints)], side, new_poses, t0)
        steps = self._play(waypoints)
        self.poses = new_poses
        result = {**self._reach_error(side), "steps": steps}
        args = {"side": side, "target": self._describe_target(target)}
        self.log.call("move_hand", args, result, time.monotonic() - t0, steps)
        return self._motion_result("move_hand", result)

    @api_call("motion", "steps")
    def set_fingers(self, side: str, pattern) -> dict:
        """Close/open fingers: a FINGER_PATTERNS name, or 5/6 values (index, middle, ring, pinky, thumb_pitch[, thumb_yaw])."""
        self._check_side(side)
        t0 = time.monotonic()
        name = self._register_pattern(side, pattern)
        new_poses = dict(self.poses)
        new_poses[f"{side}_grasp_active"] = name != "open"
        new_poses[f"{side}_grasp_pattern"] = name
        new_poses[f"{side}_release_pattern"] = name
        steps = self._play([self._waypoint(self.poses), self._waypoint(new_poses)])
        self.poses = new_poses
        result = {"pattern": name, "values": C.FINGER_PATTERNS[name], "steps": steps}
        self.log.call("set_fingers", {"side": side, "pattern": pattern}, result, time.monotonic() - t0, steps)
        return result

    @api_call("motion", "steps")
    def run_skills(self, flow: list, continuation: bool = False, pose_offsets: dict | None = None,
                   object_poses: dict | None = None, pick_monitor=None) -> dict:
        """Replay SKILLS entries exactly as the collector plays one subtask (collector fidelity, repairs).

        Like data_collect_agent: object poses are read from the current obs, no settle steps are added,
        and continuation=True drops the duplicate first point when chaining subtasks. pose_offsets is the
        collector's per-episode DR draw (domain_randomization.sample_pose_offsets), None = no DR.
        object_poses ({"mug": {"pos", "quat"}, "mat": ...}) replaces those objects' obs poses for this call
        only (Phase 2: skills target estimated poses; the simulator keeps the true ones).
        """
        t0 = time.monotonic()
        obs = with_object_poses(self.backend.obs, object_poses) if object_poses else self.backend.obs
        waypoints, final_poses = run_skill_sequence(obs, list(flow), dict(self.poses), self.task, pose_offsets)
        steps = self._play(waypoints, continuation=continuation, settle_steps=0, pick_monitor=pick_monitor)
        self.poses = {**self.poses, **final_poses}
        result = {"waypoints": len(waypoints), "steps": steps}
        self.log.call("run_skills", {"flow": list(flow), "continuation": continuation, "pose_offsets": pose_offsets,
                                     "object_poses": object_poses}, result, time.monotonic() - t0, steps)
        return result

    def play_waypoints(self, waypoints: list, continuation: bool = False, settle_steps: int = 0) -> int:
        """Play precomputed waypoints (e.g. a whole collector flow from runtime.trace.flow_waypoints) unchanged.

        Not an agent call: the task runner uses it so the motion is byte-for-byte the collector's. Commanded poses
        follow the last waypoint.
        """
        t0 = time.monotonic()
        steps = self._play(waypoints, continuation=continuation, settle_steps=settle_steps)
        self.poses = {**self.poses, **_extract_final_poses(waypoints)}
        self.log.call("play_waypoints", {"waypoints": len(waypoints), "continuation": continuation}, {"steps": steps},
                      time.monotonic() - t0, steps)
        return steps

    @api_call("motion", "steps")
    def run_skill_to_approach(self, skill: str, continuation: bool = False, pose_offsets: dict | None = None,
                              object_poses: dict | None = None, clear_m: float | None = None, *, dry_run: bool = False) -> dict:
        """Play one SKILLS entry only up to its approach waypoint (Phase 3 hybrid: the VLA takes over there).

        The approach point is computed exactly as run_skills would (same obs, poses, offsets); the hand keeps the
        grasp state the skill has at approach (open for a pick, holding for a place).
        clear_m (M4, motion.approach_clear): reach the approach from above (clear_path) instead of in a straight line,
        so the open hand never sweeps across the object at approach height.
        dry_run uses a CPU Pink approximation without stepping the simulator.
        """
        t0 = time.monotonic()
        obs = with_object_poses(self.backend.obs, object_poses) if object_poses else self.backend.obs
        skill_wps, _ = run_skill_sequence(obs, [skill], dict(self.poses), self.task, pose_offsets,
                                          include_initial_waypoint=False)
        approach = skill_wps[0]
        final = {**self.poses, **_extract_final_poses([approach])}
        prev = self._waypoint(self.poses)
        if clear_m is None:
            path = [(None, [prev, approach])]
        else:
            pts = [self._waypoint(p) for p in clear_path(self.poses, final, "left", clear_m)]
            names = ["vertical", "over"]
            path = []
            for name, wp in [*zip(names[-len(pts):], pts), ("descend", approach)]:
                path.append((name, [prev, wp]))
                prev = wp
        args = {"skill": skill, "continuation": continuation, "pose_offsets": pose_offsets,
                "object_poses": object_poses, **({"clear_m": clear_m} if clear_m is not None else {})}
        if dry_run:
            from openarm_agent.runtime.dry_run import preview

            return preview(self, "run_skill_to_approach", args, path, "left", final, t0,
                           continuation=continuation, settle_steps=0, objects=object_poses)
        steps, legs = 0, []
        for name, waypoints in path:
            steps += self._play(waypoints, continuation=continuation, settle_steps=0)
            if name is not None:
                legs.append({"leg": name, "joints": self._left_arm_joints()})
        self.poses = final
        result = {**self._reach_error("left"), "steps": steps, **({"legs": legs} if clear_m is not None else {})}
        self.log.call("run_skill_to_approach", args, result, time.monotonic() - t0, steps)
        return self._motion_result("run_skill_to_approach", result)

    def _motion_result(self, call, result):
        if self.raise_on_failure and result["pos_err_m"] > 0.025:
            raise Blocked(f"{call}: stopped {result['pos_err_m'] * 1000:.1f} mm from target",
                          result=call_result(call, result))
        return result

    @api_call("state", "free")
    def set_grasp_state(self, side: str, pattern: str | None) -> None:
        """Record what the hand is doing after a VLA segment (no motion): pattern holds, None = open."""
        self._check_side(side)
        self.poses[f"{side}_grasp_active"] = pattern is not None
        self.poses[f"{side}_grasp_pattern"] = pattern
        self.poses[f"{side}_release_pattern"] = None if pattern is not None else "open"

    @api_call("policy", "steps")
    def vla_act(self, max_steps: int, until: Callable | None = None) -> dict:
        """Let the VLA policy drive both arms and hands for up to max_steps env steps (Phase 3).

        until(backend) -> bool ends the segment early. Afterwards the commanded EEF poses are reset to where the
        hands actually are, so the next skill or move_hand starts from there; grasp flags are left to the caller.
        """
        if self.vla is None:
            raise RuntimeError("no VLA policy attached (RoboAPI(vla=...))")
        t0 = time.monotonic()
        result = self.vla.act(self.backend, max_steps, until, hold_side=self.vla_hold_side,
                              on_step=lambda backend: self.log.frame(backend.image(CAMERAS["head"])))
        data = self._obs_data()
        for side in SIDES:
            self.poses[f"{side}_eef_pos"] = data[f"{side}_eef_pos"]
            self.poses[f"{side}_eef_quat"] = data[f"{side}_eef_quat"]
        self.log.call("vla_act", {"max_steps": max_steps, "until": getattr(until, "__name__", None),
                                  "hold_side": self.vla_hold_side}, result,
                      time.monotonic() - t0, result["steps"])
        return result

    def _eef_data(self):
        """Measured FK fields only; never extract scene/object observations."""
        return self._read_eef(self.backend)

    @staticmethod
    def _read_eef(backend):
        return {f'{side}_eef_{part}': backend.obs['robot_obs'][f'{side}_eef_{part}'][0].cpu().numpy()
                for side in SIDES for part in ('pos', 'quat')}

    # ------------------------------------------------------------------ feedback
    @api_call("state", "free")
    def hand_pose(self, side: str) -> dict:
        """Commanded and measured EEF pose of one hand (world). Use it to move relative to where the hand is,
        e.g. lifting a grasped object (P0c: agents otherwise re-derived it from the moving object)."""
        self._check_side(side)
        t0 = time.monotonic()
        data = self._eef_data() if getattr(self, "deploy_verifiers", False) else self._obs_data()
        result = {
            "pos": np.asarray(self.poses[f"{side}_eef_pos"], float),
            "quat": np.asarray(self.poses[f"{side}_eef_quat"], float),
            "measured_pos": data[f"{side}_eef_pos"],
            "measured_quat": data[f"{side}_eef_quat"],
            "fingers": self.poses.get(f"{side}_grasp_pattern") or self.poses.get(f"{side}_release_pattern"),
        }
        self.log.call("hand_pose", {"side": side}, result, time.monotonic() - t0)
        return result

    @api_call("state", "free")
    def check(self) -> dict:
        """Task signals: env subtask_terms (mug_grasped, mug_placed, ...), lift heights, hand-object distances."""
        t0 = time.monotonic()
        result = self.check_quiet()
        self.log.call("check", {}, result, time.monotonic() - t0)
        return result

    @api_call("state", "free")
    def check_quiet(self) -> dict:
        """check() without the call log, for per-step stop conditions (vla_act until=...)."""
        data = self._obs_data()
        result = {"subtask": {k: bool(v) for k, v in self.backend.subtask_terms().items()}}
        if hasattr(self.backend, "task_done"):
            result["task_done"] = bool(self.backend.task_done())
        for name, z0 in self._initial_obj_z.items():
            dz = float(data[f"{name}_pos"][2]) - z0
            tilt = tilt_deg(data[f"{name}_quat"])
            result[f"{name}_dz_m"] = dz
            result[f"{name}_tilt_deg"] = tilt
            result[f"{name}_lifted"] = dz >= LIFT_THRESHOLD_M and tilt <= UPRIGHT_MAX_TILT_DEG
        for side in SIDES:
            eef = data[f"{side}_eef_pos"]
            result[f"{side}_hand_dist_m"] = {
                name: float(np.linalg.norm(eef - data[f"{name}_pos"])) for name in self._initial_obj_z
            }
        return result

    @api_call("perception", "free")
    def show(self, camera: str = "head") -> dict:
        """Save the current camera image (head, head_depth, wrist_L, wrist_R) and return its path."""
        if camera not in CAMERAS:
            raise ValueError(f"camera must be one of {list(CAMERAS)}")
        t0 = time.monotonic()
        image = np.asarray(self.backend.image(CAMERAS[camera]))
        if camera == "head_depth":
            depth = image.squeeze().astype(float)
            valid = np.isfinite(depth) & (depth > 0)
            span = (depth[valid].min(), depth[valid].max()) if valid.any() else (0.0, 1.0)
            gray = np.zeros_like(depth)
            gray[valid] = 255 * (depth[valid] - span[0]) / max(span[1] - span[0], 1e-6)
            image = np.repeat(gray[..., None], 3, axis=2).astype(np.uint8)
        self._show_count += 1
        seed = (self.log.episode or {}).get("seed", "noep")
        path = self.log.save_image(f"{seed}_{self._show_count:03d}_{camera}", image)
        result = {"camera": camera, "path": path, "shape": list(image.shape)}
        self.log.call("show", {"camera": camera}, result, time.monotonic() - t0)
        return result

    # ------------------------------------------------------------------ internals
    @staticmethod
    def _check_side(side: str):
        if side not in SIDES:
            raise ValueError(f"side must be 'left' or 'right', got {side!r}")

    def _resolve_target(self, side: str, target) -> tuple[np.ndarray, np.ndarray]:
        if isinstance(target, str):
            if target != "home":
                raise ValueError("string target must be 'home'")
            home = C.TASK_HOME_POSES[self.task]
            return np.asarray(home[f"{side}_eef_pos"], float), np.asarray(home[f"{side}_eef_quat"], float)
        return np.asarray(target["pos"], float), np.asarray(target["quat"], float)

    @staticmethod
    def _describe_target(target):
        if isinstance(target, str):
            return target
        return {k: target[k] for k in ("obj", "xyz", "rpy", "pos", "quat") if k in target}

    def _register_pattern(self, side: str, pattern) -> str:
        if isinstance(pattern, str):
            if pattern not in C.FINGER_PATTERNS:
                raise KeyError(f"Unknown finger pattern {pattern!r}. Known: {sorted(C.FINGER_PATTERNS)}")
            return pattern
        values = finger_values(pattern)
        # In-memory only: the constants file is never written by the API.
        name = "agent:" + ",".join(f"{values[k]:.4f}" for k in values)
        C.FINGER_PATTERNS.setdefault(name, values)
        return name

    @staticmethod
    def _waypoint(poses: dict) -> dict:
        return create_waypoint(
            poses["left_eef_pos"], poses["left_eef_quat"], poses["left_grasp_active"],
            poses["right_eef_pos"], poses["right_eef_quat"], poses["right_grasp_active"],
            left_grasp_pattern=poses.get("left_grasp_pattern"),
            right_grasp_pattern=poses.get("right_grasp_pattern"),
            left_release_pattern=poses.get("left_release_pattern"),
            right_release_pattern=poses.get("right_release_pattern"),
        )

    @api_call("motion", "free")
    def plan_actions(self, waypoints: list, continuation: bool = False) -> list[np.ndarray]:
        """Env actions for waypoints: TrajectoryPlayer interpolation, then the OpenArm quaternion fix."""
        return self._plan_actions(self.player, waypoints, continuation)

    @staticmethod
    def _plan_actions(player, waypoints, continuation):
        player.set_waypoints(waypoints)
        player.prepare_playback_trajectory(is_continuation=continuation)
        actions = [adjust_action_coord(a) for a in player.playback_trajectory_actions]
        player.is_playing_back = False
        return actions

    def _with_settle(self, actions, settle_steps):
        settle = self.settle_steps if settle_steps is None else settle_steps
        return actions + [actions[-1]] * settle if actions else actions

    def _play(self, waypoints: list, continuation: bool = False, settle_steps: int | None = None, pick_monitor=None) -> int:
        actions = self.plan_actions(waypoints, continuation)
        if not actions:
            return 0
        if pick_monitor is not None:
            pick_monitor.prepare(actions)
        sequence = self._with_settle(actions, settle_steps)
        for index, action in enumerate(sequence):
            if pick_monitor is not None:
                pick_monitor.before_step(index, action)
            self.backend.step(action)
            self.log.frame(self.backend.image(CAMERAS["head"]))
        return len(sequence)

    def _left_arm_joints(self) -> dict:
        """Measured left arm joint positions (proprio), {} when the backend has no articulation (tests)."""
        try:
            robot = self.backend.env.scene["robot"]
        except (AttributeError, KeyError, TypeError):
            return {}
        q = getattr(robot.data.joint_pos, "torch", robot.data.joint_pos)[0].cpu().numpy()
        return {n: round(float(q[i]), 4) for i, n in enumerate(robot.data.joint_names)
                if n.startswith("openarm_left_joint")}

    def _reach_error(self, side: str) -> dict:
        data = self._eef_data() if getattr(self, "deploy_verifiers", False) else self._obs_data()
        return self._pose_error(side, data, self.poses)

    @staticmethod
    def _pose_error(side, data, command):
        pos_err = float(np.linalg.norm(data[f"{side}_eef_pos"] - command[f"{side}_eef_pos"]))
        rot_err = quat.angle_deg(data[f"{side}_eef_quat"], command[f"{side}_eef_quat"])
        return {
            "reached": pos_err <= REACH_POS_TOL_M and rot_err <= REACH_ROT_TOL_DEG,
            "pos_err_m": pos_err,
            "rot_err_deg": rot_err,
            "eef_pos": to_jsonable(data[f"{side}_eef_pos"]),
        }
