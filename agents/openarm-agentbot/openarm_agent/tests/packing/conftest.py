"""Packing tests run against Isaac Lab 3.0's gr00t_script (XYZW) without the simulator.

Run with the 3.0 venv and no OPENARM_GR00T_SCRIPT_ROOT override (the default resolves to the workspace's
engines/sim/IsaacLab/scripts/gr00t_script):

    engines/sim/IsaacLab/.venv/bin/python -m pytest -q -p no:cacheprovider agents/openarm-agentbot/openarm_agent/tests/packing

Under the 2.3.2 snapshot (legacy suite) every module here skips itself.
"""

import sys
import types
from pathlib import Path

AGENT_ROOT = Path(__file__).resolve().parents[3]
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))


class _Settings:
    def __init__(self):
        self.values = {"/current_env/robot_type": "openarm_linkerhand_o6"}

    def get(self, key):
        return self.values.get(key)

    def set_int(self, key, value):
        self.values[key] = int(value)

    def set_string(self, key, value):
        self.values[key] = str(value)


if "carb" not in sys.modules:
    _settings = _Settings()
    sys.modules["carb"] = types.SimpleNamespace(settings=types.SimpleNamespace(get_settings=lambda: _settings))
sys.modules.setdefault("termcolor", types.SimpleNamespace(colored=lambda text, *args, **kwargs: text))
