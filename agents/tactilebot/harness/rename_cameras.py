"""Make processed ACT episodes match what ACT trains/deploys on.

1. Camera key cam_head -> cam_high.
2. qpos/action truncated to the first STATE_DIM (8) joints.

UniVTAC's process_data.py writes observations/images/cam_head, but the ACT deploy policy
(policy/ACT/deploy_policy.py encode_obs) and train_config.yml address the head camera as
cam_high, so training data must use the same key. Run with an env that has h5py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import h5py

RENAMES = {"cam_head": "cam_high"}
STATE_DIM = 8


def rename_cameras(data_dir: Path) -> int:
    """Fix keys and joint dims in every episode_*.hdf5 under data_dir; return files changed."""
    files = sorted(Path(data_dir).glob("episode_*.hdf5"))
    if not files:
        raise FileNotFoundError(f"no episode_*.hdf5 in {data_dir}")
    changed = 0
    for path in files:
        with h5py.File(path, "r+") as f:
            images = f["observations/images"]
            todo = [(old, new) for old, new in RENAMES.items() if old in images and new not in images]
            for old, new in todo:
                images.move(old, new)
            truncated = False
            for key in ("observations/qpos", "action"):
                ds = f[key]
                if ds.shape[-1] > STATE_DIM:
                    data = ds[..., :STATE_DIM]
                    del f[key]
                    f.create_dataset(key, data=data)
                    truncated = True
            changed += bool(todo) or truncated
    return changed


if __name__ == "__main__":
    print(f"renamed cameras in {rename_cameras(Path(sys.argv[1]))} episode files")
