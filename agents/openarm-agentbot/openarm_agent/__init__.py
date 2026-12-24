"""OpenArm + LinkerHand O6 Pour-Water skill system: robo API, execution graph, registry, verifiers and recovery.

Skills replay tuned SKILLS constants at 0 tokens; the VLA drives the contact segments; an LLM is called only on failure.
"""

import os
import sys
from pathlib import Path

# OPENARM_GR00T_SCRIPT_ROOT pins another copy of gr00t_script (e.g. a snapshot on a second machine
# whose working tree has local edits we must not touch).
from openarm_agent.workspace import ws_path

SNAPSHOTS = Path.home() / "Gits/openarm_agent_snapshot"


def _gr00t_script_root() -> Path:
    if os.environ.get("OPENARM_GR00T_SCRIPT_ROOT"):
        return Path(os.environ["OPENARM_GR00T_SCRIPT_ROOT"])
    root = ws_path("isaaclab") / "scripts/gr00t_script"
    if (root / "utils/trajectory_player.py").is_file():  # git leaves the empty folders behind
        return root
    # Isaac Lab from f02a8534 on has no gr00t_script: the skills use a frozen copy of the last commit that has it, made by
    # git -C engines/sim/IsaacLab archive 7026190e scripts/gr00t_script | tar x --strip-components=2 -C <copy>
    return SNAPSHOTS / "gr00t_script_7026190e"


GR00T_SCRIPT_ROOT = _gr00t_script_root()
if str(GR00T_SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(GR00T_SCRIPT_ROOT))
