"""Offline tests for vla/client.py: term swap, EMA warm start, chunk stepping (no Isaac Sim, no policy server)."""

import sys
import types
from pathlib import Path

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from openarm_agent.vla import client as vla  # noqa: E402


class Term:
    def __init__(self, name, dim=26):
        self.name, self.action_dim = name, dim


class FakeEnv:
    def __init__(self):
        self.ik, self.joint = Term("ik"), Term("joint")
        self.action_manager = types.SimpleNamespace(_terms={"arm_action_cfg": self.ik})
        self.device, self.num_envs = "cpu", 1
        self.stepped, self.term_at_step = [], []
        self.q = np.zeros(26)

    def obs(self):
        img = torch.zeros((1, 4, 4, 3), dtype=torch.uint8)
        return {"robot_obs": {"robot_joint_pos": torch.tensor(self.q[None]), "rgb_image": img,
                              "wrist_L_image": img, "wrist_R_image": img}}

    def step(self, action):
        self.term_at_step.append(self.action_manager._terms["arm_action_cfg"].name)
        self.q = action[0].numpy().astype(float)
        self.stepped.append(self.q.copy())
        done = torch.tensor([False])
        return self.obs(), None, done, done, {}


class FakeMapper:
    isaacsim_env_action_joint_names = ([f"openarm_left_joint{i}" for i in range(1, 8)] + [f"openarm_right_joint{i}" for i in range(1, 8)]
                                       + [f"L_f{i}" for i in range(6)] + [f"R_f{i}" for i in range(6)])

    def map_isaac_obs_to_gr00t_state(self, q):
        return {"state.all": q}

    def map_gr00t_action_to_isaac_action(self, action):
        return action["action.all"]

    def current_joint_pos_action_order(self, q):
        return q[None]


class FakeClient:
    def __init__(self, target, horizon=40):
        self.target, self.horizon, self.requests = target, horizon, []

    def get_action(self, obs):
        self.requests.append(obs)
        return {"action.all": np.tile(self.target, (self.horizon, 1))}


@pytest.fixture
def setup():
    env = FakeEnv()
    client = FakeClient(np.ones(26))
    policy = vla.VlaPolicy(env, client=client, mapper=FakeMapper(), joint_term=env.joint)
    backend = types.SimpleNamespace(obs=env.obs())
    return env, client, policy, backend


def test_swaps_to_joint_term_only_during_segment(setup):
    env, client, policy, backend = setup
    result = policy.act(backend, max_steps=50)
    assert set(env.term_at_step) == {"joint"}
    assert env.action_manager._terms["arm_action_cfg"] is env.ik
    assert result["steps"] == 50 and result["chunks"] == 2 and result["stopped"] == "max_steps"
    assert client.requests[0]["annotation.human.task_description"] == [vla.POUR_WATER_PROMPT]
    assert client.requests[0]["video.camera_head"].shape == (1, 4, 4, 3)


def test_ema_warm_start_blends_from_current_pose(setup):
    env, client, policy, backend = setup
    policy.act(backend, max_steps=3)
    first = env.stepped[0]
    np.testing.assert_allclose(first, 0.3 * 1.0 + 0.7 * 0.0, atol=1e-6)  # alpha * a0 + (1 - alpha) * q0
    np.testing.assert_allclose(env.stepped[1], 0.3 + 0.7 * 0.3, atol=1e-6)


def test_until_stops_and_restores_term_on_error(setup):
    env, client, policy, backend = setup
    result = policy.act(backend, max_steps=200, until=lambda b: len(env.stepped) >= 7)
    assert result["steps"] == 7 and result["stopped"] == "until"
    client.get_action = lambda obs: (_ for _ in ()).throw(TimeoutError("server"))
    with pytest.raises(TimeoutError):
        policy.act(backend, max_steps=5)
    assert env.action_manager._terms["arm_action_cfg"] is env.ik


def test_dim_mismatch_refuses_swap():
    env = FakeEnv()
    env.joint.action_dim = 28
    with pytest.raises(RuntimeError, match="action dims differ"):
        with vla.JointActionSwap(env, env.joint):
            pass


def test_side_indices_cover_arm_and_fingers():
    names = FakeMapper.isaacsim_env_action_joint_names
    assert vla.side_indices(names, "right") == list(range(7, 14)) + list(range(20, 26))
    assert vla.side_indices(names, "left") == list(range(0, 7)) + list(range(14, 20))


def test_hold_side_keeps_right_arm_and_hand_at_start_pose(setup):
    env, client, policy, backend = setup
    env.q = np.linspace(0.0, 0.5, 26)
    backend.obs = env.obs()
    policy.act(backend, max_steps=45, hold_side="right")
    right = vla.side_indices(FakeMapper.isaacsim_env_action_joint_names, "right")
    left = vla.side_indices(FakeMapper.isaacsim_env_action_joint_names, "left")
    for q in env.stepped:
        np.testing.assert_allclose(q[right], np.linspace(0.0, 0.5, 26)[right], atol=1e-6)
    assert env.stepped[-1][left].min() > 0.9  # the left side still follows the policy (target 1.0)
