"""Tests for the cross-backend wiring in run_eval.py that a dm05 (HTTP/Flask) run needs
alongside the incumbent ZMQ backends (gr00t/starvla/rldx): the dataset-name flag DM0.5
needs to serve our state_desc instead of its own "demo" default, the OPENDM_DATA_PATH
export that makes that dataset importable at all, and the per-backend server_ready_string
override (a Flask server never prints GR00T's ready string).

Same convention as test_dm05_client_adapter.py: unittest, explicit sys.path setup
(run_eval.py imports numpy-free stdlib + yaml + the local `analysis` package, all
present under env_isaaclab), no pytest.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import run_eval


class ServerCmdDm05Test(unittest.TestCase):
    """C1: the dm05 server must be launched with --data-config.dataset-name, or it
    silently serves under OpenDM's built-in 14-dim ALOHA state_desc (dataset_name
    defaults to "demo" inside OpenDM, and "demo" is always registered)."""

    def test_dataset_name_defaults_to_openarm_o6_pourwater(self):
        cfg = {"port": 7891}
        cmd = run_eval.server_cmd("dm05", cfg, Path("/ckpt"))
        self.assertIn("--data-config.dataset-name", cmd)
        i = cmd.index("--data-config.dataset-name")
        self.assertEqual(cmd[i + 1], "openarm_o6_pourwater")

    def test_dataset_name_is_overridable_from_config(self):
        cfg = {"port": 7891, "dataset_name": "some_other_dataset"}
        cmd = run_eval.server_cmd("dm05", cfg, Path("/ckpt"))
        i = cmd.index("--data-config.dataset-name")
        self.assertEqual(cmd[i + 1], "some_other_dataset")

    def test_other_backends_unaffected(self):
        # gr00t/starvla/rldx dispatch must stay untouched by the dm05-only flag.
        cmd = run_eval.server_cmd("gr00t", {"port": 5555, "embodiment_tag": "new_embodiment"}, Path("/ckpt"))
        self.assertNotIn("--data-config.dataset-name", cmd)


class ServerWorkdirActivateDm05Test(unittest.TestCase):
    """C2: the dm05 activation string must export OPENDM_DATA_PATH, or the dataset
    registered by task 3 (openarm_o6_dataset.py) is never imported by OpenDM's loader
    and the C1 fix above has nothing to resolve --data-config.dataset-name against."""

    def test_exports_opendm_data_path_pointing_at_the_registration_dir(self):
        cfg = {"opendm_repo": "engines/vla/opendm"}
        env = {"conda_sh": "/opt/conda/etc/profile.d/conda.sh"}
        _, activate = run_eval.server_workdir_activate("dm05", cfg, env)
        self.assertIn("export OPENDM_DATA_PATH=", activate)
        # agents/dm05-trainbot was retired; the registration file now lives under
        # agents/vla-trainbot/models/dm05/configs/ (found + fixed live 2026-09-25 when the
        # stale reference caused a real AssertionError in Task 11's dm05 LOCAL_EVAL).
        expected = str(run_eval.resolve_path("agents/vla-trainbot/models/dm05/configs"))
        self.assertIn(expected, activate)

    def test_other_backends_do_not_export_it(self):
        env = {"conda_sh": "/opt/conda/etc/profile.d/conda.sh"}
        _, activate = run_eval.server_workdir_activate("gr00t", {}, env)
        self.assertNotIn("OPENDM_DATA_PATH", activate)


class ResolveReadyStringTest(unittest.TestCase):
    """C3: server_ready_string must be overridable per backend config, because a Flask/
    Werkzeug server (DM0.5) never prints GR00T ZMQ's "Server is ready and listening". A
    global-only default would make wait_ready() poll the full server_ready_timeout_s for
    every dm05 run while the server is healthy, and log "SERVER NOT READY -- skipping"
    -- zero episodes collected, no exception raised. Pinned in a test so the next edit to
    this code path can't silently revert the per-backend override."""

    def test_config_value_wins_over_the_global_default(self):
        defaults = {"server_ready_string": "Server is ready and listening"}
        cfg = {"server_ready_string": "Running on http://"}
        self.assertEqual(run_eval.resolve_ready_string(cfg, defaults), "Running on http://")

    def test_config_without_the_key_falls_back_to_the_global_default(self):
        defaults = {"server_ready_string": "Server is ready and listening"}
        cfg = {"port": 5555}  # a gr00t/starvla/rldx-shaped config: no override key at all
        self.assertEqual(
            run_eval.resolve_ready_string(cfg, defaults), "Server is ready and listening"
        )


if __name__ == "__main__":
    unittest.main()
