"""Synchronized finite grasp episodes over the existing ManagerBasedRLEnv.

Import/construct only after AppLauncher. Pink solves IK on CPU per env;
large N is a performance experiment, not an assumed 1k-env capability.
Episode boundaries are terminal (no timeout bootstrap into another mug).
"""

import numpy as np
import torch
from scipy.spatial.transform import Rotation
from rsl_rl.env import VecEnv
from tensordict import TensorDict

from openarm_agent.runtime.action_coord import adjust_action_coord
from openarm_agent.runtime.reset_pose import right_idle
from openarm_agent.rl_grasp.base_plan import HORIZON, TASK, build_pick, build_perturbation, obs_slice
from openarm_agent.rl_grasp.residual import apply_residual
from openarm_agent.rl_grasp import rewards as R
from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG
from utils import domain_randomization as dr
from utils.trajectory_player import TrajectoryPlayer


def configure_cfg(cfg):
    """Remove cameras and dependent image terms on this cfg instance only.

    Keep the zed_camera rigid body: inherited reset events randomize it.
    AppLauncher enables cameras before parsing so that body's cfg exists.
    The viewport supplies one recording stream, independent of N sensors.
    """
    from isaaclab.sensors import CameraCfg

    cameras = {name for name, value in vars(cfg.scene).items() if isinstance(value, CameraCfg)}
    for name in cameras:
        setattr(cfg.scene, name, None)
    for group in vars(cfg.observations).values():
        if not hasattr(group, "__dict__"):
            continue
        for name, term in list(vars(group).items()):
            params = getattr(term, "params", {})
            sensor = params.get("sensor_cfg")
            if (getattr(getattr(term, "func", None), "__name__", "") == "image"
                    or getattr(sensor, "name", None) in cameras):
                setattr(group, name, None)
    cfg.terminations = None
    cfg.scene.robot.init_state.joint_pos.setdefault("L_thumb_cmc_yaw", 1.05)
    cfg.scene.robot.init_state.joint_pos.setdefault("R_thumb_cmc_yaw", 1.05)
    cfg.viewer.env_index = 0
    cfg.viewer.resolution = (640, 480)
    # Isaac Lab's default (1,1,1) perspective, pulled in to 0.8 m from the mug-bottle midpoint (env frame, seed 7001
    # reset): hand, mug and bottle stay in view through grasp and perturbation (cam_probe 2026-11-16; the default
    # 7.5 m eye shows a speck, an over-shoulder eye hid the grasp behind the forearm).
    cfg.viewer.origin_type = "env"
    cfg.viewer.eye = (0.764, 0.468, 1.095)
    cfg.viewer.lookat = (0.302, 0.006, 0.633)
    return cfg


class KinematicsOnlyRobotWrapper:
    """Stand-in for pinocchio's RobotWrapper inside Isaac Lab's Pink IK: the model only, no meshes.

    The Pink action builds one controller per env, and each RobotWrapper.BuildFromURDF(urdf, mesh_path) loads the
    collision and visual meshes: 1.9 GB per env (48 envs -> 57 GB RSS + swap).
    PinkKinematicsConfiguration reads only model, data and q0, and these FrameTask/posture/damping tasks never use
    geometry, so the IK solution is unchanged.
    """

    @staticmethod
    def BuildFromURDF(filename, package_dirs=None, *args, **kwargs):  # noqa: N802 (pinocchio's name)
        import pinocchio as pin
        from pinocchio.robot_wrapper import RobotWrapper

        return RobotWrapper(pin.buildModelFromUrdf(filename))


def kinematics_only_pink():
    """Patch the RobotWrapper name Pink's configuration module uses (runtime only; no Isaac Lab file changes)."""
    from isaaclab.controllers.pink_ik import pink_kinematics_configuration

    pink_kinematics_configuration.RobotWrapper = KinematicsOnlyRobotWrapper


def actor_obs(data, joints, mug_pos, mug_quat, last_residual, t, horizon):
    """The deployable actor observation (29): left EEF pose, left hand joints, mug pose relative to the EEF (the
    mug pose the base aims at), last applied residual, phase. Shared by training (GraspEnv) and R3 deployment."""
    rel_pos, rel_quat = R.relative_pose(data["left_eef_pos"], data["left_eef_quat"], mug_pos, mug_quat)
    return np.concatenate([data["left_eef_pos"], data["left_eef_quat"], joints, rel_pos, rel_quat,
                           last_residual, [t / horizon]])


def add_physics_dr(cfg):
    """R2 (plan 3.5): mug friction 0.5-1.2 and mass x0.7-1.3, redrawn every reset. Training only; benchmarks keep
    the nominal mug so they stay comparable with p45/R0/R1."""
    import isaaclab.envs.mdp as mdp
    from isaaclab.managers import EventTermCfg, SceneEntityCfg

    cfg.events.mug_material = EventTermCfg(func=mdp.randomize_rigid_body_material, mode="reset", params={
        "asset_cfg": SceneEntityCfg("mug"), "static_friction_range": (0.5, 1.2),
        "dynamic_friction_range": (0.5, 1.2), "restitution_range": (0.0, 0.0), "num_buckets": 64,
        "make_consistent": True})
    cfg.events.mug_mass = EventTermCfg(func=mdp.randomize_rigid_body_mass, mode="reset", params={
        "asset_cfg": SceneEntityCfg("mug"), "mass_distribution_params": (0.7, 1.3), "operation": "scale"})
    return cfg


def make_env(num_envs, device, physics_dr=False):
    """Isaac imports stay behind the launcher boundary."""
    import gymnasium as gym
    from isaaclab_tasks.utils import parse_env_cfg

    kinematics_only_pink()
    cfg = configure_cfg(parse_env_cfg(TASK, device=device, num_envs=num_envs))
    if physics_dr:
        add_physics_dr(cfg)
    return gym.make(TASK, cfg=cfg, render_mode="rgb_array").unwrapped


class GraspEnv(VecEnv):
    def __init__(self, env, seed=0, obs_mode="gt", residual_scale=1.0, horizon=HORIZON,
                 fixed_errors=None, amp_m=0.03, amp_deg=10.0, log=None, record_every=0, auto_reset=True,
                 right_idle_fix=True, decision_every=1, yaw_err_deg=0.0, tilt_weight=0.0, in_hand_weight=0.0):
        if obs_mode not in ("gt", "perceived"):
            raise ValueError("obs_mode must be gt or perceived")
        if not 0 <= residual_scale <= 1 or horizon <= 0:
            raise ValueError("residual_scale must be in [0,1] and horizon positive")
        if decision_every < 1 or horizon % decision_every:
            raise ValueError("horizon must be a multiple of decision_every")
        if fixed_errors is not None and len(fixed_errors) != env.num_envs:
            raise ValueError("fixed_errors needs one (magnitude_mm, direction_rad) per env")
        self.env, self.cfg, self.device = env, env.cfg, env.device
        # The policy holds each residual for decision_every sim steps: white per-step exploration noise at the
        # control rate knocked every grasp out (R1 smoke, 0/8 at alpha 1), and 1200 decisions dilute the credit
        # of the sparse end reward. max_episode_length counts decisions (rsl_rl), horizon counts sim steps.
        self.horizon, self.decision_every = horizon, decision_every
        self.num_envs, self.num_actions, self.max_episode_length = env.num_envs, 8, horizon // decision_every
        self.obs_mode, self.residual_scale = obs_mode, residual_scale
        self.seed, self.fixed_errors = seed, fixed_errors
        self.auto_reset = auto_reset
        # Off only to reproduce grasp_bench, which ran before the P4b right-idle fix (R0 parity).
        self.right_idle_fix = right_idle_fix
        self.amp_m, self.amp_deg = amp_m, amp_deg
        # R2: perceived handle angle error (+-yaw_err_deg, base and perceived actor obs) and pick-tilt penalty.
        self.yaw_err_deg, self.tilt_weight = yaw_err_deg, tilt_weight
        self.in_hand_weight = in_hand_weight  # R2b: keep the base skill's mug-in-hand pose
        # Diagnosis only (bench_residual --mug_delta): (dx m, dy m, dyaw deg) applied to the mug right after reset.
        self.mug_delta = None
        self.log, self.record_every, self.episode_index = log, record_every, 0
        self.episode_length_buf = torch.zeros(self.num_envs, dtype=torch.long, device=self.device)
        self.hand_names = list(env.action_manager._terms["arm_action_cfg"].cfg.hand_joint_names)
        self.left_hand = [i for i, name in enumerate(self.hand_names) if name.startswith("L_")]
        robot = env.scene["robot"]
        self.left_joint_ids = [robot.joint_names.index(self.hand_names[i]) for i in self.left_hand]
        # Source inspection found no ContactSensor in this scene or its base.
        # No sensors are added and no guessed proximity/contact signal is used.
        self.obs, _ = env.reset()
        self.idle = np.asarray([TrajectoryPlayer(env, obs_slice(self.obs, i), **TRAJECTORY_PLAYER_CONFIG)
                                .get_idle_action_np() for i in range(self.num_envs)])
        self.last_rows = []
        self.reset(seed)

    def _data(self, index):
        return TrajectoryPlayer.extract_task_specific_obs_data(obs_slice(self.obs, index))

    def _rel(self, data):
        return R.relative_pose(data["left_eef_pos"], data["left_eef_quat"], data["mug_pos"], data["mug_quat"])

    def _frame(self):
        if self.recording:
            self.log.frame(self.env.render())

    def _step_base(self, actions):
        adjusted = np.asarray([adjust_action_coord(action) for action in actions])
        self.obs, _, terminated, truncated, _ = self.env.step(torch.as_tensor(adjusted, device=self.device, dtype=torch.float32))
        if bool((terminated | truncated).any()):
            raise RuntimeError("underlying env terminated despite cfg.terminations=None")
        self._frame()

    def reset(self, seed=None):
        """Draw collector DR before reset, then reseed reset, as p45 does.

        N=1 reproduces RNG ordering. N>1 uses independent skill/idle draws;
        Isaac's batched reset draws are not equivalent to N serial resets.
        """
        seed = self.seed + self.episode_index * self.num_envs if seed is None else int(seed)
        self.episode_seed = seed
        idle, offsets = [], []
        for i in range(self.num_envs):
            torch.manual_seed(seed + i)
            np.random.seed(seed + i)
            nominal = adjust_action_coord(self.idle[i])
            noisy = dr.add_idle_action_noise(torch.tensor(nominal, dtype=torch.float64)[None])[0].numpy()
            idle.append(right_idle(noisy, nominal) if self.right_idle_fix else noisy)
            offsets.append(dr.sample_episode_params()["pose_offsets"])
        torch.manual_seed(seed)
        np.random.seed(seed)
        self.obs, _ = self.env.reset(seed=seed)
        if self.mug_delta is not None:
            self._move_mug(*self.mug_delta)
        self.recording = bool(self.log and self.record_every and self.episode_index % self.record_every == 0)
        if self.recording:
            self.log.begin_episode(seed, iteration=self.episode_index)
        for _ in range(30):
            # Already adjusted before DR, exactly like sample_dr/p45.
            self.obs, _, _, _, _ = self.env.step(torch.as_tensor(np.asarray(idle), device=self.device, dtype=torch.float32))
            self._frame()
        self.t = 0
        self.episode_length_buf.zero_()
        self.last_residual = np.zeros((self.num_envs, 8))
        rng = np.random.default_rng(seed + 100_000)
        self.errors = list(self.fixed_errors) if self.fixed_errors is not None else list(zip(
            rng.uniform(0, 10, self.num_envs), rng.uniform(0, 2 * np.pi, self.num_envs)))
        self.error_vectors = np.array([[mm / 1000 * np.cos(angle), mm / 1000 * np.sin(angle), 0]
                                       for mm, angle in self.errors])
        # Drawn after the position errors so R1-style runs keep the same error sequence.
        self.yaw_errors = (np.deg2rad(rng.uniform(-self.yaw_err_deg, self.yaw_err_deg, self.num_envs))
                           if self.yaw_err_deg else np.zeros(self.num_envs))
        self.plans, self.players, self.records = [], [], []
        for i in range(self.num_envs):
            data = self._data(i)
            mug = {"pos": data["mug_pos"] + self.error_vectors[i], "quat": self._perceived_quat(i, data["mug_quat"])}
            player = TrajectoryPlayer(self.env, obs_slice(self.obs, i), **TRAJECTORY_PLAYER_CONFIG)
            plan = build_pick(obs_slice(self.obs, i), player, mug, offsets[i])
            plan.padded(self.horizon)  # validate, never silently truncate
            self.players.append(player)
            self.plans.append(plan)
            self.records.append({"z0": float(data["mug_pos"][2]), "pos0": data["mug_pos"].copy(),
                                 "axes": {}, "active": True, "pushed": 0.0, "close_in_hand": False,
                                 "lift": 0.0, "residual_l2": 0.0, "lift_stability": 0.0})
        return self.get_observations()

    def _move_mug(self, dx, dy, dyaw_deg):
        """Shift/turn every env's mug in place (world frame) before the idle settle steps."""
        mug = self.env.scene["mug"]
        pose = mug.data.root_state_w[:, :7].clone()
        pose[:, 0] += dx
        pose[:, 1] += dy
        q = pose[:, 3:7].cpu().numpy()[:, [1, 2, 3, 0]]
        q = (Rotation.from_euler("z", dyaw_deg, degrees=True) * Rotation.from_quat(q)).as_quat()[:, [3, 0, 1, 2]]
        pose[:, 3:7] = torch.as_tensor(q, dtype=pose.dtype, device=pose.device)
        mug.write_root_pose_to_sim(pose)
        mug.write_root_velocity_to_sim(torch.zeros((len(pose), 6), dtype=pose.dtype, device=pose.device))

    def _perceived_quat(self, i, quat):
        """World-z rotation by the env's yaw error (wxyz); exact passthrough at zero for R0/R1 parity."""
        if not self.yaw_errors[i]:
            return quat
        rot = Rotation.from_rotvec([0, 0, self.yaw_errors[i]]) * Rotation.from_quat(np.asarray(quat)[[1, 2, 3, 0]])
        return rot.as_quat()[[3, 0, 1, 2]]

    def get_observations(self):
        actor, critic = [], []
        joints = self.env.scene["robot"].data.joint_pos[:, self.left_joint_ids].detach().cpu().numpy()
        mug_vel = self.env.scene["mug"].data.root_vel_w.detach().cpu().numpy()
        for i in range(self.num_envs):
            data = self._data(i)
            if self.obs_mode == "perceived":
                perceived, perceived_quat = data["mug_pos"] + self.error_vectors[i], self._perceived_quat(i, data["mug_quat"])
            else:
                perceived, perceived_quat = data["mug_pos"], data["mug_quat"]
            a = actor_obs(data, joints[i], perceived, perceived_quat, self.last_residual[i], self.t, self.horizon)
            gt_pos, gt_quat = self._rel(data)
            actor.append(a)
            critic.append(np.concatenate([a, data["mug_pos"], data["mug_quat"], mug_vel[i],
                                          # error vector z (always 0) carries the yaw error: same critic width as R1
                                          gt_pos, gt_quat, [*self.error_vectors[i][:2], self.yaw_errors[i]]]))
        return TensorDict({"actor": torch.as_tensor(np.asarray(actor), device=self.device, dtype=torch.float32),
                           "critic": torch.as_tensor(np.asarray(critic), device=self.device, dtype=torch.float32)},
                          batch_size=[self.num_envs])

    def step(self, actions):
        """One policy decision: the same residual for decision_every sim steps, rewards summed."""
        residual = actions.detach().cpu().numpy().clip(-1, 1)
        total = np.zeros(self.num_envs)
        for _ in range(self.decision_every):
            reward, done, extras = self._sim_step(residual.copy())
            total += reward
            if done:
                break
        if done:
            self.episode_index += 1
            obs = self.reset() if self.auto_reset else self.get_observations()
        else:
            obs = self.get_observations()
        return obs, torch.as_tensor(total, device=self.device, dtype=torch.float32), torch.full(
            (self.num_envs,), done, device=self.device, dtype=torch.long), extras

    def _sim_step(self, residual):
        if self.t >= self.horizon:
            raise RuntimeError("reset required after terminal step")
        base = np.asarray([plan.actions[min(self.t, len(plan.actions) - 1)] for plan in self.plans])
        # Once a grasp drops, p45 stops commanding perturbations. Hold its
        # last base command and disable residuals through synchronized padding.
        for i, record in enumerate(self.records):
            if not record["active"]:
                base[i] = record["hold"]
                residual[i] = 0
        applied = apply_residual(base, residual, self.residual_scale, self.hand_names)
        self._step_base(applied)
        self.t += 1
        self.episode_length_buf[:] = self.t
        self.last_residual = residual * self.residual_scale
        reward = R.residual_penalty(self.last_residual, self.horizon)
        for i, record in enumerate(self.records):
            record["residual_l2"] += float(reward[i])
            if not record["active"]:
                continue
            plan, data = self.plans[i], self._data(i)
            rise = float(data["mug_pos"][2]) - record["z0"]
            tilt = float(R.tilt_deg(data["mug_quat"]))
            if self.t <= plan.close_start:
                record["pushed"] = max(record["pushed"], float(np.linalg.norm(data["mug_pos"] - record["pos0"])))
            if self.t == plan.close_end:
                record["close_in_hand"] = rise >= R.IN_HAND_M and tilt <= R.UPRIGHT_MAX_TILT_DEG
                record["close_reference"] = self._rel(data)
            if plan.close_end < self.t <= plan.pick_end and "close_reference" in record:
                metrics = R.axis_metrics(record["close_reference"], self._rel(data), rise)
                stability = R.lift_stability_penalty(metrics, plan.pick_end - plan.close_end)
                reward[i] += stability
                record["lift_stability"] += stability
            if self.t == plan.pick_end:
                record.update(pick_rise=rise, pick_tilt=tilt, reference=self._rel(data))
                if rise >= R.IN_HAND_M and tilt <= R.UPRIGHT_MAX_TILT_DEG:
                    plan = build_perturbation(plan, self.players[i], data["left_eef_pos"], data["left_eef_quat"],
                                              self.amp_m, self.amp_deg)
                    plan.padded(self.horizon)
                    self.plans[i] = plan
                else:
                    record.update(active=False, hold=base[i].copy())
            elif plan.lift_end and self.t == plan.lift_end:
                record["lift"] = rise
            elif plan.axis_ends:
                for axis, end in plan.axis_ends.items():
                    if self.t == end:
                        record["axes"][axis] = R.axis_metrics(record["reference"], self._rel(data), rise)
                        if rise < R.HELD_MIN_RISE_M or axis == "yaw":
                            record.update(active=False, hold=base[i].copy())
        done = self.t == self.horizon
        extras = {}
        if done:
            rows, success, totals = [], [], []
            for i, record in enumerate(self.records):
                if "pick_rise" not in record:
                    raise RuntimeError("horizon ended before pick")
                ok, row, terms = R.evaluate(record["pick_rise"], record["pick_tilt"], record["lift"],
                                             record["axes"], record["pushed"], record["close_in_hand"],
                                             tilt_weight=self.tilt_weight, grasp_rel=record["reference"],
                                             in_hand_weight=self.in_hand_weight)
                reward[i] += sum(terms.values())
                terms["residual_l2"] = record["residual_l2"]
                terms["lift_stability"] = record["lift_stability"]
                rel_pos, rel_quat = record["reference"]
                row.update(seed=self.episode_seed + i,
                           error_mm=float(self.errors[i][0]), error_dir_deg=float(np.degrees(self.errors[i][1])),
                           yaw_err_deg=round(float(np.degrees(self.yaw_errors[i])), 2),
                           grasp_rel_pos_mm=(rel_pos * 1000).round(2).tolist(),
                           grasp_rel_rotvec_deg=np.rad2deg(Rotation.from_quat(rel_quat[[1, 2, 3, 0]]).as_rotvec()).round(2).tolist())
                rows.append(row)
                success.append(ok)
                totals.append(terms)
            self.last_rows = rows
            reward_terms = {key: torch.tensor([v[key] for v in totals]) for key in totals[0]}
            extras = {"episode": {"success_rate": torch.tensor(success, dtype=torch.float32),
                                    **{f"reward/{key}": value for key, value in reward_terms.items()}},
                      "success": torch.tensor(success, dtype=torch.bool), "reward_terms": reward_terms,
                      "rows": rows, "error_mm": [v[0] for v in self.errors],
                      "error_dir": [v[1] for v in self.errors]}
            if self.recording:
                self.log.end_episode(success[0], **rows[0])
        return reward, done, extras

    def close(self):
        self.env.close()
