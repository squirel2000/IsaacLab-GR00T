"""Workspace paths without assuming the simulator or current directory."""
import importlib.util
import os
from pathlib import Path


def ws_path(key):
    # Packing was admitted on Isaac Lab 7026190e; from f02a8534 on the tasks live in asus_isaac and utils are gone.
    # OPENARM_ISAACLAB_ROOT points this agent at a copy of another commit without moving the engine checkout.
    if key == "isaaclab" and os.environ.get("OPENARM_ISAACLAB_ROOT"):
        return Path(os.environ["OPENARM_ISAACLAB_ROOT"])
    root = next(p for p in Path(__file__).resolve().parents if (p / "workspace.yaml").is_file())
    spec = importlib.util.spec_from_file_location("openarm_workspace_paths", root / "agents/shared/tools/workspace_paths.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper.ws_path(key, start=root)
