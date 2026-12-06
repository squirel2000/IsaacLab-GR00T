"""Unit tests for harness/analysis/stage_table.py -- the per-episode task-stage proxy computed
from the eval's saved joint states (L-grasp -> L-carry -> L-release -> R-grasp -> R-release ->
success), on synthetic state arrays. Same convention as the other evalbot tests: unittest,
explicit sys.path, no pytest.
"""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

from analysis import stage_table as st  # noqa: E402

T = 200
SKIP = st.SKIP_STEPS


def _states(t=T):
    return np.zeros((t, 26), dtype=np.float32)


def _close_left(s, start, stop, value=0.8):
    s[start:stop, 14:18] = value


def _close_right(s, start, stop, value=0.8):
    s[start:stop, 20:24] = value


def _full_left(s):
    _close_left(s, 50, 120)
    s[50:120, :7] = np.linspace(0, 0.5, 70)[:, None]  # arm moves 0.5*sqrt(7) in joint space
    s[120:, 14:18] = 0.1                                # opened again -> release


class ConstantsTest(unittest.TestCase):
    def test_thresholds_are_the_documented_ones(self):
        self.assertEqual((st.CLOSED, st.OPEN, st.CARRY, st.SKIP_STEPS), (0.5, 0.2, 0.3, 30))
        self.assertEqual(st.STAGES, ["L-grasp", "L-carry", "L-release", "R-grasp", "R-release",
                                     "success"])

    def test_docstring_warns_it_cannot_tell_placing_from_dropping(self):
        self.assertIn("cannot tell", st.__doc__)
        self.assertIn("dropping", st.__doc__)


class EpisodeStagesTest(unittest.TestCase):
    def test_idle_episode_reaches_nothing(self):
        out = st.episode_stages(_states(), success=False)
        self.assertEqual(out, dict.fromkeys(st.STAGES, False))

    def test_success_flag_is_passed_through(self):
        self.assertTrue(st.episode_stages(_states(), success=True)["success"])

    def test_full_left_then_right_sequence(self):
        s = _states()
        _full_left(s)
        _close_right(s, 140, 170)       # right grasp, then open (0) -> release
        out = st.episode_stages(s, success=True)
        self.assertEqual(out, dict.fromkeys(st.STAGES, True))

    def test_post_reset_last_row_does_not_count_as_a_release(self):
        # The eval's last logged state is the post-reset init pose (fingers open). A hand still
        # closed at timeout must NOT read as "released" because of it.
        s = _states()
        _full_left(s)
        _close_right(s, 150, T)            # right hand closed until the episode ends
        s[-1, :] = 0.0                     # post-reset init row: fingers open
        out = st.episode_stages(s, success=False)
        self.assertTrue(out["R-grasp"])
        self.assertFalse(out["R-release"])

    def test_left_grasp_without_carry(self):
        s = _states()
        _close_left(s, 50, 120)          # closed but arm never moves
        s[120:, 14:18] = 0.0
        out = st.episode_stages(s, success=False)
        self.assertTrue(out["L-grasp"])
        self.assertFalse(out["L-carry"])
        self.assertFalse(out["L-release"])  # release requires a carry

    def test_carry_threshold_is_joint_space_norm_above_0_3(self):
        s = _states()
        _close_left(s, 50, 120)
        s[50:120, 0] = np.linspace(0, 0.29, 70)   # norm 0.29 < 0.3
        self.assertFalse(st.episode_stages(s, False)["L-carry"])
        s[50:120, 0] = np.linspace(0, 0.31, 70)
        self.assertTrue(st.episode_stages(s, False)["L-carry"])

    def test_carry_counts_only_while_closed(self):
        s = _states()
        _close_left(s, 50, 60)
        s[70:, 0] = 1.0                       # arm moves only after the hand reopened
        self.assertFalse(st.episode_stages(s, False)["L-carry"])

    def test_carry_without_release_when_hand_stays_closed(self):
        s = _states()
        _close_left(s, 50, T)
        s[50:, :7] = np.linspace(0, 0.5, T - 50)[:, None]
        out = st.episode_stages(s, False)
        self.assertTrue(out["L-carry"])
        self.assertFalse(out["L-release"])

    def test_release_needs_open_below_0_2_after_the_last_closed_step(self):
        s = _states()
        _full_left(s)
        s[120:, 14:18] = 0.3                  # half-open: neither closed nor open
        self.assertFalse(st.episode_stages(s, False)["L-release"])
        s[150:, 14:18] = 0.19
        self.assertTrue(st.episode_stages(s, False)["L-release"])

    def test_closed_threshold_is_strictly_above_0_5(self):
        s = _states()
        _close_left(s, 50, 60, value=0.5)
        self.assertFalse(st.episode_stages(s, False)["L-grasp"])
        _close_left(s, 50, 60, value=0.51)
        self.assertTrue(st.episode_stages(s, False)["L-grasp"])

    def test_first_30_steps_are_skipped(self):
        s = _states()
        _close_left(s, 0, SKIP)               # previous-episode carry-over
        _close_right(s, 0, SKIP)
        self.assertEqual(st.episode_stages(s, False), dict.fromkeys(st.STAGES, False))
        _close_right(s, SKIP, SKIP + 1)
        self.assertTrue(st.episode_stages(s, False)["R-grasp"])

    def test_right_grasp_and_release(self):
        s = _states()
        _close_right(s, 60, T)
        out = st.episode_stages(s, False)
        self.assertTrue(out["R-grasp"])
        self.assertFalse(out["R-release"])
        s[150:, 20:24] = 0.1
        self.assertTrue(st.episode_stages(s, False)["R-release"])

    def test_uses_finger_dims_only(self):
        s = _states()
        s[50:, 18:20] = 0.9                   # left thumb dims, not in 14:18
        s[50:, 24:26] = 0.9                   # right thumb dims, not in 20:24
        self.assertEqual(st.episode_stages(s, False), dict.fromkeys(st.STAGES, False))

    def test_short_episode(self):
        self.assertEqual(st.episode_stages(_states(10), True),
                         dict(dict.fromkeys(st.STAGES, False), success=True))

    def test_rejects_wrong_state_width(self):
        with self.assertRaises(ValueError):
            st.episode_stages(np.zeros((50, 14)), False)


class TableTest(unittest.TestCase):
    def test_count_and_format(self):
        a = dict.fromkeys(st.STAGES, True)
        b = dict(dict.fromkeys(st.STAGES, False), **{"L-grasp": True})
        counts = st.count_stages([a, b])
        self.assertEqual(counts["L-grasp"], 2)
        self.assertEqual(counts["success"], 1)
        line = st.format_row("v2_step8000", 2, counts)
        self.assertTrue(line.startswith("v2_step8000"))
        self.assertIn("n=  2", line)
        self.assertIn("L-grasp   2", line)
        self.assertIn("success   1", line)

    def test_is_success_path(self):
        self.assertTrue(st.is_success_path("/r/tag/x/success/episode_1/episode_1.parquet"))
        self.assertFalse(st.is_success_path("/r/tag/x/failure/episode_1/episode_1.parquet"))

    def test_parse_label_args(self):
        self.assertEqual(st.parse_label_args(["a=tag_a", "b=tag=b"]),
                         [("a", "tag_a"), ("b", "tag=b")])
        for bad in (["noequals"], ["=tag"], ["label="]):
            with self.assertRaises(SystemExit):
                st.parse_label_args(bad)

    def test_default_root_is_the_isaaclab_infer_record_dir(self):
        self.assertEqual(st.DEFAULT_ROOT, "engines/sim/IsaacLab/output/infer_record")
        self.assertEqual(st.resolve_root(st.DEFAULT_ROOT),
                         st.REPO_ROOT / "engines/sim/IsaacLab/output/infer_record")
        self.assertEqual(st.resolve_root("/abs/root"), Path("/abs/root"))


class CliTest(unittest.TestCase):
    """main() over a fake infer_record tree, with the parquet reader swapped for arrays."""

    def test_end_to_end(self):
        full = _states()
        _full_left(full)
        _close_right(full, 140, 170)
        with tempfile.TemporaryDirectory() as d:
            files = {}
            for kind, i, arr in (("success", 0, full), ("failure", 1, _states())):
                f = Path(d) / "tagA" / "Isaac-Task" / kind / f"episode_{i}" / f"episode_{i}.parquet"
                f.parent.mkdir(parents=True)
                f.write_bytes(b"")
                files[str(f)] = arr
            orig = st.load_states
            st.load_states = lambda path: files[str(path)]
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = st.main(["--root", d, "A=tagA", "B=missing"])
            finally:
                st.load_states = orig
        out = buf.getvalue().splitlines()
        self.assertEqual(rc, 0)
        self.assertTrue(out[0].startswith("A"))
        self.assertIn("n=  2", out[0])
        self.assertIn("L-grasp   1", out[0])
        self.assertIn("success   1", out[0])
        self.assertEqual(out[1].split(), ["B", "no", "episodes"])

    def test_requires_at_least_one_label(self):
        with self.assertRaises(SystemExit):
            st.main([])


if __name__ == "__main__":
    unittest.main()
