"""OpenArm kinematic replay tests using the CPU backend and recorded M4 labels."""

import importlib
import json
from pathlib import Path

import numpy as np
import pytest

importlib.import_module("test_robo_api")  # Set the collector's robot type offline.
from openarm_agent.graph.edit import gate, kinematics as kin
from openarm_agent.registry.skill_registry import Registry

FIXTURES = Path(__file__).parent / "fixtures"
DATA = kin.RUN_DIR.parent / "m4/data"


def _episode(arm, seed):
    with (DATA / f"{arm}.episodes.jsonl").open() as log:
        return next(row for row in map(json.loads, log) if row["seed"] == seed)


@pytest.mark.parametrize("seed", [4111, 4127, 4180])
def test_link_origin_fk_matches_recorded_handoff(seed):
    diag = _episode("m4b_direct", seed)["checks"]["segments"][0]["diag_gt"]
    backend = kin.KinematicBackend()
    for name, value in diag["left_joints"].items():
        backend.q[backend.model.joints[backend.model.getJointId(name)].idx_q] = value
    # Log rounding is 0.1 mm per position axis and 0.1 mrad per joint.
    # Allow 0.2 mm for rounding propagated through the arm and hand chain.
    for name, pos in backend.body_positions(diag["bodies"]).items():
        assert np.linalg.norm(pos - diag["bodies"][name]) < 0.0002, name


def test_one_action_reduces_error_and_right_arm_holds():
    backend = kin.KinematicBackend()
    motion = kin._motion_api()
    player = motion.TrajectoryPlayer(backend.env, backend.obs, **motion.TRAJECTORY_PLAYER_CONFIG)
    action = kin.adjust_action_coord(player.get_idle_action_np())
    left_initial = action[:3].copy()
    right_initial = action[7:10].copy()
    action[:3] += [0.015, 0.008, 0.006]
    obs = backend.step(action)
    measured = motion.TrajectoryPlayer.extract_task_specific_obs_data(obs)
    assert np.linalg.norm(measured["left_eef_pos"] - action[:3]) < np.linalg.norm(left_initial - action[:3])
    np.testing.assert_allclose(measured["right_eef_pos"], right_initial, atol=1e-7)
    assert backend.physics_steps == kin.DECIMATION
    assert backend.solve_failures == 0


def test_replay_respects_limits_on_recorded_limit_branch():
    arm, seed = "m4b_clear2", 4127
    with (DATA / f"{arm}.calls.jsonl").open() as log:
        calls = [row for row in map(json.loads, log) if row["seed"] == seed]
    replay = kin.replay_approach(_episode(arm, seed), calls, kin.PathSpec("bench2", 0.05))
    backend = kin.KinematicBackend()
    for name, value in replay["final_joints"].items():
        index = backend.model.joints[backend.model.getJointId(name)].idx_q
        assert backend.model.lowerPositionLimit[index] <= value <= backend.model.upperPositionLimit[index]
    assert any(joint == "openarm_left_joint1" for joint, _ in replay["joint_limit_hits"])
    assert replay["legs"][-1]["leg"] == "descend"


def test_sphere_clearance_at_side_cap_corner_and_inside():
    centers = [[0.039, 0, 0.64], [0, 0, 0.678], [0.039, 0, 0.674],
               [0.039, 0, 0.673], [0, 0, 0.64], [0, 0, 0.59]]
    gaps = kin.sphere_cylinder_clearance(centers, 0.005, [0, 0], 0.6, 0.67, 0.035)
    np.testing.assert_allclose(gaps, [-0.001, 0.003, np.hypot(0.004, 0.004) - 0.005,
                                     0, -0.035, 0.005], atol=1e-12)


def test_graph_gate_default_has_original_static_result(monkeypatch):
    def unexpected_replay(*args, **kwargs):
        pytest.fail("default graph evaluation started a kinematic replay")

    monkeypatch.setattr(kin, "replay_approach", unexpected_replay)
    graph = json.loads((FIXTURES / "graph_pour_water_v1.json").read_text())
    registry = Registry(FIXTURES / "registry_m2.json")
    result = gate.evaluate(graph, [], registry)
    assert gate.evaluate(graph, [], registry, kinematics=None) == result
    assert result["verdict"] == "rejected"
    assert result["structural_issues"] == ["edit changes no behaviour: only component labels or the graph id differ"]
    assert result["graph"] == graph


def test_graph_gate_adds_kinematics_issues_for_the_edited_graph(monkeypatch):
    graph = json.loads((FIXTURES / "graph_pour_water_v2.json").read_text())
    ops = [{"op": "set_arg", "node": "approach_pick", "key": "clear_m", "value": 0.10}]
    episode = {"seed": 4127}

    def replay(row, calls, path):
        assert row is episode
        assert calls == []
        if path == kin.PathSpec():  # the v1 straight baseline reaches this seed
            return {"reached": True, "contact": False, "joint_limit_hits": []}
        assert path == kin.PathSpec("fallback", 0.10)
        return {"reached": False, "contact": True, "joint_limit_hits": [("openarm_left_joint1", 100)]}

    monkeypatch.setattr(kin, "replay_approach", replay)
    registry = Registry(FIXTURES / "registry_m2.json")
    baseline = gate.evaluate(graph, ops, registry)
    result = gate.evaluate(graph, ops, registry, kinematics=lambda new: kin.approach_check(new, [(episode, [])]))
    expected = [
        "kinematics: approach misses on seeds [4127] (joint limit joint1)",
        "kinematics: hand contacts the mug on seeds [4127]",
    ]
    assert result["verdict"] == "rejected"
    assert result["issues"] == baseline["issues"] + expected
    assert result["structural_issues"] == baseline["structural_issues"] + expected


def test_seeds_the_straight_baseline_cannot_reach_are_labeled_not_held_against_an_edit(monkeypatch):
    graph = json.loads((FIXTURES / "graph_pour_water_v2.json").read_text())
    monkeypatch.setattr(kin, "replay_approach",
                        lambda row, calls, path: {"reached": False, "contact": False, "joint_limit_hits": []})
    assert kin.approach_check(graph, [({"seed": 4127}, [])]) == []
    assert kin.approach_check.last_unreachable == [4127]
