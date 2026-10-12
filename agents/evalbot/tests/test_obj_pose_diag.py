"""Tests for utils/obj_pose_diag.py: the pure helpers that extract pour-water
object-pose / subtask-term / hand-position columns from `obs`/`env`, and that
re-implement `task_done`'s per-env math for the episode-summary diagnostics.

Same convention as the other evalbot tests: unittest, explicit sys.path setup, no
pytest, no IsaacSim/torch-GPU dependency -- CPU-only synthetic tensors/arrays.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

from utils.obj_pose_diag import (  # noqa: E402
    BOTTLE_PLACE_POSE,
    LEFT_HAND_INIT_POSE,
    RIGHT_HAND_INIT_POSE,
    compute_final_diag,
    extract_hand_position_columns,
    extract_pose_columns,
    extract_step_diag_columns,
    extract_subtask_columns,
    get_hand_positions,
)


class ExtractPoseColumnsTest(unittest.TestCase):
    def test_extracts_known_pose_terms_batch_of_one(self):
        obs = {
            "scene_obs": {
                "mug_pose": torch.tensor([[0.1, 0.2, 0.3, 1.0, 0.0, 0.0, 0.0]]),
                "bottle_pose": np.array([[0.25, -0.15, 0.67, 1.0, 0.0, 0.0, 0.0]]),
            }
        }
        cols = extract_pose_columns(obs)
        np.testing.assert_allclose(cols["obs.mug_pose"], [0.1, 0.2, 0.3, 1.0, 0.0, 0.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(cols["obs.bottle_pose"], [0.25, -0.15, 0.67, 1.0, 0.0, 0.0, 0.0], atol=1e-6)
        self.assertNotIn("obs.mug_mat_pose", cols)

    def test_missing_scene_obs_group_is_empty_not_a_crash(self):
        self.assertEqual(extract_pose_columns({}), {})
        self.assertEqual(extract_pose_columns({"scene_obs": "not-a-dict"}), {})
        self.assertEqual(extract_pose_columns({"robot_obs": {}}), {})

    def test_malformed_single_term_is_skipped_others_kept(self):
        obs = {
            "scene_obs": {
                "mug_pose": torch.tensor([[1.0, 2.0, 3.0, 1.0, 0.0, 0.0, 0.0]]),
                "bottle_pose": "garbage",
            }
        }
        cols = extract_pose_columns(obs)
        self.assertIn("obs.mug_pose", cols)
        self.assertNotIn("obs.bottle_pose", cols)


class ExtractSubtaskColumnsTest(unittest.TestCase):
    def test_extracts_every_boolean_term(self):
        obs = {
            "subtask_terms": {
                "mug_grasped": torch.tensor([True]),
                "mug_placed": torch.tensor([False]),
                "bottle_grasped": np.array([True]),
                "pouring": np.array([False]),
            }
        }
        cols = extract_subtask_columns(obs)
        self.assertEqual(
            cols,
            {
                "obs.subtask.mug_grasped": True,
                "obs.subtask.mug_placed": False,
                "obs.subtask.bottle_grasped": True,
                "obs.subtask.pouring": False,
            },
        )

    def test_missing_group_is_empty(self):
        self.assertEqual(extract_subtask_columns({}), {})
        self.assertEqual(extract_subtask_columns({"subtask_terms": None}), {})


class FakeFrameData:
    def __init__(self, target_pos_w):
        self.target_pos_w = target_pos_w


class FakeHandFrame:
    def __init__(self, target_pos_w):
        self.data = FakeFrameData(target_pos_w)


class FakeScene(dict):
    def __init__(self, env_origins, entities):
        super().__init__(entities)
        self.env_origins = env_origins


class GetHandPositionsTest(unittest.TestCase):
    def test_matches_task_done_math(self):
        # task_done: hand_frame.data.target_pos_w[:, i, :] - env.scene.env_origins
        target_pos_w = torch.tensor([[[0.15, 0.25, 0.75], [0.15, -0.25, 0.75]]])  # (1 env, 2 frames, 3)
        env_origins = torch.tensor([[0.0, 0.0, 0.0]])
        env = SimpleNamespace(scene=FakeScene(env_origins, {"hand_frame": FakeHandFrame(target_pos_w)}))

        left, right = get_hand_positions(env)
        np.testing.assert_allclose(left, [0.15, 0.25, 0.75], atol=1e-6)
        np.testing.assert_allclose(right, [0.15, -0.25, 0.75], atol=1e-6)

    def test_missing_hand_frame_returns_none_none(self):
        env = SimpleNamespace(scene=FakeScene(torch.zeros(1, 3), {}))
        self.assertEqual(get_hand_positions(env), (None, None))

    def test_scene_without_env_origins_returns_none_none(self):
        env = SimpleNamespace(scene={})  # no env_origins attribute at all, no hand_frame
        self.assertEqual(get_hand_positions(env), (None, None))

    def test_extract_hand_position_columns_wraps_missing_as_empty_dict(self):
        env = SimpleNamespace(scene=FakeScene(torch.zeros(1, 3), {}))
        self.assertEqual(extract_hand_position_columns(env), {})


class ExtractStepDiagColumnsTest(unittest.TestCase):
    def test_merges_all_three_sources(self):
        target_pos_w = torch.tensor([[[0.15, 0.25, 0.75], [0.15, -0.25, 0.75]]])
        env_origins = torch.tensor([[0.0, 0.0, 0.0]])
        env = SimpleNamespace(scene=FakeScene(env_origins, {"hand_frame": FakeHandFrame(target_pos_w)}))
        obs = {
            "scene_obs": {"mug_pose": torch.tensor([[0.1, 0.2, 0.3, 1.0, 0.0, 0.0, 0.0]])},
            "subtask_terms": {"mug_placed": torch.tensor([True])},
        }
        cols = extract_step_diag_columns(obs, env)
        self.assertIn("obs.mug_pose", cols)
        self.assertIn("obs.subtask.mug_placed", cols)
        self.assertIn("obs.hand_pos_left", cols)
        self.assertIn("obs.hand_pos_right", cols)

    def test_task_without_any_of_these_groups_returns_empty(self):
        env = SimpleNamespace(scene=FakeScene(torch.zeros(1, 3), {}))
        obs = {"robot_obs": {"robot_joint_pos": torch.zeros(1, 10)}}
        self.assertEqual(extract_step_diag_columns(obs, env), {})


class ComputeFinalDiagTest(unittest.TestCase):
    def test_exactly_at_targets_is_done(self):
        diag = compute_final_diag(
            mug_placed=True,
            bottle_pos=list(BOTTLE_PLACE_POSE),
            left_hand=list(LEFT_HAND_INIT_POSE),
            right_hand=list(RIGHT_HAND_INIT_POSE),
        )
        self.assertTrue(diag["mug_placed"])
        self.assertTrue(diag["bottle_placed"])
        self.assertTrue(diag["left_hand_back"])
        self.assertTrue(diag["right_hand_back"])
        self.assertTrue(diag["task_done"])
        self.assertAlmostEqual(diag["bottle_xy_dist"], 0.0)
        self.assertAlmostEqual(diag["bottle_height_dist"], 0.0)
        self.assertAlmostEqual(diag["left_hand_dist"], 0.0)
        self.assertAlmostEqual(diag["right_hand_dist"], 0.0)

    def test_far_away_is_not_done(self):
        diag = compute_final_diag(
            mug_placed=False,
            bottle_pos=[5.0, 5.0, 5.0],
            left_hand=[5.0, 5.0, 5.0],
            right_hand=[5.0, 5.0, 5.0],
        )
        self.assertFalse(diag["task_done"])
        self.assertFalse(diag["bottle_placed"])
        self.assertFalse(diag["left_hand_back"])
        self.assertFalse(diag["right_hand_back"])
        self.assertGreater(diag["bottle_xy_dist"], 1.0)

    def test_accepts_torch_tensor_inputs(self):
        diag = compute_final_diag(
            mug_placed=torch.tensor([True]),
            bottle_pos=torch.tensor(list(BOTTLE_PLACE_POSE)),
            left_hand=torch.tensor(list(LEFT_HAND_INIT_POSE)),
            right_hand=torch.tensor(list(RIGHT_HAND_INIT_POSE)),
        )
        self.assertTrue(diag["task_done"])

    def test_accepts_numpy_array_inputs(self):
        diag = compute_final_diag(
            mug_placed=np.array([True]),
            bottle_pos=np.array(BOTTLE_PLACE_POSE),
            left_hand=np.array(LEFT_HAND_INIT_POSE),
            right_hand=np.array(RIGHT_HAND_INIT_POSE),
        )
        self.assertTrue(diag["task_done"])

    def test_mug_not_placed_blocks_done_even_if_everything_else_matches(self):
        diag = compute_final_diag(
            mug_placed=False,
            bottle_pos=list(BOTTLE_PLACE_POSE),
            left_hand=list(LEFT_HAND_INIT_POSE),
            right_hand=list(RIGHT_HAND_INIT_POSE),
        )
        self.assertFalse(diag["task_done"])


if __name__ == "__main__":
    unittest.main()
