"""Overlay OpenViTac property tasks onto UniVTAC-isaac45. Usage: python prepare_ovt.py weight_classify [...]"""
from __future__ import annotations

import sys
from pathlib import Path

import ovt
import paths


def prepare(bases: list[str], uroot: Path, ovt_root: Path) -> list[str]:
    unknown = [b for b in bases if b not in ovt.OVT_TASKS]
    if unknown:
        raise SystemExit(f"unsupported OpenViTac task(s) {unknown}; supported: {sorted(ovt.OVT_TASKS)}")
    return [ovt.prepare_task(uroot, ovt_root, b) for b in bases]


def main() -> None:
    names = prepare(sys.argv[1:], paths.resolve("univtac45"), paths.resolve("openvitac"))
    print("\n".join(names))


if __name__ == "__main__":
    main()
