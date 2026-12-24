"""Unit tests for the H100-local-first, else-OneDrive dataset reuse check."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "shared" / "tools" / "common"))

import dataset_fetch as df


class EnsureDatasetOnPegasusTests(unittest.TestCase):
    def test_reuses_existing_h100_dataset(self):
        fake_session = object()
        with mock.patch("dataset_fetch.pg.sh", return_value=("EXISTS", 0)) as m_sh:
            path = df.ensure_dataset_on_pegasus(
                fake_session, "pour_water",
                {"h100_datasets_dir": "/data/VLA/datasets"},
                {"onedrive": {"base": "onedrive:Humanoid Robot/Datasets"}})
        self.assertEqual(path, "/data/VLA/datasets/pour_water")
        # only the existence check ran -- no rclone pull attempted
        self.assertEqual(m_sh.call_count, 1)

    def test_pulls_from_onedrive_when_absent(self):
        fake_session = object()
        calls = []

        def _fake_sh(s, cmd, timeout=60):
            calls.append(cmd)
            if "test -d" in cmd:
                return ("MISSING", 0)
            return ("done", 0)

        with mock.patch("dataset_fetch.pg.sh", side_effect=_fake_sh):
            path = df.ensure_dataset_on_pegasus(
                fake_session, "pour_water",
                {"h100_datasets_dir": "/data/VLA/datasets"},
                {"onedrive": {"base": "onedrive:Humanoid Robot/Datasets"}})
        self.assertEqual(path, "/data/VLA/datasets/pour_water")
        self.assertTrue(any("rclone copy" in c for c in calls))
