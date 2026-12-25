"""Folders from workspace.yaml."""
from pathlib import Path


def where(key: str) -> Path:
    root = next(p for p in Path(__file__).resolve().parents if (p / "workspace.yaml").is_file())
    for line in (root / "workspace.yaml").read_text().splitlines():
        name, _, value = line.partition(":")
        if name == key:
            return root / Path(value.strip()).expanduser()
    raise KeyError(f"workspace.yaml has no {key}")


def output() -> Path:
    return where("marvin_agentbot") / "var" / "hdmi_env"
