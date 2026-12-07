"""Reuse the collector's waypoint and interpolation code without importing Isaac.

A perturbation cannot be precomputed at reset: perturb_test anchors its lift
at the *measured* post-pick EEF. Build the pick now and the perturbation tail
at that boundary. No simulation lookahead or duplicate IK implementation.
All actions here are unadjusted. The caller adjusts exactly once at step.
"""

from dataclasses import dataclass

import numpy as np

TASK = "Isaac-Pour-Water-OpenArm-DexHand-v0"
HORIZON = 1200  # conservative budget; fail explicitly rather than truncate a plan
SETTLE_STEPS = 10  # RoboAPI.move_hand default, including each perturbation stroke


@dataclass
class BasePlan:
    actions: np.ndarray
    poses: dict
    pick_end: int
    close_start: int
    close_end: int
    lift_end: int = 0
    axis_ends: dict | None = None

    def padded(self, horizon):
        """Hold the last command after the last verifier sample."""
        if len(self.actions) > horizon:
            raise ValueError(f"plan needs {len(self.actions)} steps, horizon is {horizon}")
        return np.concatenate([self.actions, np.repeat(self.actions[-1:], horizon - len(self.actions), axis=0)])


def obs_slice(obs, index):
    """Keep the singleton batch dimension required by TrajectoryPlayer."""
    return {group: {key: value[index:index + 1] for key, value in terms.items()}
            for group, terms in obs.items() if isinstance(terms, dict)}


def initial_poses(obs):
    from utils.trajectory_player import TrajectoryPlayer

    data = TrajectoryPlayer.extract_task_specific_obs_data(obs)
    poses = {}
    for side in ("left", "right"):
        poses.update({f"{side}_eef_pos": data[f"{side}_eef_pos"],
                      f"{side}_eef_quat": data[f"{side}_eef_quat"],
                      f"{side}_grasp_active": False, f"{side}_grasp_pattern": None,
                      f"{side}_release_pattern": "open"})
    return poses


def interpolate(player, waypoints, settle=0):
    player.set_waypoints(waypoints)
    player.prepare_playback_trajectory(is_continuation=False)
    actions = [np.asarray(a, float).copy() for a in player.playback_trajectory_actions]
    player.is_playing_back = False
    if not actions:
        raise ValueError("empty base trajectory")
    return np.asarray(actions + [actions[-1].copy() for _ in range(settle)])


def build_pick(obs, player, perceived_mug, pose_offsets=None):
    """Exactly RoboAPI.run_skills(['left_mug_pick']), before quat adjustment."""
    from openarm_agent.runtime.robo_api import with_object_poses
    from utils.trajectory_generators import run_skill_sequence

    poses = initial_poses(obs)
    waypoints, final = run_skill_sequence(with_object_poses(obs, {"mug": perceived_mug}),
                                         ["left_mug_pick"], dict(poses), TASK, pose_offsets)
    actions = interpolate(player, waypoints)
    # First departure from the open pattern marks closure, independent of
    # interpolation's distance-dependent movement/shortshift selection.
    hand = actions[:, 14:]
    changed = np.flatnonzero(np.any(np.abs(hand - hand[:1]) > 1e-10, axis=1))
    close_start = int(changed[0]) if len(changed) else len(actions)
    transitions = np.flatnonzero(np.any(np.abs(np.diff(hand, axis=0)) > 1e-10, axis=1))
    close_end = int(transitions[-1] + 2) if len(transitions) else len(actions)
    return BasePlan(actions, {**poses, **final}, len(actions), close_start, close_end)


def build_perturbation(plan, player, measured_pos, measured_quat, amp_m=0.03, amp_deg=10.0, segment_steps=20):
    """Append perturb_test's commands and expose its exact sampling instants.

    Only movement_segment changes to 20, just as in perturb_test. Small
    strokes still use the player's 30-step shortshift interpolation.
    """
    from openarm_agent.verify.grasp_verify import PERTURB_AXES, PERTURB_LIFT_M, perturbed_target
    from openarm_agent.runtime.robo_api import RoboAPI

    poses = dict(plan.poses)
    parts = [plan.actions]
    length = len(plan.actions)
    base = np.asarray(measured_pos, float) + [0, 0, PERTURB_LIFT_M]

    def move(target):
        nonlocal poses, length
        goal = {**poses, "left_eef_pos": target["pos"], "left_eef_quat": target["quat"]}
        actions = interpolate(player, [RoboAPI._waypoint(poses), RoboAPI._waypoint(goal)], SETTLE_STEPS)
        parts.append(actions)
        length += len(actions)
        poses = goal

    move({"pos": base, "quat": measured_quat})
    lift_end = length
    saved = player.steps_per_movement_segment
    axis_ends = {}
    player.steps_per_movement_segment = segment_steps
    try:
        for axis in PERTURB_AXES:
            amp = amp_m if axis in ("x", "y") else amp_deg
            for amount in (amp, -amp, 0.0):
                move(perturbed_target(base, measured_quat, axis, amount))
            axis_ends[axis] = length
    finally:
        player.steps_per_movement_segment = saved
    return BasePlan(np.concatenate(parts), poses, plan.pick_end, plan.close_start, plan.close_end, lift_end, axis_ends)


def error_direction(seed):
    """Same independent XY direction as p45; never consumes the DR RNG."""
    return float(np.random.default_rng(10_000 + seed).uniform(0, 2 * np.pi))
