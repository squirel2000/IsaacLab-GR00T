"""Deep-validate downloaded UniVTAC hdf5 episodes.

A file can have the right size and still be corrupt (an interrupted transfer left one
insert_tube episode with 'wrong B-tree signature'), so read the first, middle and last
element of every dataset instead of only opening the groups.
Usage: python validate_h5.py <dir-with-hdf5> [...]
"""
from __future__ import annotations

import sys
from pathlib import Path

import h5py


def _touch(group) -> None:
    for key in group:
        obj = group[key]
        if isinstance(obj, h5py.Dataset):
            if obj.shape and obj.shape[0] > 0:
                obj[0]
                obj[obj.shape[0] // 2]
                obj[-1]
        else:
            _touch(obj)


def find_bad(data_dir: Path) -> list[tuple[Path, str]]:
    files = sorted(Path(data_dir).glob("*.hdf5"))
    if not files:
        raise FileNotFoundError(f"no .hdf5 files in {data_dir}")
    bad = []
    for path in files:
        try:
            with h5py.File(path) as f:
                _touch(f)
        except Exception as exc:  # h5py raises OSError/KeyError/RuntimeError for corruption
            bad.append((path, str(exc)[:80]))
    return bad


if __name__ == "__main__":
    status = 0
    for d in sys.argv[1:]:
        bad = find_bad(Path(d))
        print(f"{d}: {len(bad)} bad")
        for path, why in bad:
            print(f"  {path.name}: {why}")
        status |= bool(bad)
    sys.exit(status)
