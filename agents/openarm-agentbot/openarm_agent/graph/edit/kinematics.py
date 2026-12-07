"""CPU-only OpenArm pick-approach replay with a static perceived mug."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pink
import pinocchio as pin
from pink.tasks import FrameTask
from qpsolvers import SolverError
from scipy.spatial.transform import Rotation

from openarm_agent.runtime.action_coord import LEFT_Q_IN_WORLD, RIGHT_Q_IN_WORLD, adjust_action_coord

URDF = Path(__file__).resolve().parents[3] / "assets/openarm_linkerhand_o6.urdf"
SIDES = ("left", "right")
ARM_JOINTS = tuple(f"openarm_{side}_joint{i}" for side in SIDES for i in range(1, 8))
HAND_JOINTS = tuple(
    f"{side}_{joint}" for side in ("L", "R") for joint in (
        "index_mcp_pitch", "middle_mcp_pitch", "pinky_mcp_pitch", "ring_mcp_pitch",
        "thumb_cmc_pitch", "thumb_cmc_yaw",
    )
)
WRISTS = tuple(f"openarm_{side}_link7" for side in SIDES)
BASE_POS = np.array([0.0, 0.0, 0.24])
RESET_ARMS = (0.69, -0.61, -0.35, 2.09, -0.52, 0.0, 0.0,
              -0.69, 0.61, 0.35, 2.09, 0.52, 0.0, 0.0)
PHYSICS_DT = 1 / 120
DECIMATION = 4
STABILIZATION_STEPS = 30
LOOK_AWAY = np.array([0.0, 0.15, 0.10])
LIMIT_TOL_RAD = 1e-3
ARM_STIFFNESS = np.tile([2500.0, 2500.0, 2500.0, 4000.0, 5000.0, 5000.0, 5000.0], 2)
ARM_DAMPING = 100.0
ARM_SPEED = np.tile([2.175] * 4 + [2.61] * 3, 2)
MUG_RADIUS_M = 0.035  # Nominal rim radius used by live perception.
TABLE_Z_M = 0.600  # Pour-water table frame.
# Origin spheres use approximate transverse link dimensions, with a larger palm.
# Use a larger effective distal-thumb radius for the swept rim. The collision
# mesh extends about 49 mm from its origin and its inertial center is at 23 mm.
HAND_RADII_M = {
    "L_thumb_distal": 0.0212,
    "L_thumb_metacarpals": 0.015,
    "L_hand_base_link": 0.032,
    **{f"L_{finger}_{part}": radius
       for finger in ("index", "middle", "ring", "pinky")
       for part, radius in (("proximal", 0.010), ("distal", 0.009))},
}


def _rotation(wxyz):
    return Rotation.from_quat(np.roll(wxyz, -1))


EEF_FROM_WRIST = tuple(_rotation(q).inv() for q in (LEFT_Q_IN_WORLD, RIGHT_Q_IN_WORLD))


@lru_cache(maxsize=1)
def _motion_api():
    # utils.constants queries one Carb setting at import time. Supply the
    # RobotType setting offline so the existing trajectory code can be reused.
    if "carb" in sys.modules:
        from openarm_agent.runtime import robo_api as robo_api
        return robo_api
    settings = SimpleNamespace(
        get=lambda key: "openarm_linkerhand_o6" if key == "/current_env/robot_type" else None,
    )
    sys.modules["carb"] = SimpleNamespace(settings=SimpleNamespace(get_settings=lambda: settings))
    try:
        from openarm_agent.runtime import robo_api as robo_api
        return robo_api
    finally:
        del sys.modules["carb"]


def sphere_cylinder_clearance(centers, radii, xy, bottom, top, radius):
    """Signed gap from spheres to a finite solid cylinder in world coordinates."""
    centers = np.asarray(centers)
    radial = np.linalg.norm(centers[..., :2] - xy, axis=-1) - radius
    axial = np.maximum(bottom - centers[..., 2], centers[..., 2] - top)
    outside = np.hypot(np.maximum(radial, 0), np.maximum(axial, 0))
    inside = np.minimum(np.maximum(radial, axial), 0)
    return outside + inside - radii


@lru_cache(maxsize=4)
def _models(urdf):
    full = pin.buildModelFromUrdf(str(urdf))
    locked = [i for i, name in enumerate(full.names) if i and name not in ARM_JOINTS]
    reduced = pin.buildReducedModel(full, locked, pin.neutral(full))
    return full, reduced


class _Array:
    """The observation subset of the tensor interface used by RoboAPI."""

    def __init__(self, values):
        self.values = np.asarray(values)

    def __getitem__(self, index):
        return _Array(self.values[index])

    def cpu(self):
        return self

    def numpy(self):
        return self.values


class KinematicBackend:
    """RoboAPI backend with Pink targets and a kinematic joint drive per tick."""

    def __init__(self, objects=None, urdf=URDF):
        self.model, model = _models(Path(urdf))
        self.data = self.model.createData()
        self.names = list(self.model.names)[1:]
        self._joint_index = {name: self.model.joints[i].idx_q for i, name in enumerate(self.names, 1)}
        self._arm = np.array([self._joint_index[name] for name in list(model.names)[1:]])
        self._left = np.array([self._joint_index[name] for name in ARM_JOINTS[:7]])
        self._hand = np.array([self._joint_index[name] for name in HAND_JOINTS])
        self._hand_lower = self.model.lowerPositionLimit[self._hand]
        self._hand_upper = self.model.upperPositionLimit[self._hand]
        self._wrists = [self.model.getFrameId(wrist) for wrist in WRISTS]
        self._contact_frames = [self.model.getFrameId(name) for name in HAND_RADII_M]
        self._mug_bottom_z = TABLE_Z_M
        self._limit_names = ARM_JOINTS[:7]
        self._limit_indices = self._left
        self._contact_radii = np.array(list(HAND_RADII_M.values()))
        self.configuration = pink.Configuration(model, model.createData(), pin.neutral(model), copy_data=False)
        self.tasks = [FrameTask(wrist, 8.0, 2.0, lm_damping=10, gain=0.5) for wrist in WRISTS]
        joint_data = SimpleNamespace(joint_names=self.names)
        term = SimpleNamespace(cfg=SimpleNamespace(hand_joint_names=HAND_JOINTS))
        self.env = SimpleNamespace(
            scene={"robot": SimpleNamespace(data=joint_data)},
            action_manager=SimpleNamespace(_terms={"arm_action_cfg": term}),
        )
        self.objects = {}
        for name, pose in (objects or {}).items():
            if name.startswith("_"):
                continue
            key = "mug_mat" if name == "mat" else name
            self.objects[f"{key}_pose"] = _Array([[*pose["pos"], *pose["quat"]]])
        self.reset()

    def reset(self, seed=None):
        self.q = pin.neutral(self.model)
        self.q[[self._joint_index[name] for name in ARM_JOINTS]] = RESET_ARMS
        self.q[[self._joint_index[f"{side}_thumb_cmc_yaw"] for side in ("L", "R")]] = 1.05
        self.physics_steps = 0
        self.solve_failures = 0
        self.joint_limit_hits = []
        self.mug_cylinder = None
        self.min_clearance_m = np.inf
        self.closest_contact = None
        self.phase = ""
        self._update_obs()
        return self.obs

    def seed_joints(self, positions):
        """Initialize joints by name from a measured articulation."""
        for name, index in self._joint_index.items():
            if name in positions:
                self.q[index] = positions[name]
        self._update_obs()

    def configure_motion_check(self, side, mug_pos=None, mug_height=None):
        """Track arm limits on both sides and approximate clearance for the moving hand."""
        self._limit_names = ARM_JOINTS
        self._limit_indices = np.array([self._joint_index[name] for name in ARM_JOINTS])
        if mug_pos is not None:
            prefix = "L" if side == "left" else "R"
            self._contact_frames = [self.model.getFrameId(prefix + name[1:]) for name in HAND_RADII_M]
            self._mug_bottom_z = float(mug_pos[2])
            self.mug_cylinder = (mug_pos[:2], self._mug_bottom_z + mug_height)
            self._sample_contact()
        self.phase = "dry_run"

    def _fk(self):
        pin.framesForwardKinematics(self.model, self.data, self.q)

    def _update_obs(self):
        self._fk()
        robot_obs = {}
        for side, index, offset in zip(SIDES, self._wrists, EEF_FROM_WRIST):
            pose = self.data.oMf[index]
            eef_rotation = Rotation.from_matrix(pose.rotation) * offset
            robot_obs[f"{side}_eef_pos"] = _Array([pose.translation + BASE_POS])
            robot_obs[f"{side}_eef_quat"] = _Array([np.roll(eef_rotation.as_quat(), 1)])
        self.obs = {"robot_obs": robot_obs, "scene_obs": self.objects}
        self.env.scene["robot"].data.joint_pos = _Array([self.q.copy()])

    def body_positions(self, names):
        """World-frame origins, including the scene's fixed base offset."""
        self._fk()
        return {name: self.data.oMf[self.model.getFrameId(name)].translation + BASE_POS for name in names}

    def _sample_contact(self):
        self._fk()
        centers = np.array([self.data.oMf[frame].translation for frame in self._contact_frames]) + BASE_POS
        xy, top = self.mug_cylinder
        clearances = sphere_cylinder_clearance(centers, self._contact_radii, xy, self._mug_bottom_z, top, MUG_RADIUS_M)
        index = int(np.argmin(clearances))
        if clearances[index] < self.min_clearance_m:
            self.min_clearance_m = float(clearances[index])
            self.closest_contact = {
                "link": self.model.frames[self._contact_frames[index]].name,
                "physics_step": self.physics_steps,
                "phase": self.phase,
                "center_m": centers[index].tolist(),
            }

    def _realize_target(self, delta, model):
        # Kinematic drive lag: solve k*(q_target - q_next) - d*q_dot = 0
        # for this tick, then apply the configured simulation velocity caps.
        rate = ARM_STIFFNESS * delta / (ARM_DAMPING + ARM_STIFFNESS * PHYSICS_DT)
        increment = np.clip(rate, -ARM_SPEED, ARM_SPEED) * PHYSICS_DT
        return np.clip(self.q[self._arm] + increment, model.lowerPositionLimit, model.upperPositionLimit)

    def step(self, action):
        hand_target = np.clip(action[14:], self._hand_lower, self._hand_upper)
        for i, task in enumerate(self.tasks):
            pose = action[7 * i:7 * (i + 1)]
            task.set_target(pin.SE3(_rotation(pose[3:]).as_matrix(), pose[:3] - BASE_POS))
        model = self.configuration.model
        for _ in range(DECIMATION):
            self.physics_steps += 1
            self.configuration.update(self.q[self._arm])
            try:
                velocity = pink.solve_ik(self.configuration, self.tasks, PHYSICS_DT, solver="daqp",
                                         safety_break=False)
            except (AssertionError, SolverError):
                self.solve_failures += 1
            else:
                self.q[self._arm] = self._realize_target(velocity * PHYSICS_DT, model)
            self.q[self._hand] = hand_target
            if self.phase:
                indices = self._limit_indices
                q = self.q[indices]
                at_limit = (np.minimum(q - self.model.lowerPositionLimit[indices],
                                       self.model.upperPositionLimit[indices] - q) <= LIMIT_TOL_RAD)
                self.joint_limit_hits.extend((self._limit_names[i], self.physics_steps) for i in np.flatnonzero(at_limit))
            if self.mug_cylinder is not None:
                self._sample_contact()
        self._update_obs()
        return self.obs

    def image(self, key):
        # The replay has no recorder and the API's frame callback discards this.
        return None


class _SilentLog:
    def frame(self, image):
        pass

    def call(self, *args):
        pass


@dataclass(frozen=True)
class PathSpec:
    variant: str = "direct"
    clear_m: float | None = None

    def __post_init__(self):
        if self.variant == "direct" and self.clear_m is None:
            return
        if (self.variant in ("clear", "fallback", "bench1", "bench2")
                and self.clear_m is not None and np.isfinite(self.clear_m)):
            return
        raise ValueError(f"Invalid approach path: {self.variant}, clear_m={self.clear_m}")


def _stabilize(api, episode):
    backend = api.backend
    nominal = adjust_action_coord(api.player.get_idle_action_np())
    dr = episode.get("dr")
    if not dr:
        action = nominal
    elif len(episode.get("reset_check", [])) > 1:
        # Every redraw resets the articulation. Replay the final draw and keep
        # the original approach offsets, just as runner does.
        from utils.domain_randomization import add_idle_action_noise
        from openarm_agent.runtime.reset_pose import right_idle
        import torch

        redraw_seed = 1_000_000 + 10 * episode["seed"] + len(episode["reset_check"]) - 1
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(redraw_seed)
            noisy = add_idle_action_noise(torch.tensor(nominal, dtype=torch.float64)[None])[0].numpy()
        action = right_idle(noisy, nominal)
    else:
        action = nominal + np.asarray(dr["idle_delta"])
    for _ in range(STABILIZATION_STEPS):
        backend.step(action)
    api._sync_from_obs()


def _historical_approach(api, args, spec):
    motion = _motion_api()
    obs = motion.with_object_poses(api.backend.obs, args["object_poses"])
    waypoints, _ = motion.run_skill_sequence(
        obs, [args["skill"]], dict(api.poses), api.task, args["pose_offsets"],
        include_initial_waypoint=False,
    )
    approach = waypoints[0]
    final = {**api.poses, **motion._extract_final_poses([approach])}
    if spec.variant == "bench1":
        path = motion.clear_path(api.poses, final, "left", spec.clear_m)
        points = [api._waypoint(api.poses), *map(api._waypoint, path), approach]
        names = ("vertical", "over", "descend")[-(len(points) - 1):]
        counts = [len(api.plan_actions([start, end])) for start, end in zip(points, points[1:])]
        boundaries = dict(zip(np.cumsum(counts), names))
        actions = api.plan_actions(points)
        legs = []
        for index, action in enumerate(actions, 1):
            api.backend.step(action)
            if index in boundaries:
                legs.append({"leg": boundaries[index], "joints": api._left_arm_joints()})
        steps = len(actions)
    else:
        via = args["via"]
        back = {**api.poses, "left_eef_pos": via["pos"], "left_eef_quat": via["quat"]}
        over = motion.clear_path(back, final, "left", spec.clear_m)[-1]
        prev = api._waypoint(api.poses)
        steps, legs = 0, []
        for name, point in (("back", api._waypoint(back)), ("over", api._waypoint(over)), ("descend", approach)):
            steps += api._play([prev, point], settle_steps=0)
            legs.append({"leg": name, "joints": api._left_arm_joints()})
            prev = point
    api.poses = final
    return {**api._reach_error("left"), "steps": steps, "legs": legs}


def replay_approach(episode_row, calls_rows, path_spec):
    """Replay one seed. Recorded approach outcomes and measured joints are labels only."""
    motion = _motion_api()
    calls = [row for row in calls_rows if row["seed"] == episode_row["seed"]]
    approach_index = next(i for i, row in enumerate(calls) if row["fn"] == "run_skill_to_approach")
    args = calls[approach_index]["args"]
    perceived = args["object_poses"]
    scene = {**episode_row["objects"], **perceived}
    backend = KinematicBackend(scene)
    api = motion.RoboAPI(backend, _SilentLog())
    _stabilize(api, episode_row)

    moves = [c["args"]["target"] for c in calls[:approach_index]
             if c["fn"] == "move_hand" and c["args"]["side"] == "left"]
    away = moves[0]
    idle = moves[1] if len(moves) > 1 else {"pos": np.asarray(away["pos"]) - LOOK_AWAY, "quat": away["quat"]}
    backend.phase = "look_away"
    away_result = api.move_hand("left", away)
    backend.mug_cylinder = (np.asarray(perceived["mug"]["pos"][:2]), perceived["_deploy"]["mug"]["z_top"])
    legs = [{"leg": "look_away", **away_result, "joints": api._left_arm_joints()}]
    if path_spec.variant in ("bench1", "bench2"):
        backend.phase = "approach"
        result = _historical_approach(api, args, path_spec)
        legs.extend(result.get("legs", []))
    else:
        backend.phase = "look_back"
        back = api.move_hand("left", idle)
        legs.append({"leg": "look_back", **back, "joints": api._left_arm_joints()})
        backend.phase = "approach"
        skill_args = {key: args[key] for key in ("skill", "continuation", "pose_offsets", "object_poses")}
        result = api.run_skill_to_approach(**skill_args, clear_m=path_spec.clear_m)
        legs.extend(result.get("legs", []))
        if path_spec.clear_m is None:
            legs.append({"leg": "direct", "joints": api._left_arm_joints()})
    primary_reached = result["reached"]
    fallback_used = path_spec.variant == "fallback" and not primary_reached
    if fallback_used:
        backend.phase = "fallback_back"
        back = api.move_hand("left", idle)
        legs.append({"leg": "fallback_back", **back, "joints": api._left_arm_joints()})
        backend.phase = "fallback_direct"
        result = api.run_skill_to_approach(**skill_args)
        legs.append({"leg": "fallback_direct", "joints": api._left_arm_joints()})

    return {
        **result,
        "fallback_used": fallback_used,
        "primary_reached": primary_reached,
        "physics_steps": backend.physics_steps,
        "joint_limit_hits": backend.joint_limit_hits,
        "final_joints": {name: float(backend.q[i]) for name, i in zip(ARM_JOINTS, backend._left)},
        "min_clearance_m": backend.min_clearance_m,
        "contact": bool(backend.min_clearance_m <= 0),
        "closest_contact": backend.closest_contact,
        "legs": legs,
        "solve_failures": backend.solve_failures,
    }


def approach_check(graph, seeds_data):
    """Return graph gate issues for an iterable of (episode row, call rows) pairs.

    The M4 bench supplies the reset draws, pose estimates, and look commands.
    The candidate graph supplies the approach path and its optional fallback.
    """
    nodes = {node["id"]: node for node in graph["nodes"]}
    pick = nodes.get("approach_pick")
    if pick is None:
        return []
    clear_m = pick["args"].get("clear_m")
    fallback = any(
        edge["src"] == "approach_pick" and edge["on"] == "missed"
        and nodes.get(edge["dst"], {}).get("op") == "skill_approach"
        and nodes[edge["dst"]]["args"].get("from_idle")
        and nodes[edge["dst"]]["args"].get("clear_m") is None
        for edge in graph["edges"]
    )
    if clear_m is None:
        spec = PathSpec()
    else:
        spec = PathSpec("fallback" if fallback else "clear", float(clear_m))

    misses, contacts, limits, unreachable = [], [], set(), []
    for episode, calls in seeds_data:
        result = replay_approach(episode, calls, spec)
        seed = episode["seed"]
        if not result["reached"]:
            # Kinematic limit (unreachable): the v1 straight approach misses too. Labeled, never held against an
            # edit (OpenArm rule: reach-limit seeds are labeled, not chased).
            if spec.variant != "direct" and not replay_approach(episode, calls, PathSpec())["reached"]:
                unreachable.append(seed)
            else:
                misses.append(seed)
                limits.update(joint for joint, _ in result["joint_limit_hits"])
        if result["contact"]:
            contacts.append(seed)
    if spec.variant == "direct":  # the baseline itself: its misses are the kinematic limits
        unreachable, misses = misses, []

    issues = []
    approach_check.last_unreachable = sorted(unreachable)
    if misses:
        names = ", ".join(name.removeprefix("openarm_left_") for name in sorted(limits))
        issues.append(f"kinematics: approach misses on seeds {sorted(misses)} (joint limit {names or 'none observed'})")
    if contacts:
        issues.append(f"kinematics: hand contacts the mug on seeds {sorted(contacts)}")
    return issues
