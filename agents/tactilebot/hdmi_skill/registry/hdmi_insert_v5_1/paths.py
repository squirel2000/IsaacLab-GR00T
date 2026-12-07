"""Locate the workspace and interpret paths in the v5.1 registration."""
from pathlib import Path


def find_repo_root():
    for directory in Path(__file__).absolute().parents:
        if (directory / "workspace.yaml").is_file():
            return directory
    raise FileNotFoundError("workspace.yaml not found")


def repo_path(root, value):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("expected a repo-relative path")
    return root / path
