"""runtime/multiworld.Lockstep on a fake vectorized env (CPU, no Isaac Lab): each worker sees only its env's rows,
actions are stacked by env index (a finished env holds its last action), a reset touches one env only, and every
slot's random streams follow its own seeds whatever the other slots draw in between."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from openarm_agent.runtime import multiworld  # noqa: E402
from openarm_agent.runtime.multiworld import Lockstep, slice_obs  # noqa: E402

try:
    multiworld.import_greenlet()
except ImportError:  # pragma: no cover
    pytest.skip("no greenlet", allow_module_level=True)


class FakeEnv:
    """state[i] = env i's counter; step adds action[:, 0]; reset(env_ids) zeroes those envs and draws torch noise."""

    def __init__(self, n):
        self.num_envs, self.device = n, "cpu"
        self.state = torch.zeros(n)
        self.actions, self.resets = [], []
        self.obs_buf = {"subtask_terms": {"placed": torch.zeros(n, dtype=torch.bool)}}

    def _obs(self):
        return {"robot_obs": {"x": self.state[:, None].clone(), "img": torch.zeros(self.num_envs, 2, 2, 3)},
                "scene_obs": {"pose": torch.stack([self.state, -self.state], 1)}}

    def reset(self, seed=None, env_ids=None):
        if seed is not None:
            torch.manual_seed(seed)
            np.random.seed(seed)
        ids = list(range(self.num_envs)) if env_ids is None else [int(i) for i in env_ids]
        for i in ids:
            self.state[i] = float(torch.rand(1)) * 0  # draws like a reset event would, value unused
        self.resets.append(ids)
        return self._obs(), {}

    def step(self, actions):
        self.actions.append(actions.clone())
        self.state += actions[:, 0]
        self.obs_buf["subtask_terms"]["placed"] = self.state > 2.5
        return self._obs(), None, None, None, None


def _lock(n):
    env = FakeEnv(n)
    lock = Lockstep(env, "cpu", hold_action=np.array([-1.0, 0.0]),
                    task_done_fn=lambda e: e.obs_buf["subtask_terms"]["placed"])
    lock.obs, _ = env.reset()
    lock.refresh_obs()
    return env, lock


def test_slice_obs_keeps_leading_dim():
    obs = {"a": torch.arange(6).reshape(3, 2), "b": {"c": torch.zeros(3, 4, 4)}, "k": "text"}
    out = slice_obs(obs, 1, 3)
    assert out["a"].tolist() == [[2, 3]] and out["b"]["c"].shape == (1, 4, 4) and out["k"] == "text"


def test_actions_stacked_by_index_and_finished_env_holds():
    env, lock = _lock(3)
    seen = {}

    def worker(slot):
        slot.reset(seed=10 + slot.env_index)
        k = slot.env_index + 1  # env i plays i+1 steps of action (i+1)
        for _ in range(k):
            obs = slot.step(np.array([float(k), 0.0]))
            seen.setdefault(slot.env_index, []).append(float(obs["robot_obs"]["x"][0, 0]))

    lock.run([worker] * 3)
    assert lock.env_steps == 3
    acts = [a[:, 0].tolist() for a in env.actions]
    assert acts == [[1, 2, 3], [1, 2, 3], [1, 2, 3]]  # env 0 / 1 hold their last action after they finish
    assert seen == {0: [1.0], 1: [2.0, 4.0], 2: [3.0, 6.0, 9.0]}  # each worker reads only its own row
    assert sorted(map(tuple, env.resets[1:])) == [(0,), (1,), (2,)]  # one env per reset


def test_unstarted_env_holds_the_hold_action():
    env, lock = _lock(3)
    lock.run([lambda slot: slot.step(np.array([5.0, 0.0]))])
    assert env.actions[0][:, 0].tolist() == [5.0, -1.0, -1.0]


def test_task_done_and_subtasks_are_per_env():
    env, lock = _lock(2)
    out = {}

    def worker(slot):
        slot.step(np.array([3.0 if slot.env_index == 1 else 1.0, 0.0]))
        out[slot.env_index] = (slot.task_done(), slot.subtask_terms())

    lock.run([worker] * 2)
    assert out == {0: (False, {"placed": False}), 1: (True, {"placed": True})}


def _draws(n_envs, seed_of, noise_steps):
    """Each worker: reset(seed), step a few times, then draw from numpy and torch; other workers draw in between."""
    env, lock = _lock(n_envs)
    got = {}

    def worker(slot):
        slot.reset(seed=seed_of[slot.env_index])
        for _ in range(noise_steps[slot.env_index]):
            np.random.rand(7)  # another slot's DR draws, interleaved with this one's steps
            slot.step(np.zeros(2))
        got[slot.env_index] = (np.random.rand(3).round(12).tolist(), torch.rand(2).tolist())

    lock.run([worker] * n_envs)
    return got


def test_rng_streams_follow_the_slot_seed():
    alone = _draws(1, {0: 77}, {0: 4})[0]
    together = _draws(3, {0: 5, 1: 77, 2: 9}, {0: 3, 1: 4, 2: 6})
    assert together[1] == alone  # same draws as a one-env run with that seed


def test_worker_error_propagates():
    env, lock = _lock(2)

    def worker(slot):
        slot.step(np.zeros(2))
        if slot.env_index == 1:
            raise ValueError("boom")
        slot.step(np.zeros(2))

    with pytest.raises(ValueError, match="boom"):
        lock.run([worker] * 2)


def test_shared_light_draws_like_randomize_lights_and_lights_one_world():
    """Same torch draws as the task's randomize_lights (so seeded streams are unchanged); env 0's light gets the last
    draw, every other env's light is off."""
    pxr = pytest.importorskip("pxr")
    import sys
    import types

    from pxr import Usd, UsdLux

    stage = Usd.Stage.CreateInMemory()
    for k in range(3):
        UsdLux.DistantLight.Define(stage, f"/World/envs/env_{k}/Light").CreateIntensityAttr(3000.0)
    fake_sim = types.ModuleType("isaaclab.sim")
    fake_sim.get_current_stage = lambda: stage
    sys.modules.setdefault("isaaclab", types.ModuleType("isaaclab"))
    old = sys.modules.get("isaaclab.sim")
    sys.modules["isaaclab.sim"] = fake_sim
    try:
        env = types.SimpleNamespace(device="cpu", num_envs=3)
        torch.manual_seed(7)
        multiworld.shared_light(env, torch.tensor([1]), intensity_range=(500.0, 4000.0),
                                color_range=((0.9, 0.9, 1.0), (1.0, 1.0, 1.0)))
        torch.manual_seed(7)
        want_i = float(torch.rand(1) * 3500.0 + 500.0)
        lights = [UsdLux.DistantLight(stage.GetPrimAtPath(f"/World/envs/env_{k}/Light")) for k in range(3)]
        assert abs(lights[0].GetIntensityAttr().Get() - want_i) < 1e-3
        assert [lights[k].GetIntensityAttr().Get() for k in (1, 2)] == [0.0, 0.0]
    finally:
        if old is None:
            sys.modules.pop("isaaclab.sim", None)
        else:
            sys.modules["isaaclab.sim"] = old
