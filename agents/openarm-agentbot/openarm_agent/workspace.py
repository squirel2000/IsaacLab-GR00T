"""Workspace paths without assuming the simulator or current directory."""
import importlib.util
from pathlib import Path


def ws_path(key):
    root = next(p for p in Path(__file__).resolve().parents if (p / "workspace.yaml").is_file())
    spec = importlib.util.spec_from_file_location("openarm_workspace_paths", root / "agents/tools/workspace_paths.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper.ws_path(key, start=root)
