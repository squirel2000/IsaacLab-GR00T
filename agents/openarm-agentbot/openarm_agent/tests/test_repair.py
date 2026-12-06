"""Offline tests for recovery/repair.py (P3.4): tools, the restricted view and the cell loop, with a fake VLA and LLM."""

import importlib

import numpy as np
import pytest

T = importlib.import_module("test_robo_api")  # installs the stubs and provides FakeBackend
repair = importlib.import_module("openarm_agent.recovery.repair")
agent_runner = importlib.import_module("openarm_agent.llm.agent_runner")
SUBTASKS = {"PICK_AND_PLACE_MUG": T.LEFT_MUG_FLOW, "POUR_BOTTLE": ["right_bottle_pick"]}


class LiftingVla:
    """Stand-in policy: each step raises the mug 1 cm until `until` holds."""

    def __init__(self):
        self.calls = []

    def act(self, backend, max_steps, until=None, on_step=None, hold_side=None):
        steps = 0
        while steps < max_steps:
            backend.state["mug"][2] += 0.01
            backend.obs = backend._make_obs()
            steps += 1
            if until is not None and until(backend):
                break
        self.calls.append(steps)
        return {"steps": steps, "chunks": 1, "stopped": "until" if steps < max_steps else "max_steps"}


class ScriptedLlm:
    model_label = "scripted"

    def __init__(self, replies):
        self.replies, self.messages = list(replies), []

    def __call__(self, message):
        self.messages.append(message)
        return agent_runner.LlmReply(self.replies.pop(0), 1000, 50, 7000, 0, 0.1)


@pytest.fixture
def api(tmp_path):
    log = T.run_log.RunLog(tmp_path / "run", meta={"phase": "test"}, caps=T.run_log.Caps(max_cells=4))
    log.begin_episode(7)
    yield T.robo_api.RoboAPI(T.FakeBackend(), log, task=T.TASK, vla=LiftingVla())
    log.close()


def shifted(api, dx):
    data = api._obs_data()
    return {name: {"pos": np.asarray(data[f"{name}_pos"], float) + [dx, 0.0, 0.0],
                   "quat": np.asarray(data[f"{name}_quat"], float)} for name in ("mug", "mat")}


def make_tools(api, object_poses=None):
    return repair.RepairTools(api, SUBTASKS, None, None, 50, object_poses)


def test_estimate_keeps_the_seed_perception_error_after_the_mug_moves(api):
    tools = make_tools(api, shifted(api, 0.01))
    api.backend.state["mug"][:2] += [0.05, -0.02]
    api.backend.obs = api.backend._make_obs()
    est = tools.estimate()["mug_xy_m"]
    np.testing.assert_allclose(est, api._obs_data()["mug_pos"][:2] + [0.01, 0.0], atol=1e-4)


def test_pick_approach_targets_the_estimate_and_clips_the_nudge(api):
    tools = make_tools(api, shifted(api, 0.01))
    tools.to_pick_approach(dx=0.10)  # clipped to 3 cm
    expected = shifted(api, 0.04)
    wps, _ = T.generators.run_skill_sequence(T.robo_api.with_object_poses(api.backend.obs, expected), ["left_mug_pick"],
                                             dict(api.poses), T.TASK, include_initial_waypoint=False)
    np.testing.assert_allclose(api.poses["left_eef_pos"], wps[0]["left_eef"][:3], atol=1e-9)


def test_vla_pick_marks_the_mug_held_and_place_needs_it(api):
    tools = make_tools(api)
    with pytest.raises(RuntimeError):
        tools.to_place_approach()
    status = tools.vla_pick()
    assert status["holding_mug"] and status["mug_dz_cm"] >= 2.0 and api.poses["left_grasp_active"]
    assert api.vla.calls == [2]  # stopped by the 2 cm handoff test


def test_view_exposes_only_the_documented_tools(api):
    view = repair.ToolView(make_tools(api))
    assert sorted(n for n in dir(view) if not n.startswith("_")) == sorted(repair.REPAIR_API)
    with pytest.raises(AttributeError):
        view._api  # noqa: B018


def test_repair_loop_runs_cells_logs_tokens_and_stops_on_done(api):
    llm = ScriptedLlm(["```python\nprint(api.vla_pick())\n```", "DONE"])
    out = repair.repair(llm, api, api.log, make_tools(api), "vla_pick_failed",
                        {"segments": [{"vla": "pick", "steps": 400, "mug_dz_m": 0.001}]})
    assert out["stop"] == "agent_done" and out["used"] == ["vla_pick"]
    assert "vla_pick_failed" in llm.messages[0] and "holding_mug" in llm.messages[1]
    assert api.log.episode["llm_calls"] == 2 and api.log.episode["input_tokens"] == 16000


def test_repair_loop_refuses_introspection_and_stops_on_give_up(api):
    llm = ScriptedLlm(["```python\nprint(api.__class__)\n```", "GIVE_UP"])
    out = repair.repair(llm, api, api.log, make_tools(api), "PICK_AND_PLACE_MUG_failed", {})
    assert out["stop"] == "give_up" and out["used"] == []
    assert llm.messages[1].startswith("Output of cell 1:\nGUARD:") and "vla_pick" in llm.messages[1]


def test_skill_place_releases_and_tools_are_limited_to_two_calls(api):
    tools = make_tools(api)
    tools.vla_pick()
    tools.skill_place(dx=0.01)
    assert not tools.check()["holding_mug"] and api.poses["left_grasp_active"] is False
    tools.vla_pick()
    with pytest.raises(RuntimeError, match="already used 2 times"):
        tools.vla_pick()


def test_estimate_returns_mug_and_mat(api):
    out = make_tools(api, shifted(api, 0.01)).estimate()
    np.testing.assert_allclose(out["mat_xy_m"], api._obs_data()["mat_pos"][:2] + [0.01, 0.0], atol=1e-4)
    assert "mug_xy_m" in out
