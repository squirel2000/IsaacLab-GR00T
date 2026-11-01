"""Selective download of the UniVTAC HF dataset (byml/UniVTAC)."""
from __future__ import annotations

import argparse
import os
import shutil
import time
from pathlib import Path
from typing import Callable

REPO_ID = "byml/UniVTAC"


def select_episode_files(paths: list[str], n: int) -> list[str]:
    eps = [p for p in paths if p.endswith(".hdf5") and "/hdf5/" in p]
    eps.sort(key=lambda p: int(Path(p).stem))
    if n > len(eps):
        raise ValueError(f"requested {n} episodes, only {len(eps)} available")
    return eps[:n]


def check_disk(path: Path, min_free_gb: float) -> None:
    path.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(path)[2] / 1024**3
    if free_gb < min_free_gb:
        raise RuntimeError(f"only {free_gb:.1f} GB free at {path}; need >= {min_free_gb} GB")


def download_with_retry(fetch: Callable[[str], object], rel: str, attempts: int = 8, wait: float = 15):
    """Call fetch(rel); on any exception wait and retry (hf_hub_download resumes .incomplete files)."""
    for i in range(1, attempts + 1):
        try:
            return fetch(rel)
        except Exception as exc:  # network stalls surface as various exception types
            if i == attempts:
                raise
            print(f"retry {i}/{attempts - 1} for {rel}: {exc!r}", flush=True)
            time.sleep(wait)


def main() -> None:
    # a stalled read must time out so download_with_retry can resume it
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "60")
    # the xet/CAS transport stalls on this network; plain HTTPS resumes reliably
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from huggingface_hub import HfApi, hf_hub_download

    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", required=True)
    ap.add_argument("--episodes", type=int, default=50)
    ap.add_argument("--split", default="isaac51")
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--checkpoints", action="store_true")
    ap.add_argument("--no-data", action="store_true")
    ap.add_argument("--min-free-gb", type=float, default=80)
    args = ap.parse_args()

    files = HfApi().list_repo_files(REPO_ID, repo_type="dataset")
    wanted: list[str] = []
    for task in args.tasks:
        if not args.no_data:
            task_files = [p for p in files if p.startswith(f"{args.split}/{task}/")]
            wanted += select_episode_files(task_files, args.episodes)
            wanted += [p for p in task_files if p.endswith("metadata.json")]
        if args.checkpoints:
            wanted += [p for p in files if p.startswith(f"checkpoints/{task}/")]
    if args.checkpoints:
        wanted.append("checkpoints/encoder.pth")

    for i, rel in enumerate(wanted, 1):
        check_disk(args.dest, args.min_free_gb)
        download_with_retry(
            lambda r: hf_hub_download(REPO_ID, r, repo_type="dataset", local_dir=args.dest), rel)
        print(f"[{i}/{len(wanted)}] {rel}", flush=True)


if __name__ == "__main__":
    main()
