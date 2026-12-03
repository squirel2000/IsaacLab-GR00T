"""Compare the new plan with RoboAPI's actual actions on existing fakes."""

import importlib

import numpy as np
import pytest

T = importlib.import_module("test_robo_api")
P4 = importlib.import_module("test_phase4")
from openarm_agent.rl_grasp.base_plan import build_pick, build_perturbation, error_direction


@pytest.mark.parametrize("offset_mm", [0, 3, 10])
@pytest.mark.parametrize("drop_deg", [None, 5])
def test_complete_plan_matches_robo_api(tmp_path, offset_mm, drop_deg):
    backend = P4.RigidBackend(drop_deg=drop_deg)
    log = T.run_log.RunLog(tmp_path / "reference", record_video=False)
    api = T.robo_api.RoboAPI(backend, log)
    data = api._obs_data()
    mug = {"pos": data["mug_pos"].copy(), "quat": data["mug_quat"]}
    angle = error_direction(7000)
    mug["pos"][:2] += offset_mm / 1000 * np.array([np.cos(angle), np.sin(angle)])
    offsets = {stage: {key: np.array(value, float) for key, value in {
        "approach_xyz": [0.003, -0.002, 0.01], "approach_rot": [1, 2, -1],
        "action_xyz": [0.001, 0, 0], "action_rot": [0, 0, 1],
        "leave_xyz": [0, 0, 0.01], "leave_rot": [1, 0, 0]}.items()} for stage in ("pick", "place")}
    player = T.tp.TrajectoryPlayer(backend.env, backend.obs, **T.robo_api.TRAJECTORY_PLAYER_CONFIG)
    pick = build_pick(backend.obs, player, mug, offsets)
    api.run_skills(["left_mug_pick"], pose_offsets=offsets, object_poses={"mug": mug})
    np.testing.assert_allclose([T.action_coord.adjust_action_coord(a) for a in pick.actions], backend.actions, atol=1e-12)
    assert 0 < pick.close_start < pick.pick_end
    data = api._obs_data()
    plan = build_perturbation(pick, player, data["left_eef_pos"], data["left_eef_quat"])
    result = P4.grasp_verify.perturb_test(api)
    actual = np.asarray(backend.actions)
    expected = np.asarray([T.action_coord.adjust_action_coord(a) for a in plan.actions])
    np.testing.assert_allclose(expected[:len(actual)], actual, atol=1e-12)
    if drop_deg is None:
        assert len(expected) == len(actual)
        assert plan.axis_ends["yaw"] == len(actual)
        assert result["passed"]
    assert player.steps_per_movement_segment == 75
    padded = plan.padded(1200)
    np.testing.assert_array_equal(padded[-1], plan.actions[-1])
    with pytest.raises(ValueError):
        plan.padded(2)
    log.close()


def test_error_direction_matches_p45_formula():
    for seed in (7000, 7029):
        assert error_direction(seed) == float(np.random.default_rng(10_000 + seed).uniform(0, 2 * np.pi))
