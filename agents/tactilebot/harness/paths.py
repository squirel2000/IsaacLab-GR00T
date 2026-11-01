"""Resolve workspace paths from the repo-root workspace.yaml (flat key: value)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in [here, *here.parents]:
        if (parent / "workspace.yaml").is_file():
            return parent
    raise FileNotFoundError("workspace.yaml not found above " + str(here))


@lru_cache(maxsize=1)
def _entries() -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in (repo_root() / "workspace.yaml").read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" in line:
            key, value = line.split(":", 1)
            if value.strip():
                out[key.strip()] = value.strip()
    return out


def resolve(key: str) -> Path:
    entries = _entries()
    if key not in entries:
        raise KeyError(f"workspace.yaml has no key {key!r}")
    return repo_root() / entries[key]
