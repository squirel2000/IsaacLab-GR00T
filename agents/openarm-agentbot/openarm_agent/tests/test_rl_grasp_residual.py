"""Offline residual geometry and native rsl_rl asymmetric-policy contract."""

import importlib

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

T = importlib.import_module("test_robo_api")
from openarm_agent.rl_grasp.residual import RESIDUAL_BOUNDS, alpha_schedule, apply_residual, promote_perturbation


@pytest.mark.parametrize("iteration,ramp,expected", [(0, 10, 0), (5, 10, 0.5), (10, 10, 1), (100, 10, 1), (0, 0, 1)])
def test_alpha(iteration, ramp, expected):
    assert alpha_schedule(iteration, ramp) == expected


def test_alpha_rejects_negative():
    with pytest.raises(ValueError):
        alpha_schedule(-1, 10)


def base_actions():
    base = np.zeros((3, 26))
    base[:, 3:7] = Rotation.from_euler("z", 90, degrees=True).as_quat()[[3, 0, 1, 2]]
    base[:, 10] = 1
    base[:, 14:] = np.arange(12) / 20
    return base


def test_zero_residual_and_zero_scale_are_exact_identity():
    base = base_actions()
    np.testing.assert_array_equal(apply_residual(base, np.zeros((3, 8)), 1, T.HAND_JOINT_NAMES), base)
    np.testing.assert_array_equal(apply_residual(base, np.ones((3, 8)), 0, T.HAND_JOINT_NAMES), base)


def test_bounds_clipping_and_only_left_joints_change():
    base = base_actions()
    result = apply_residual(base, np.full((3, 8), 20), 0.5, T.HAND_JOINT_NAMES)
    np.testing.assert_allclose(result[:, :3] - base[:, :3], np.full((3, 3), 0.01))
    np.testing.assert_array_equal(result[:, 7:14], base[:, 7:14])
    np.testing.assert_array_equal(result[:, 20:], base[:, 20:])
    np.testing.assert_allclose(result[:, 14:19] - base[:, 14:19], 0.1)
    np.testing.assert_array_equal(result[:, 19], base[:, 19])
    np.testing.assert_array_equal(base, base_actions())
    negative = apply_residual(base, np.full((3, 8), -2), 1, T.HAND_JOINT_NAMES)
    np.testing.assert_allclose(negative[:, :3], -0.02)


def test_rotation_is_world_frame():
    residual = np.zeros((3, 8))
    residual[:, 3] = 1
    result = apply_residual(base_actions(), residual, 1, T.HAND_JOINT_NAMES)
    expected = Rotation.from_rotvec([RESIDUAL_BOUNDS[3], 0, 0]) * Rotation.from_euler("z", 90, degrees=True)
    np.testing.assert_allclose(result[0, 3:7], expected.as_quat()[[3, 0, 1, 2]])


def test_joint_lookup_accepts_actual_pinky_before_ring_order():
    names = T.HAND_JOINT_NAMES.copy()
    names[2], names[3] = names[3], names[2]
    names = names[6:] + names[:6]
    result = apply_residual(base_actions(), np.ones((3, 8)), 1, names)
    for i, name in enumerate(names):
        want = 0.2 if name.startswith("L_") and name != "L_thumb_cmc_yaw" else 0
        np.testing.assert_allclose(result[:, 14 + i] - base_actions()[:, 14 + i], want)


def test_native_asymmetric_actor_critic_and_zero_mean():
    import torch
    from rsl_rl.runners import OnPolicyRunner
    from tensordict import TensorDict
    from openarm_agent.rl_grasp.ppo import runner_cfg, zero_actor_output

    class Env:
        num_envs, num_actions, device = 2, 8, "cpu"

        def get_observations(self):
            return TensorDict({"actor": torch.ones(2, 29), "critic": torch.ones(2, 52)}, batch_size=[2])

    runner = OnPolicyRunner(Env(), runner_cfg(4), device="cpu")
    policy = runner.alg.policy
    zero_actor_output(policy)
    obs = runner.env.get_observations()
    assert policy.actor[0].in_features == 29
    assert policy.critic[0].in_features == 52
    torch.testing.assert_close(policy.act_inference(obs), torch.zeros(2, 8))
    assert policy.evaluate(obs).shape == (2, 1)
    # Exercise 3.1.2 rollout storage/terminal handling and an actual CPU PPO
    # update, without constructing Isaac or launching a training process.
    with torch.inference_mode():
        for step in range(4):
            action = runner.alg.act(obs)
            runner.alg.process_env_step(obs, -action.square().mean(-1), torch.full((2,), step == 3), {})
        runner.alg.compute_returns(obs)
    losses = runner.alg.update()
    assert all(np.isfinite(value) for value in losses.values())


def test_default_order_is_the_source_o6_order():
    from openarm_agent.rl_grasp.residual import DEFAULT_HAND_JOINT_NAMES

    assert DEFAULT_HAND_JOINT_NAMES[2:4] == ("L_pinky_mcp_pitch", "L_ring_mcp_pitch")
    np.testing.assert_array_equal(apply_residual(base_actions(), np.zeros((3, 8)), 1), base_actions())


def test_perturbation_curriculum_promotion():
    high, low = [0.9] * 10, [0.9] * 5 + [0.7] * 5
    assert promote_perturbation(False, high, 30, 1.0, 150)
    assert not promote_perturbation(False, high, 30, 0.5, 150)  # alpha still ramping
    assert not promote_perturbation(False, low, 30, 1.0, 150)
    assert not promote_perturbation(False, high[:9], 30, 1.0, 150)  # window not full
    assert promote_perturbation(False, low, 150, 1.0, 150)  # forced half way
    assert promote_perturbation(True, [], 0, 0.0, 150)  # never demoted
