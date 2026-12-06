"""R3: the trained grasp residual inside RoboAPI, as a drop-in for run_skills([pick]) (RepairTools.skill_pick).

Same residual contract as GraspEnv: the skill's waypoints are interpolated once (unadjusted), the policy decides
every decision_every steps from the deployable observation (actor_obs: the mug pose the skill aims at, never the
simulator's), apply_residual adds the bounded correction, adjust_action_coord is applied once at the step.
Import/construct only after AppLauncher.
"""

import numpy as np
import torch

from openarm_agent.runtime.action_coord import adjust_action_coord
from openarm_agent.rl_grasp.grasp_env import actor_obs
from openarm_agent.rl_grasp.residual import apply_residual

ACTOR_DIM, CRITIC_DIM, NUM_ACTIONS = 29, 52, 8


def load_policy(checkpoint, device):
    """(inference policy, checkpoint infos). rsl_rl needs an env for shapes only; the stub supplies them."""
    from rsl_rl.env import VecEnv
    from rsl_rl.runners import OnPolicyRunner
    from tensordict import TensorDict

    from openarm_agent.rl_grasp.ppo import runner_cfg

    infos = torch.load(checkpoint, map_location="cpu", weights_only=False)["infos"]

    class ShapeEnv(VecEnv):
        num_envs, num_actions = 1, NUM_ACTIONS
        max_episode_length = infos["horizon"] // infos["decision_every"]

        def __init__(self):
            self.device, self.cfg = device, {}
            self.episode_length_buf = torch.zeros(1, dtype=torch.long, device=device)

        def get_observations(self):
            return TensorDict({"actor": torch.zeros(1, ACTOR_DIM, device=device),
                               "critic": torch.zeros(1, CRITIC_DIM, device=device)}, batch_size=[1])

        def step(self, actions):
            raise RuntimeError("shape-only env")

    env = ShapeEnv()
    runner = OnPolicyRunner(env, infos.get("runner_cfg", runner_cfg(env.max_episode_length)), device=device)
    runner.load(checkpoint, load_optimizer=False)
    return runner.get_inference_policy(device=device), infos


class ResidualGrasp:
    def __init__(self, checkpoint, device, in_hand_offset_m=None):
        self.checkpoint = str(checkpoint)
        # Mug-in-EEF position of this residual's grasps minus the base skill's (from the grasp benchmark); the
        # recovery place skill subtracts it (RepairTools._place_compensation). None = no compensation.
        self.in_hand_offset_m = None if in_hand_offset_m is None else np.asarray(in_hand_offset_m, float)
        self.device = device
        self.policy, infos = load_policy(checkpoint, device)
        self.alpha = float(infos.get("alpha", 1.0))
        self.horizon, self.decision_every = int(infos["horizon"]), int(infos["decision_every"])
        self.obs_mode = infos.get("obs_mode")

    def run(self, api, skill, mug_pose, pose_offsets=None, continuation=True, pick_monitor=None):
        """Play `skill` (a pick) toward mug_pose with the residual; returns run_skills-like info.

        Afterwards api.poses carries the last *applied* left EEF command (base + residual), so the next skill
        starts where the hand was driven, not 2 cm away. Finger residuals end with the pick: later skills
        command the stored grasp pattern.
        """
        import time

        from utils.trajectory_generators import run_skill_sequence

        from openarm_agent.runtime.robo_api import CAMERAS, with_object_poses
        from utils.trajectory_player import TrajectoryPlayer

        t0 = time.monotonic()
        env = api.backend.env
        obs = with_object_poses(api.backend.obs, {"mug": mug_pose})
        waypoints, final = run_skill_sequence(obs, [skill], dict(api.poses), api.task, pose_offsets)
        api.player.set_waypoints(waypoints)
        api.player.prepare_playback_trajectory(is_continuation=continuation)
        base = [np.asarray(a, float).copy() for a in api.player.playback_trajectory_actions]
        api.player.is_playing_back = False
        hand_names = list(env.action_manager._terms["arm_action_cfg"].cfg.hand_joint_names)
        robot = env.scene["robot"]
        left_ids = [robot.joint_names.index(n) for n in hand_names if n.startswith("L_")]
        mug_pos, mug_quat = np.asarray(mug_pose["pos"], float), np.asarray(mug_pose["quat"], float)
        residual, last, norms, applied = np.zeros(NUM_ACTIONS), np.zeros(NUM_ACTIONS), [], None
        if pick_monitor is not None:
            pick_monitor.prepare(base)
        for t, action in enumerate(base):
            if t % self.decision_every == 0:
                data = (api._eef_data() if getattr(api, "deploy_verifiers", False)
                        else TrajectoryPlayer.extract_task_specific_obs_data(api.backend.obs))
                joints = robot.data.joint_pos[0, left_ids].detach().cpu().numpy()
                o = actor_obs(data, joints, mug_pos, mug_quat, last, min(t, self.horizon), self.horizon)
                with torch.inference_mode():
                    out = self.policy({"actor": torch.as_tensor(o[None], dtype=torch.float32, device=self.device)})
                residual = out[0].detach().cpu().numpy().clip(-1, 1)
                norms.append(float(np.abs(residual).max()))
            effective = pick_monitor.gate_residual(t, residual) if pick_monitor is not None else residual
            applied = apply_residual(action[None], effective[None], self.alpha, hand_names)[0]
            if pick_monitor is not None:
                pick_monitor.before_step(t, applied)
            api.backend.step(adjust_action_coord(applied))
            api.log.frame(api.backend.image(CAMERAS["head"]))
            last = effective * self.alpha
        api.poses = {**api.poses, **final}
        if applied is not None:
            api.poses["left_eef_pos"], api.poses["left_eef_quat"] = applied[:3].copy(), applied[3:7].copy()
        result = {"waypoints": len(waypoints), "steps": len(base), "residual": True,
                  "max_abs_residual": round(max(norms, default=0.0), 3)}
        api.log.call("run_skills_residual", {"flow": [skill], "checkpoint": self.checkpoint,
                                             "pose_offsets": pose_offsets, "object_poses": {"mug": mug_pose}},
                     result, time.monotonic() - t0, len(base))
        return result
