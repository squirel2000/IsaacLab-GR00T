"""Per-episode sidecar of the task runner (Packing M1.3): what the object-centric analysis of M2 reads.

- ``flow_waypoints`` computes a task flow's waypoints exactly as gr00t_script's FlowTrajectoryGenerator does, and
  labels each one with its flow step plus every skill's phase poses (approach / target / leave ... in world).
- ``EpisodeTrace`` samples each env step (as a backend observer): commanded action, actual EEF poses, object poses,
  joint positions; optionally writes a head | wrist video.

Poses are kept in the simulator's quaternion order (runtime/quat.py); the sidecar names the order.
"""

import json
from pathlib import Path

import numpy as np

from openarm_agent import GR00T_SCRIPT_ROOT  # noqa: F401  (puts gr00t_script on sys.path)
from openarm_agent.runtime import quat
from openarm_agent.runtime.run_log import to_jsonable

EEF_KEYS = ("left_eef_pos", "left_eef_quat", "right_eef_pos", "right_eef_quat")


def _np(value) -> np.ndarray:
    value = getattr(value, "torch", value)
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    return np.asarray(value.numpy() if hasattr(value, "numpy") else value, dtype=float)


def collector_initial_poses(obs) -> dict:
    """The collector's start poses for a flow: measured EEF poses, both hands open (data_collect_agent.py:573-576)."""
    from utils.trajectory_player import TrajectoryPlayer

    data = TrajectoryPlayer.extract_task_specific_obs_data(obs)
    return {
        "left_eef_pos": data["left_eef_pos"], "left_eef_quat": data["left_eef_quat"], "left_grasp_active": False,
        "right_eef_pos": data["right_eef_pos"], "right_eef_quat": data["right_eef_quat"], "right_grasp_active": False,
    }


def flow_waypoints(obs, flow, initial_poses, env_task, pose_offsets) -> tuple[list, list[dict]]:
    """Waypoints of a whole flow plus one label per waypoint: {"step", "index"} (index within its step).

    Chains run_skill_sequence one flow step at a time, the same chaining its own loop does, so the waypoints equal
    FlowTrajectoryGenerator(obs, initial_poses, pose_offsets, env_task, task_index).generate().
    """
    from utils.trajectory_generators import run_skill_sequence

    waypoints, poses = run_skill_sequence(obs, [], initial_poses, env_task, pose_offsets)
    labels = [{"step": "start", "index": i} for i in range(len(waypoints))]
    for step in flow:
        step_wps, poses = run_skill_sequence(obs, [step], poses, env_task, pose_offsets, include_initial_waypoint=False)
        labels += [{"step": step, "index": i} for i in range(len(step_wps))]
        waypoints += step_wps
    return waypoints, labels


def skill_phase_poses(obs, flow, env_task, pose_offsets) -> dict:
    """World phase poses (approach / target / leave / pre_target ...) of every object skill in the flow, per hand."""
    from utils.skills import UnifiedPickPlaceSkill
    from utils.trajectory_generators import _is_move_skill, _skill_config

    out = {}
    for step in flow:
        config = _skill_config(step, env_task) if isinstance(step, str) else None
        if config is None or _is_move_skill(config):
            continue
        skill = UnifiedPickPlaceSkill(obs=obs, skill_name=step, skill_config=config, initial_poses=None,
                                      pose_offsets=pose_offsets)
        out[step] = {
            side: {"object": config[side]["object"], "action": config[side]["action"],
                   "poses": {phase: np.concatenate([np.asarray(p, float) for p in pose]) for phase, pose in phases.items()}}
            for side, phases in skill.poses.items() if phases and side in config
        }
    return out


class HandBodies:
    """World poses of one hand's bodies (body names starting with "R_" / "L_"), read from the articulation each step.

    Packing M2.3: fingertip geometry at the pinch (the kinematic URDF used offline has no finger links). A read of the
    physics state only; it does not change the simulation. Positions are world frame; ``origin`` is the env origin.
    """

    def __init__(self, robot, prefix: str, origin, env_index: int = 0):
        names = list(robot.body_names)
        self.env_index = int(env_index)
        self.ids = [i for i, name in enumerate(names) if name.startswith(prefix)]
        self.names = tuple(names[i] for i in self.ids)
        self.origin = np.asarray(origin, dtype=float)
        self._data = robot.data
        if not self.ids:
            raise ValueError(f"no bodies with prefix {prefix!r}")

    @classmethod
    def of(cls, env, hand: str, env_index: int = 0) -> "HandBodies":
        scene = env.scene
        return cls(scene["robot"], "R_" if hand == "right" else "L_", _np(scene.env_origins)[env_index], env_index)

    def read(self) -> tuple[np.ndarray, np.ndarray]:
        i = self.env_index
        return _np(self._data.body_pos_w)[i, self.ids], _np(self._data.body_quat_w)[i, self.ids]


class EpisodeTrace:
    """Backend observer: one row per env step. ``objects`` maps a name to its scene_obs key."""

    def __init__(self, objects: dict, video_path: str | Path | None = None,
                 video_keys: tuple = ("rgb_image", "wrist_R_image"), fps: int = 30, hand_bodies: HandBodies | None = None):
        self.objects = dict(objects)
        self.rows = {key: [] for key in ("action", *EEF_KEYS, "joint_pos", *(f"{n}_pose" for n in self.objects))}
        self.hand_bodies = hand_bodies
        if hand_bodies is not None:
            self.rows.update(hand_body_pos=[], hand_body_quat=[])
        self.video_path = Path(video_path) if video_path else None
        self.video_keys = video_keys
        self.fps = fps
        self._writer = None

    def on_step(self, obs, action):
        robot, scene = obs["robot_obs"], obs["scene_obs"]
        self.rows["action"].append(np.asarray(action, dtype=float).copy())
        for key in EEF_KEYS:
            self.rows[key].append(_np(robot[key])[0])
        self.rows["joint_pos"].append(_np(robot["robot_joint_pos"])[0])
        for name, key in self.objects.items():
            self.rows[f"{name}_pose"].append(_np(scene[key])[0])
        if self.hand_bodies is not None:
            pos, rot = self.hand_bodies.read()
            self.rows["hand_body_pos"].append(pos)
            self.rows["hand_body_quat"].append(rot)
        if self.video_path is not None:
            self._write_frame(robot)

    def _write_frame(self, robot):
        frames = [_np(robot[k])[0][..., :3] for k in self.video_keys]
        frame = np.ascontiguousarray(np.concatenate(frames, axis=1), dtype=np.uint8)
        if self._writer is None:
            import imageio.v2 as imageio

            self.video_path.parent.mkdir(parents=True, exist_ok=True)
            self._writer = imageio.get_writer(str(self.video_path), fps=self.fps, codec="libx264", quality=7,
                                              macro_block_size=1)
        self._writer.append_data(frame)

    def __len__(self):
        return len(self.rows["action"])

    def close(self):
        if self._writer is not None:
            self._writer.close()
            self._writer = None

    def save(self, path: str | Path) -> str:
        self.close()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {key: np.asarray(rows, dtype=np.float32) for key, rows in self.rows.items() if rows}
        if self.hand_bodies is not None:
            arrays.update(hand_body_names=np.array(self.hand_bodies.names),
                          env_origin=np.asarray(self.hand_bodies.origin, dtype=np.float32))
        np.savez_compressed(path, quat_order=np.array(quat.SIM_QUAT_ORDER), **arrays)
        return str(path)


def dr_record(params: dict | None) -> dict | None:
    """The JSON-safe part of dr.sample_episode_params(): pose offsets and the obs delay in steps.

    (obs_delay_info carries a deque buffer when the delay is > 0, which is runtime state, not a draw.)
    """
    if params is None:
        return None
    delay = params.get("obs_delay_info") or {}
    return {"pose_offsets": params.get("pose_offsets"), "obs_delay_steps": int(delay.get("delay", 0))}


def write_sidecar(path: str | Path, record: dict) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable({"quat_order": quat.SIM_QUAT_ORDER, **record}), indent=1))
    return str(path)
