"""Exercise the VecEnv lifecycle with CPU tensors and Phase-4 kinematic fakes."""

import copy
import importlib
import sys
import types

import numpy as np
import pytest
import torch
from scipy.spatial.transform import Rotation

T = importlib.import_module("test_robo_api")
P4 = importlib.import_module("test_phase4")
from openarm_agent.rl_grasp.grasp_env import GraspEnv, configure_cfg
from openarm_agent.rl_grasp import rewards as R


def tensor_obs(obs):
    return {group: {key: torch.as_tensor(value.numpy()) for key, value in terms.items()}
            for group, terms in obs.items()}


class PickBackend(P4.RigidBackend):
    """Existing rigid-grasp fake, attached only once the fingers close.

    The Phase-4 fake starts already holding. Attaching at close keeps the
    mug upright through approach and lets this test exercise the in-hand gate.
    """

    def __init__(self, drop_deg=None):
        super().__init__(drop_deg)
        self.grabbed = False

    def step(self, action):
        mug = self.state["mug"].copy()
        super().step(action)
        if not self.grabbed:
            self.state["mug"] = mug
            if action[14] >= 0.8:
                hand = self.state["left_eef"]
                self.rel = P4.grasp_verify.relative_pose(hand[:3], hand[3:], mug[:3], mug[3:])
                self.q0, self.dropped, self.grabbed = hand[3:].copy(), False, True
            self.obs = self._make_obs()
        return self.obs


class BatchEnv:
    """Only the ManagerBasedRLEnv/scene attributes read by GraspEnv."""

    def __init__(self, n=1, drop_deg=None):
        self.num_envs, self.device = n, "cpu"
        self.backends = [PickBackend(drop_deg) for _ in range(n)]
        self.initial = [copy.deepcopy(b.state) for b in self.backends]
        self.action_manager = self.backends[0].env.action_manager
        self.cfg = types.SimpleNamespace()
        self.scene = {
            "robot": types.SimpleNamespace(joint_names=T.HAND_JOINT_NAMES,
                                            data=types.SimpleNamespace(joint_pos=torch.zeros(n, 12))),
            "mug": types.SimpleNamespace(data=types.SimpleNamespace(root_vel_w=torch.zeros(n, 6))),
        }
        self.steps = 0

    def _obs(self):
        observations = [tensor_obs(b.obs) for b in self.backends]
        return {group: {key: torch.cat([obs[group][key] for obs in observations])
                        for key in observations[0][group]} for group in observations[0]}

    def reset(self, seed=None):
        for b, initial in zip(self.backends, self.initial):
            b.state = copy.deepcopy(initial)
            b.obs = b._make_obs()
            b.actions.clear()
            b.dropped = False
            b.grabbed = False
        return self._obs(), {}

    def step(self, actions):
        assert actions.device.type == "cpu"
        for i, b in enumerate(self.backends):
            b.step(actions[i].numpy())
        self.scene["robot"].data.joint_pos[:] = actions[:, 14:]
        self.steps += 1
        return self._obs(), torch.zeros(self.num_envs), torch.zeros(self.num_envs, dtype=torch.bool), torch.zeros(self.num_envs, dtype=torch.bool), {}


class MemoryLog:
    def __init__(self):
        self.begun, self.ended, self.frames = [], [], 0

    def begin_episode(self, seed, **info):
        self.begun.append(seed)

    def end_episode(self, success, **info):
        self.ended.append((success, info))

    def frame(self, rgb):
        assert rgb.shape == (4, 4, 3)
        self.frames += 1


def test_vector_lifecycle_observations_and_episode_logging(monkeypatch):
    monkeypatch.setattr("utils.domain_randomization.sample_episode_params", lambda: {"pose_offsets": None})
    raw = BatchEnv(2)
    raw.render = lambda: np.zeros((4, 4, 3), dtype=np.uint8)
    log = MemoryLog()
    env = GraspEnv(raw, seed=4, fixed_errors=[(0, 0), (10, np.pi / 2)], log=log, record_every=1)
    assert raw.steps == 30
    obs = env.get_observations()
    assert obs["actor"].shape == (2, 29)
    assert obs["critic"].shape == (2, 52)
    assert torch.all(obs["actor"][:, -1] == 0)
    env.residual_scale = 0
    for _ in range(env.max_episode_length):
        obs, reward, done, extras = env.step(torch.ones(2, 8))
        assert reward.shape == done.shape == (2,)
    assert bool(done.all())
    assert len(extras["rows"]) == 2
    assert extras["error_mm"] == [0, 10]
    assert extras["episode"]["success_rate"].shape == (2,)
    assert torch.all(obs["actor"][:, -1] == 0)  # auto-reset observations
    assert env.episode_length_buf.tolist() == [0, 0]
    assert log.begun == [4, 6] and len(log.ended) == 1
    assert log.frames == 30 + env.max_episode_length + 30
    assert [row["seed"] for row in extras["rows"]] == [4, 5]


def test_perceived_actor_has_only_error_relative_pose_difference(monkeypatch):
    monkeypatch.setattr("utils.domain_randomization.sample_episode_params", lambda: {"pose_offsets": None})
    env = GraspEnv(BatchEnv(), fixed_errors=[(10, 0)], auto_reset=False)
    gt = env.get_observations()
    env.obs_mode = "perceived"
    perceived = env.get_observations()
    torch.testing.assert_close(gt["actor"][:, :13], perceived["actor"][:, :13])
    assert not torch.allclose(gt["actor"][:, 13:16], perceived["actor"][:, 13:16])
    torch.testing.assert_close(gt["critic"][:, 29:], perceived["critic"][:, 29:])
    np.testing.assert_allclose(env.error_vectors, [[0.01, 0, 0]])



def test_yaw_error_reaches_perceived_quat_and_critic_only(monkeypatch):
    monkeypatch.setattr("utils.domain_randomization.sample_episode_params", lambda: {"pose_offsets": None})
    env = GraspEnv(BatchEnv(), fixed_errors=[(0, 0)], auto_reset=False, yaw_err_deg=5)
    yaw = env.yaw_errors[0]
    assert 0 < abs(yaw) <= np.deg2rad(5)
    gt = env.get_observations()
    env.obs_mode = "perceived"
    perceived = env.get_observations()
    torch.testing.assert_close(gt["actor"][:, 13:16], perceived["actor"][:, 13:16])  # no position error
    q_gt, q_p = gt["actor"][0, 16:20].double().numpy(), perceived["actor"][0, 16:20].double().numpy()
    turn = Rotation.from_quat(q_gt[[1, 2, 3, 0]]).inv() * Rotation.from_quat(q_p[[1, 2, 3, 0]])
    assert turn.magnitude() == pytest.approx(abs(yaw), abs=1e-5)
    assert float(perceived["critic"][0, -1]) == pytest.approx(yaw, abs=1e-6)
    # Default (R0/R1/bench): no yaw error, same critic layout with a zero last entry.
    env = GraspEnv(BatchEnv(), fixed_errors=[(0, 0)], auto_reset=False)
    assert not env.yaw_errors.any() and float(env.get_observations()["critic"][0, -1]) == 0

@pytest.mark.parametrize("drop_deg", [None, 5])
def test_env_zero_residual_matches_reference_pick_and_verifier(monkeypatch, tmp_path, drop_deg):
    monkeypatch.setattr("utils.domain_randomization.sample_episode_params", lambda: {"pose_offsets": None})
    env = GraspEnv(BatchEnv(drop_deg=drop_deg), seed=7000, fixed_errors=[(3, 1)], auto_reset=False,
                   residual_scale=0)
    reference = copy.deepcopy(env.env.backends[0])
    log = T.run_log.RunLog(tmp_path / "reference", record_video=False)
    api = T.robo_api.RoboAPI(reference, log)
    data = api._obs_data()
    mug = {"pos": data["mug_pos"] + env.error_vectors[0], "quat": data["mug_quat"]}
    api.run_skills(["left_mug_pick"], object_poses={"mug": mug})
    check = api.check_quiet()
    in_hand = check["mug_dz_m"] >= R.IN_HAND_M and check["mug_tilt_deg"] <= R.UPRIGHT_MAX_TILT_DEG
    assert in_hand  # exercise tail construction and all verifier sample boundaries
    test = P4.grasp_verify.perturb_test(api)
    expected_actions = np.asarray(reference.actions)[30:]  # skip the copied stabilization prefix
    for _ in range(env.max_episode_length):
        obs, reward, done, extras = env.step(torch.zeros(1, 8))
    actual = np.asarray(env.env.backends[0].actions)[30:]
    np.testing.assert_allclose(actual[:len(expected_actions)], expected_actions, atol=2e-7)
    row = extras["rows"][0]
    assert row["seed"] == 7000
    assert row["in_hand"] == in_hand
    assert row["passed"] == bool(test and test["passed"])
    assert row["per_axis"] == (test["per_axis"] if test else {})
    assert env.t == env.max_episode_length
    with pytest.raises(RuntimeError, match="reset required"):
        env.step(torch.zeros(1, 8))
    log.close()


def test_cfg_changes_only_instance_and_removes_camera_terms(monkeypatch):
    class CameraCfg:
        pass

    monkeypatch.setitem(sys.modules, "isaaclab.sensors", types.SimpleNamespace(CameraCfg=CameraCfg))
    sensor = lambda name: types.SimpleNamespace(name=name)
    image_term = types.SimpleNamespace(func=lambda: None, params={"sensor_cfg": sensor("zed_left_cam")})
    pose_term = types.SimpleNamespace(func=lambda: None, params={})
    cfg = types.SimpleNamespace(
        scene=types.SimpleNamespace(zed_left_cam=CameraCfg(), zed_camera=object(),
                                   robot=types.SimpleNamespace(init_state=types.SimpleNamespace(joint_pos={}))),
        observations=types.SimpleNamespace(robot_obs=types.SimpleNamespace(image=image_term, pose=pose_term)),
        terminations=object(), viewer=types.SimpleNamespace())
    frozen = copy.deepcopy(cfg)
    configure_cfg(cfg)
    assert cfg.scene.zed_left_cam is None and cfg.scene.zed_camera is not None
    assert cfg.observations.robot_obs.image is None
    assert cfg.observations.robot_obs.pose is pose_term
    assert cfg.terminations is None and cfg.scene.robot.init_state.joint_pos["L_thumb_cmc_yaw"] == 1.05
    assert frozen.scene.zed_left_cam is not None and frozen.terminations is not None


def test_cli_modules_do_not_launch_on_import():
    importlib.import_module("openarm_agent.rl_grasp.train")
    importlib.import_module("openarm_agent.rl_grasp.bench_residual")


def test_held_decisions_replay_the_per_step_episode(monkeypatch):
    """decision_every only regroups sim steps: same commands, same rows, rewards summed per decision."""
    monkeypatch.setattr("utils.domain_randomization.sample_episode_params", lambda: {"pose_offsets": None})
    runs = {}
    for every in (1, 4):
        env = GraspEnv(BatchEnv(), seed=7000, fixed_errors=[(3, 1)], auto_reset=False, residual_scale=0,
                       decision_every=every)
        assert env.max_episode_length == env.horizon // every
        total = 0.0
        for _ in range(env.max_episode_length):
            obs, reward, done, extras = env.step(torch.zeros(1, 8))
            total += float(reward[0])
        assert bool(done.all()) and env.t == env.horizon
        runs[every] = (np.asarray(env.env.backends[0].actions), extras["rows"][0], total)
    np.testing.assert_allclose(runs[4][0], runs[1][0])
    assert runs[4][1] == runs[1][1]
    assert runs[4][2] == pytest.approx(runs[1][2])
    with pytest.raises(ValueError, match="multiple"):
        GraspEnv(BatchEnv(), fixed_errors=[(3, 1)], decision_every=7)


def test_kinematics_only_wrapper_keeps_the_model(tmp_path):
    """Same joints, neutral q0 and forward kinematics as the mesh-loading wrapper, without geometry."""
    pin = pytest.importorskip("pinocchio")
    from pinocchio.robot_wrapper import RobotWrapper

    from openarm_agent.rl_grasp.grasp_env import KinematicsOnlyRobotWrapper

    urdf = tmp_path / "arm.urdf"
    urdf.write_text("""<robot name="arm">
  <link name="base"/><link name="l1"/><link name="l2"/>
  <joint name="j1" type="revolute"><parent link="base"/><child link="l1"/><origin xyz="0 0 0.1"/>
    <axis xyz="0 0 1"/><limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
  <joint name="j2" type="revolute"><parent link="l1"/><child link="l2"/><origin xyz="0.2 0 0"/>
    <axis xyz="0 1 0"/><limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>""")
    full = RobotWrapper.BuildFromURDF(str(urdf))
    lean = KinematicsOnlyRobotWrapper.BuildFromURDF(str(urdf), str(tmp_path))
    assert list(lean.model.names) == list(full.model.names)
    np.testing.assert_allclose(lean.q0, full.q0)
    q = np.array([0.3, -0.4])
    for wrapper in (full, lean):
        pin.forwardKinematics(wrapper.model, wrapper.data, q)
    np.testing.assert_allclose(lean.data.oMi[2].homogeneous, full.data.oMi[2].homogeneous)
