#!/usr/bin/env python3
"""Build a LeRobot v2.1 *view* of a LeRobot v2.0 dataset for FluxVLA's ParquetDataset.

FluxVLA asserts ``meta/episodes_stats.jsonl`` exists (a v2.1 file); our datasets are
v2.0. The view's ``data/`` and ``videos/`` are symlinks to the source (nothing copied,
source untouched). ``meta/`` is rewritten: info.json bumped to v2.1, episodes.jsonl gains
the v2.1 ``tasks`` list, side files are copied, and episodes_stats.jsonl is generated
(per-episode min/max/mean/std/count of every numeric feature present in the parquet).

    python make_lerobot_v21_view.py SRC_DATASET_DIR DST_VIEW_DIR
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

COPY_META = ("tasks.jsonl", "modality.json", "stats.json", "relative_stats.json")
NUMERIC = {"float32", "float64", "int32", "int64", "bool"}


def episode_stats(parquet_path: Path, keys: list[str]) -> dict:
    table = pq.read_table(parquet_path, columns=keys)
    out = {}
    for key in keys:
        arr = np.asarray(table.column(key).to_pylist(), dtype=np.float64)
        if arr.ndim == 1:
            arr = arr[:, None]
        out[key] = {"min": arr.min(0).tolist(), "max": arr.max(0).tolist(),
                    "mean": arr.mean(0).tolist(), "std": arr.std(0).tolist(),
                    "count": [int(arr.shape[0])]}
    return out


def build_view(src: Path, dst: Path) -> int:
    src, dst = Path(src).resolve(), Path(dst)
    info = json.loads((src / "meta" / "info.json").read_text(encoding="utf-8"))
    if info.get("codebase_version") not in ("v2.0", "v2.1"):
        raise ValueError(f"expected a LeRobot v2.0/v2.1 dataset, got {info.get('codebase_version')!r}")
    if dst.exists():
        raise FileExistsError(f"{dst} already exists; remove it first")

    (dst / "meta").mkdir(parents=True)
    for sub in ("data", "videos"):
        if (src / sub).exists():
            (dst / sub).symlink_to(src / sub, target_is_directory=True)
    for name in COPY_META:
        if (src / "meta" / name).exists():
            shutil.copy2(src / "meta" / name, dst / "meta" / name)
    info["codebase_version"] = "v2.1"
    (dst / "meta" / "info.json").write_text(json.dumps(info, indent=4), encoding="utf-8")

    episodes = [json.loads(line) for line in
                (src / "meta" / "episodes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    numeric = [k for k, f in info["features"].items() if f.get("dtype") in NUMERIC]
    keys = None
    with open(dst / "meta" / "episodes.jsonl", "w", encoding="utf-8") as fe, \
         open(dst / "meta" / "episodes_stats.jsonl", "w", encoding="utf-8") as fs:
        for ep in episodes:
            idx = int(ep["episode_index"])
            ep.setdefault("tasks", [ep["task"]] if "task" in ep else [])
            fe.write(json.dumps(ep) + "\n")
            path = src / info["data_path"].format(episode_chunk=idx // int(info["chunks_size"]),
                                                  episode_index=idx)
            if keys is None:
                cols = set(pq.read_schema(path).names)
                keys = [k for k in numeric if k in cols]
            fs.write(json.dumps({"episode_index": idx, "stats": episode_stats(path, keys)}) + "\n")
    return len(episodes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    a = ap.parse_args()
    print(f"built v2.1 view with {build_view(a.src, a.dst)} episodes at {a.dst}")


if __name__ == "__main__":
    main()
