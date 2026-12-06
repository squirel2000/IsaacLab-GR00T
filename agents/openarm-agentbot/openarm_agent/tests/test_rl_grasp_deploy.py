"""R3 deployment: ResidualGrasp.run against RoboAPI.run_skills on the kinematic fake."""

import importlib
import types

import numpy as np
import torch

T = importlib.import_module("test_robo_api")
from openarm_agent.rl_grasp.deploy import ResidualGrasp  # noqa: E402

PICK = "left_mug_pick"


def make_api(tmp_path, name):
    backend = T.FakeBackend()
    backend.env.scene = {"robot": types.SimpleNamespace(
        joint_names=T.HAND_JOINT_NAMES, data=types.SimpleNamespace(joint_pos=torch.zeros(1, len(T.HAND_JOINT_NAMES))))}
    log = T.run_log.RunLog(tmp_path / name, meta={"phase": "test"})
    return T.robo_api.RoboAPI(backend, log, task=T.TASK), log


def grasp(policy):
    g = object.__new__(ResidualGrasp)
    g.policy, g.device, g.alpha, g.horizon, g.decision_every = policy, "cpu", 1.0, 1200, 8
    g.checkpoint = "test.pt"
    return g


def mug_estimate(api):
    data = api._obs_data()
    return {"pos": np.asarray(data["mug_pos"]) + [0.004, -0.003, 0.0], "quat": np.asarray(data["mug_quat"])}


def test_zero_residual_replays_run_skills_exactly(tmp_path):
    ref, log1 = make_api(tmp_path, "ref")
    got, log2 = make_api(tmp_path, "got")
    mug = mug_estimate(ref)
    ref.run_skills([PICK], continuation=True, object_poses={"mug": mug})
    info = grasp(lambda obs: torch.zeros(1, 8)).run(got, PICK, mug)
    assert info["steps"] == len(ref.backend.actions) == len(got.backend.actions)
    for a, b in zip(got.backend.actions, ref.backend.actions):
        np.testing.assert_allclose(a, b, atol=1e-12)
    for key in ("left_eef_pos", "left_eef_quat"):
        np.testing.assert_allclose(got.poses[key], ref.poses[key], atol=1e-12)
    assert got.poses["left_grasp_pattern"] == ref.poses["left_grasp_pattern"] == "mug_grasp"
    assert got.poses["left_grasp_active"] and ref.poses["left_grasp_active"]
    log1.close()
    log2.close()


def test_residual_is_held_between_decisions_and_sees_the_estimate(tmp_path):
    ref, log1 = make_api(tmp_path, "ref")
    got, log2 = make_api(tmp_path, "got")
    mug = mug_estimate(ref)
    ref.run_skills([PICK], continuation=True, object_poses={"mug": mug})
    seen = []

    def policy(obs):
        seen.append(obs["actor"].numpy()[0])
        return torch.tensor([[1.0, 0, 0, 0, 0, 0, 0, 0]])

    grasp(policy).run(got, PICK, mug)
    n = len(ref.backend.actions)
    assert len(seen) == -(-n // 8)
    assert all(o.shape == (29,) for o in seen)
    np.testing.assert_allclose([o[-1] for o in seen], [8 * i / 1200 for i in range(len(seen))], atol=1e-6)
    np.testing.assert_allclose(seen[1][20:28], [1, 0, 0, 0, 0, 0, 0, 0])  # last applied residual (alpha 1)
    shift = np.array([a[0] - b[0] for a, b in zip(got.backend.actions, ref.backend.actions)])
    np.testing.assert_allclose(shift, 0.02, atol=1e-12)  # +x bound every step
    np.testing.assert_allclose(got.poses["left_eef_pos"][0] - ref.poses["left_eef_pos"][0], 0.02, atol=1e-12)
    log1.close()
    log2.close()


def test_deploy_actor_never_extracts_object_gt(tmp_path, monkeypatch):
    from utils.trajectory_player import TrajectoryPlayer
    api, log = make_api(tmp_path, "dep")
    mug = mug_estimate(api)
    api.deploy_verifiers = True
    seen = []
    original = TrajectoryPlayer.extract_task_specific_obs_data
    # The skill planner extracts its overridden pose once. Actor decisions must use FK only.
    def extract(obs):
        assert obs is not api.backend.obs, 'actor read unmodified object GT'
        return original(obs)
    monkeypatch.setattr(TrajectoryPlayer, 'extract_task_specific_obs_data', extract)
    def policy(obs):
        seen.append(obs['actor'].numpy().copy())
        return torch.zeros(1, 8)
    grasp(policy).run(api, PICK, mug)
    assert seen
    log.close()
