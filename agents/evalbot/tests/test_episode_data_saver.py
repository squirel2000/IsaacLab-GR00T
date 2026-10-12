"""Tests for utils/episode_data_saver.py's additive object-pose/subtask diagnostic
columns: the existing parquet/CSV/mp4/meta schema must be unchanged for tasks that
don't pass obs_diag_list/final_diag/first_step_diag (can-sorting, G1, ...), and the new
columns/keys must show up correctly when a task (pour-water) does.

Same convention as the other evalbot tests: unittest, explicit sys.path setup, no
pytest. Runs real cv2/pandas/matplotlib I/O against a tempdir -- no IsaacSim/GPU needed,
this module has no isaaclab import.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

from utils.episode_data_saver import EpisodeDataSaver  # noqa: E402


def _make_saver(output_dir, num_joints=4):
    return EpisodeDataSaver(
        output_dir=output_dir,
        action_joint_names_list=[f"joint_{i}" for i in range(num_joints)],
        video_fps=10.0,
        step_dt=0.1,
        task_description=["test task"],
    )


def _synthetic_episode(num_steps=3, num_joints=4, h=8, w=8):
    image_list = [np.zeros((h, w, 3), dtype=np.uint8) for _ in range(num_steps)]
    action_list = [np.full(num_joints, float(i), dtype=np.float32) for i in range(num_steps)]
    joint_pos_list = [np.full(num_joints, float(i) + 0.5, dtype=np.float32) for i in range(num_steps)]
    return image_list, action_list, joint_pos_list


class EpisodeDataSaverBaselineUnchangedTest(unittest.TestCase):
    """Tasks that don't pass the new diag kwargs must get exactly the old schema."""

    def test_parquet_and_meta_unaffected_when_diag_omitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            saver = _make_saver(tmp)
            image_list, action_list, joint_pos_list = _synthetic_episode()
            saver.save_episode(1, image_list, action_list, joint_pos_list, "success")

            episode_dir = Path(tmp) / "success" / "episode_001"
            df = pd.read_parquet(episode_dir / "episode_001.parquet")
            self.assertEqual(
                list(df.columns),
                ["observation.state", "action", "timestamp", "frame_index",
                 "episode_index", "index", "task_index"],
            )

            meta = json.loads((episode_dir / "episode_001_meta.json").read_text())
            self.assertNotIn("final_diag", meta)
            self.assertNotIn("first_step_diag", meta)


class EpisodeDataSaverDiagColumnsTest(unittest.TestCase):
    def test_extra_columns_written_when_obs_diag_list_given(self):
        with tempfile.TemporaryDirectory() as tmp:
            saver = _make_saver(tmp)
            image_list, action_list, joint_pos_list = _synthetic_episode(num_steps=3)
            obs_diag_list = [
                {"obs.mug_pose": [0.1, 0.2, 0.3, 1.0, 0.0, 0.0, 0.0], "obs.subtask.mug_placed": False},
                {"obs.mug_pose": [0.1, 0.2, 0.35, 1.0, 0.0, 0.0, 0.0], "obs.subtask.mug_placed": False},
                {"obs.mug_pose": [0.3, 0.0, 0.6, 1.0, 0.0, 0.0, 0.0], "obs.subtask.mug_placed": True},
            ]
            final_diag = {"mug_placed": True, "bottle_xy_dist": 0.01, "bottle_height_dist": 0.005,
                          "left_hand_dist": 0.02, "right_hand_dist": 0.03}
            first_step_diag = {"hand_joint_state": [0.5, 1.5, 2.5, 3.5]}

            saver.save_episode(2, image_list, action_list, joint_pos_list, "success",
                                obs_diag_list=obs_diag_list, final_diag=final_diag,
                                first_step_diag=first_step_diag)

            episode_dir = Path(tmp) / "success" / "episode_002"
            df = pd.read_parquet(episode_dir / "episode_002.parquet")
            self.assertIn("obs.mug_pose", df.columns)
            self.assertIn("obs.subtask.mug_placed", df.columns)
            # Original columns still present and untouched.
            for col in ["observation.state", "action", "timestamp", "frame_index",
                        "episode_index", "index", "task_index"]:
                self.assertIn(col, df.columns)
            self.assertEqual(len(df), 3)
            self.assertEqual(list(df["obs.subtask.mug_placed"]), [False, False, True])
            np.testing.assert_allclose(df["obs.mug_pose"].iloc[2], [0.3, 0.0, 0.6, 1.0, 0.0, 0.0, 0.0])

            meta = json.loads((episode_dir / "episode_002_meta.json").read_text())
            self.assertEqual(meta["final_diag"], final_diag)
            self.assertEqual(meta["first_step_diag"], first_step_diag)

    def test_key_missing_from_some_steps_is_null_not_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            saver = _make_saver(tmp)
            image_list, action_list, joint_pos_list = _synthetic_episode(num_steps=3)
            # "obs.hand_pos_left" only shows up from step 1 onward (simulates a
            # sensor lookup that started failing/succeeding mid-episode).
            obs_diag_list = [
                {},
                {"obs.hand_pos_left": [0.1, 0.2, 0.3]},
                {"obs.hand_pos_left": [0.1, 0.2, 0.35]},
            ]
            saver.save_episode(3, image_list, action_list, joint_pos_list, "success",
                                obs_diag_list=obs_diag_list)

            episode_dir = Path(tmp) / "success" / "episode_003"
            df = pd.read_parquet(episode_dir / "episode_003.parquet")
            self.assertEqual(len(df), 3)
            self.assertIsNone(df["obs.hand_pos_left"].iloc[0])


if __name__ == "__main__":
    unittest.main()
