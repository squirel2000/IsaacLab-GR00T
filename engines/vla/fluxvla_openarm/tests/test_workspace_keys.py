import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "agents" / "shared" / "tools"))

from workspace_paths import ws_path  # noqa: E402


class WorkspaceKeysTest(unittest.TestCase):
    def test_fluxvla_key_points_at_pinned_gitlink(self):
        p = ws_path("fluxvla")
        self.assertEqual(p, ROOT / "engines" / "vla" / "FluxVLA")
        self.assertTrue((p / "fluxvla" / "engines" / "runners" / "serving" / "serve.py").is_file())

    def test_overlay_key_points_at_overlay_dir(self):
        self.assertEqual(ws_path("fluxvla_openarm"), ROOT / "engines" / "vla" / "fluxvla_openarm")


if __name__ == "__main__":
    unittest.main()
