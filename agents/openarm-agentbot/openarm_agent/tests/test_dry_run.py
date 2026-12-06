import json

import numpy as np
import pytest
import test_robo_api as T

from openarm_agent.graph.edit.kinematics import KinematicBackend
from openarm_agent.runtime.results import CallResult


@pytest.mark.parametrize("approach", [False, True])
def test_dry_run_preserves_player_and_real_actions(tmp_path, approach):
    def run(name, dry):
        backend = T.FakeBackend()
        log = T.run_log.RunLog(tmp_path / name, meta={})
        api = T.robo_api.RoboAPI(backend, log, task=T.TASK)
        target = {"pos": [0.4, 0.2, 0.8], "quat": [1, 0, 0, 0]}
        motion = (lambda **kw: api.run_skill_to_approach(T.LEFT_MUG_FLOW[0], clear_m=0.01, **kw)) if approach else (
            lambda **kw: api.move_hand("left", target, **kw))
        actions = []
        step = backend.step

        def record(action):
            actions.append(np.asarray(action).copy())
            return step(action)

        backend.step = record
        if dry:
            player_before = vars(api.player).copy()
            poses = api.poses
            dry_result = motion(dry_run=True)
            assert isinstance(dry_result, CallResult)
            assert dry_result["reachable"] is None
            assert dry_result.warnings == ["no joint state: kinematic check skipped"]
            assert not actions and api.poses is poses
            assert all(value is vars(api.player)[key] for key, value in player_before.items())
        result = motion()
        log.close()
        if dry:
            row = json.loads((tmp_path / name / "calls.jsonl").read_text().splitlines()[0])
            assert row["args"]["dry_run"] and row["sim_steps"] == 0
            assert dry_result["steps"] == result["steps"]
        return actions

    np.testing.assert_array_equal(run("dry-first", True), run("real-only", False))


def test_kinematic_targets_use_measured_joint_state(tmp_path):
    objects = {"mug": {"pos": [0.45, 0.12, 0.60], "quat": [1, 0, 0, 0]}}
    backend = KinematicBackend(objects)
    backend.seed_joints({"openarm_left_joint1": 0.5})
    initial_q = backend.q.copy()
    log = T.run_log.RunLog(tmp_path / "run", meta={})
    api = T.robo_api.RoboAPI(backend, log, task=T.TASK)
    target = {"pos": api.poses["left_eef_pos"], "quat": api.poses["left_eef_quat"]}
    try:
        reachable = api.move_hand("left", target, dry_run=True)
        unreachable = api.move_hand("left", dict(target, pos=[2.0, 1.0, 1.0]), dry_run=True)
        assert reachable["reachable"] is True and reachable["pos_err_m"] < 0.01
        assert unreachable["reachable"] is False and unreachable["pos_err_m"] > 0.025
        assert reachable["min_clearance_m"] is not None
        assert len(unreachable["joint_limit_hits"]) == len(set(unreachable["joint_limit_hits"]))
        assert backend.physics_steps == 0
        np.testing.assert_array_equal(backend.q, initial_q)
    finally:
        log.close()
