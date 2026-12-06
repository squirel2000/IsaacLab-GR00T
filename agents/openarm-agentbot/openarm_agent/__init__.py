"""OpenArm + LinkerHand O6 Pour-Water skill system: robo API, execution graph, registry, verifiers and recovery.

Skills replay tuned SKILLS constants at 0 tokens; the VLA drives the contact segments; an LLM is called only on failure.
"""

import os
import sys
from pathlib import Path

# OPENARM_GR00T_SCRIPT_ROOT pins another copy of gr00t_script (e.g. a snapshot on a second machine
# whose working tree has local edits we must not touch).
from openarm_agent.workspace import ws_path

GR00T_SCRIPT_ROOT = Path(os.environ["OPENARM_GR00T_SCRIPT_ROOT"]) if os.environ.get("OPENARM_GR00T_SCRIPT_ROOT") else ws_path("isaaclab") / "scripts/gr00t_script"
if str(GR00T_SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(GR00T_SCRIPT_ROOT))
