"""Tests for the rollout's action-smoothing helpers (utils/filter.py): the per-episode
filter reset and its warm start from the robot's current joint positions.

gr00t_infer_agent.py itself launches IsaacSim at import, so it is not imported here; its
filter logic goes through the pure helpers tested below. Same convention as the other
evalbot tests: unittest, explicit sys.path setup, no pytest.
"""
import sys
import unittest
from pathlib import Path

import torch

HARNESS = Path(__file__).resolve().parent.parent / "harness"
sys.path.insert(0, str(HARNESS))

import numpy as np

from utils.filter import LowPassFilter  # noqa: E402
from utils.joint_mapper import JointMapper, map_joint_pos_to_action_order  # noqa: E402


def _chunk(value, t=4, d=26):
    return torch.full((t, 1, d), float(value))


class LowPassFilterResetTest(unittest.TestCase):
    def test_reset_drops_cross_chunk_state(self):
        f = LowPassFilter(alpha=0.3)
        f.filter(_chunk(10.0))
        self.assertIsNotNone(f.prev_output)
        f.reset()
        self.assertIsNone(f.prev_output)
        # After reset the first step of the next chunk is the raw action, not a blend
        # with the previous episode's last output.
        out = f.filter(_chunk(0.0))
        self.assertTrue(torch.equal(out[0], torch.zeros(1, 26)))

    def test_without_reset_first_step_blends_previous_output(self):
        f = LowPassFilter(alpha=0.3)
        f.filter(_chunk(10.0))
        out = f.filter(_chunk(0.0))
        self.assertTrue(torch.allclose(out[0], torch.full((1, 26), 7.0)))

    def test_reset_with_init_warm_starts_first_output(self):
        # Warm start: reset(init=x) seeds prev_output with x instead of
        # leaving it empty, so the next chunk's first output blends the first raw action with
        # x -- the same math as the old accidental warm start, but with a value we control.
        f = LowPassFilter(alpha=0.3)
        init = torch.full((1, 26), 5.0)
        f.reset(init=init)
        self.assertTrue(torch.equal(f.prev_output, init))
        out = f.filter(_chunk(0.0))
        expected = 0.3 * 0.0 + 0.7 * 5.0
        self.assertTrue(torch.allclose(out[0], torch.full((1, 26), expected)))

    def test_reset_without_init_behaves_as_before(self):
        f = LowPassFilter(alpha=0.3)
        f.filter(_chunk(10.0))
        f.reset()  # no init arg -- same as the pre-E1b reset()
        self.assertIsNone(f.prev_output)
        out = f.filter(_chunk(0.0))
        self.assertTrue(torch.equal(out[0], torch.zeros(1, 26)))

class AlphaOneIsIdentityTest(unittest.TestCase):
    def test_alpha_one_is_exactly_no_filtering_across_chunks(self):
        f = LowPassFilter(alpha=1.0)
        g = torch.Generator().manual_seed(0)
        for _ in range(3):
            a = torch.randn(16, 1, 26, generator=g)
            self.assertTrue(torch.equal(f.filter(a), a))


class MapJointPosToActionOrderTest(unittest.TestCase):
    """E1b: the pure helper behind JointMapper.current_joint_pos_action_order, which builds
    the episode-reset warm-start vector. Tested directly (no JointMapper
    instantiation, which needs env_cfg/robot_articulation) against the mapper's own joint
    names, per the task spec."""

    def test_reorders_by_name(self):
        full_obs_names = ["b", "a", "c"]
        action_names = ["a", "b", "c"]
        pos = np.array([20.0, 10.0, 30.0])  # b=20, a=10, c=30
        out = map_joint_pos_to_action_order(pos, full_obs_names, action_names)
        self.assertEqual(out.shape, (1, 3))
        self.assertTrue(np.array_equal(out, np.array([[10.0, 20.0, 30.0]])))

    def test_identity_order_is_passthrough(self):
        names = list(JointMapper.OPENARM_LINKERHAND_O6_JOINT_NAMES)
        pos = np.arange(len(names), dtype=np.float64)
        out = map_joint_pos_to_action_order(pos, names, names)
        self.assertTrue(np.array_equal(out, pos.reshape(1, -1)))

    def test_missing_action_joint_raises(self):
        with self.assertRaises(KeyError):
            map_joint_pos_to_action_order(np.array([1.0, 2.0]), ["a", "b"], ["a", "c"])

    def test_matches_joint_mapper_action_joint_names(self):
        # The mapper's own OPENARM_LINKERHAND_O6_JOINT_NAMES is exactly the arm+hand action
        # order (26 dims: arms 0-13, hands 14-25) the LowPass filter and arm_action_indices
        # operate on -- the same order this helper must produce.
        names = JointMapper.OPENARM_LINKERHAND_O6_JOINT_NAMES
        self.assertEqual(len(names), 26)
        shuffled_obs = names[10:] + names[:10]
        pos = np.array([float(i) for i in range(len(shuffled_obs))])
        out = map_joint_pos_to_action_order(pos, shuffled_obs, names)
        expected = np.array([[float(shuffled_obs.index(n)) for n in names]])
        self.assertTrue(np.array_equal(out, expected))


if __name__ == "__main__":
    unittest.main()
