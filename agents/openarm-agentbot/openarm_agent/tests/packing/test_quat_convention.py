"""Packing M1.2: one quaternion convention for Isaac Lab 3.0 (XYZW).

Each test first reproduces the 2.3.2 -> 3.0 failure it guards against, then checks the new code.
"""

import ast
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from openarm_agent import GR00T_SCRIPT_ROOT
from openarm_agent.runtime import quat

if quat.SIM_QUAT_ORDER != "xyzw":
    pytest.skip("Isaac Lab 3.0 gr00t_script not loaded (legacy snapshot run)", allow_module_level=True)

from openarm_agent.runtime import action_coord  # noqa: E402

COLLECTOR = Path(GR00T_SCRIPT_ROOT) / "data_collect_agent.py"
RNG = np.random.default_rng(7)


def random_xyzw(n):
    return Rotation.random(n, random_state=11).as_quat()


def test_order_is_detected_from_gr00t_script():
    assert quat.detect_order() == "xyzw"
    assert quat.detect_order(lambda q: np.asarray(q)[[1, 2, 3, 0]]) == "wxyz"
    with pytest.raises(RuntimeError):
        quat.detect_order(lambda q: np.zeros(4))


def test_reproduce_identity_read_in_the_wrong_order():
    """2.3.2 identity literal (1,0,0,0) read as XYZW is a 180 deg turn about X (robot spawned upside down)."""
    wrong = quat.to_rotation([1.0, 0.0, 0.0, 0.0], order="xyzw")
    assert np.isclose(np.degrees(wrong.magnitude()), 180.0)
    np.testing.assert_allclose(np.abs(wrong.as_rotvec() / wrong.magnitude()), [1.0, 0.0, 0.0], atol=1e-12)
    assert np.isclose(quat.to_rotation(quat.identity()).magnitude(), 0.0)


def test_reproduce_hardcoded_reorder_on_xyzw_data():
    """The old sim_backend/pose code `Rotation.from_quat(q[[1, 2, 3, 0]])` is wrong on 3.0 data; quat.to_rotation is not."""
    for q in random_xyzw(20):
        truth = Rotation.from_quat(q)
        old = Rotation.from_quat(q[[1, 2, 3, 0]])
        assert np.degrees((old * truth.inv()).magnitude()) > 1.0
        assert np.degrees((quat.to_rotation(q) * truth.inv()).magnitude()) < 1e-9


def test_compose_and_relative_pose_round_trip():
    for q in random_xyzw(10):
        frame_pos = RNG.normal(size=3)
        xyz = RNG.normal(scale=0.1, size=3)
        rpy = RNG.uniform(-80, 80, size=3)
        pos, q_world = quat.compose_rel_pose(frame_pos, q, xyz, rpy)
        xyz_back, rpy_back = quat.relative_pose(frame_pos, q, pos, q_world)
        np.testing.assert_allclose(xyz_back, xyz, atol=1e-12)
        np.testing.assert_allclose(rpy_back, rpy, atol=1e-9)


def _collector_functions():
    """quaternion_multiply and the OpenArm offsets of the 3.0 collector, taken from its source (not copied)."""
    tree = ast.parse(COLLECTOR.read_text())
    funcs = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    namespace = {"torch": pytest.importorskip("torch")}
    exec(compile(ast.Module([funcs["quaternion_multiply"]], []), str(COLLECTOR), "exec"), namespace)
    offsets = {}
    for node in ast.walk(funcs["adjust_action_coord"]):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id.endswith("_Q_IN_WORLD"):
            offsets[node.targets[0].id] = ast.literal_eval(node.value)
    return namespace["quaternion_multiply"], offsets


def test_action_coord_equals_the_3_0_collector():
    torch = pytest.importorskip("torch")
    collector_multiply, offsets = _collector_functions()
    assert tuple(offsets["LEFT_Q_IN_WORLD"]) == action_coord.LEFT_Q_IN_WORLD
    assert tuple(offsets["RIGHT_Q_IN_WORLD"]) == action_coord.RIGHT_Q_IN_WORLD
    for left, right in zip(random_xyzw(10), random_xyzw(10)[::-1]):
        action = np.concatenate([RNG.normal(size=3), left, RNG.normal(size=3), right, RNG.uniform(0, 1, 12)])
        ours = action_coord.adjust_action_coord(action)
        theirs_l = collector_multiply(torch.tensor(action[None, 3:7], dtype=torch.float64), offsets["LEFT_Q_IN_WORLD"])
        theirs_r = collector_multiply(torch.tensor(action[None, 10:14], dtype=torch.float64), offsets["RIGHT_Q_IN_WORLD"])
        np.testing.assert_allclose(ours[3:7], theirs_l.numpy()[0], atol=1e-12)
        np.testing.assert_allclose(ours[10:14], theirs_r.numpy()[0], atol=1e-12)
        np.testing.assert_array_equal(ours[[0, 1, 2, 7, 8, 9]], action[[0, 1, 2, 7, 8, 9]])
        np.testing.assert_array_equal(ours[14:], action[14:])


def test_reproduce_old_left_offset_is_180_deg_off():
    """The 2.3.2 left offset (Ry(-90), WXYZ) vs the 3.0 one: 180 deg about X in the hand frame (URDF converter change)."""
    old_left = quat.to_rotation(action_coord.EEF_OFFSETS["wxyz"]["left"], order="wxyz")
    new_left = quat.to_rotation(action_coord.EEF_OFFSETS["xyzw"]["left"], order="xyzw")
    delta = old_left.inv() * new_left
    assert np.isclose(np.degrees(delta.magnitude()), 180.0, atol=0.1)
    np.testing.assert_allclose(np.abs(delta.as_rotvec() / delta.magnitude()), [1.0, 0.0, 0.0], atol=1e-3)
    old_right = quat.to_rotation(action_coord.EEF_OFFSETS["wxyz"]["right"], order="wxyz")
    new_right = quat.to_rotation(action_coord.EEF_OFFSETS["xyzw"]["right"], order="xyzw")
    assert np.degrees((old_right.inv() * new_right).magnitude()) < 0.1


def test_legacy_order_still_supported():
    q_wxyz = np.array([0.92388, 0.0, 0.0, -0.38268])
    assert np.isclose(quat.yaw_deg(q_wxyz, order="wxyz"), -45.0, atol=1e-3)
    adjusted = action_coord.adjust_action_coord(np.r_[np.zeros(3), 1, 0, 0, 0, np.zeros(3), 1, 0, 0, 0], order="wxyz")
    np.testing.assert_allclose(adjusted[3:7], action_coord.EEF_OFFSETS["wxyz"]["left"])
