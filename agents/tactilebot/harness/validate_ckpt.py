"""Integrity check for torch checkpoints (zip archives): size is not enough.

An interrupted transfer left insert_tube/univtac/policy_last.ckpt at the right size with a
corrupt member, which only surfaced as 'PytorchStreamReader failed' after Isaac Sim had
started. zipfile.testzip() recomputes every member's CRC, so run it before launching.
Usage: python validate_ckpt.py <file> [...]
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path


def _problem(path: Path) -> str | None:
    if not Path(path).is_file():
        return "missing file"
    try:
        member = zipfile.ZipFile(path).testzip()
    except Exception as exc:
        return f"corrupt archive: {str(exc)[:60]}"
    return f"corrupt member {member}" if member else None


def find_bad(paths) -> list[tuple[Path, str]]:
    out = []
    for p in paths:
        why = _problem(Path(p))
        if why:
            out.append((Path(p), why))
    return out


def require_valid(path: Path) -> None:
    why = _problem(Path(path))
    if why:
        raise ValueError(f"{path}: {why}")


if __name__ == "__main__":
    bad = find_bad(sys.argv[1:])
    for p, why in bad:
        print(f"BAD {p}: {why}")
    print(f"{len(sys.argv) - 1 - len(bad)} ok, {len(bad)} bad")
    sys.exit(bool(bad))
