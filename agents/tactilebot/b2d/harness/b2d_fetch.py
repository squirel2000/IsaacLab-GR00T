"""Selective, deeply validated download of the Bench2Dex assets, task data, checkpoints and base model."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Make the shared tactilebot harness (fetch_univtac, validate_h5) importable when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))

from fetch_univtac import check_disk, download_with_retry

REPOS = {
    "assets": ("dataset", "Bench2Dex/Assets"),
    "teleop": ("dataset", "Bench2Dex/teleopdata"),
    "ckpt": ("model", "Bench2Dex/policy_ckpt"),
    "base": ("model", "nvidia/GR00T-N1.5-3B"),
}
AUTHOR_SNAPSHOT = "869830fc749c35f34771aa5209f923ac57e4564e"
REVISION_FILE = ".b2d_revision"
SOURCE_FILE = ".b2d_source.json"


def _permanent_errors() -> tuple[type[BaseException], ...]:
    from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError
    return (RepositoryNotFoundError, RevisionNotFoundError, GatedRepoError)


def retry_download(fetch, rel: str, attempts: int = 12, wait: float = 15,
                   rate_limit_wait: float = 330, sleep=time.sleep):
    """download_with_retry, except permanent hub errors (missing/gated repo, bad revision) raise at once,
    and an HTTP 429 first sleeps rate_limit_wait seconds (the hub quota window is 5 minutes)."""
    permanent = _permanent_errors()
    fatal: list[BaseException] = []

    def guarded(r):
        try:
            return fetch(r)
        except permanent as exc:
            fatal.append(exc)
            return None
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) == 429:
                print(f"429 rate limit for {r}; sleeping {rate_limit_wait}s", flush=True)
                sleep(rate_limit_wait)
            raise

    result = download_with_retry(guarded, rel, attempts=attempts, wait=wait)
    if fatal:
        raise fatal[0]
    return result


def source_record(repo: str, kind: str, sha: str, patterns: list[str], n_files: int, now: str | None = None) -> dict:
    return {"repo": repo, "kind": kind, "sha": sha, "patterns": list(patterns), "n_files": n_files,
            "timestamp": now or datetime.now(timezone.utc).isoformat()}


def finalize_download(what: str, dest: Path, task: str, wanted: list[str], source: dict,
                      revision: str | None = None) -> list[str]:
    """Run post_checks; only when they pass write the .b2d_revision (base) and .b2d_source.json markers."""
    dest = Path(dest)
    problems = post_checks(what, dest, task, wanted, revision=revision)
    if not problems:
        if what == "base":
            (dest / REVISION_FILE).write_text((revision or AUTHOR_SNAPSHOT) + "\n")
        (dest / SOURCE_FILE).write_text(json.dumps(source, indent=2) + "\n")
    return problems


def select_files(listing: list[str], patterns: list[str]) -> list[str]:
    return [p for p in listing if any(fnmatch.fnmatch(p, pat) for pat in patterns)]


def task_patterns(task: str) -> list[str]:
    return [f"dataset/{task}/origin-generalization/*", f"dataset/{task}/replay-generalization/*"]


def ckpt_patterns(task_num: str, embodiment: str) -> list[str]:
    return [f"{task_num}/{embodiment}/gr00t_n15/*"]


def reject_wavehand(path: Path) -> None:
    if "wavehand" in str(Path(path)).lower():
        raise ValueError(f"{path} is the WaveHand-derived checkpoint, not nvidia/GR00T-N1.5-3B")


def verify_base_model(path: Path, revision: str | None = None) -> dict:
    path = Path(path)
    reject_wavehand(path)
    config = path / "config.json"
    if not config.is_file():
        raise ValueError(f"{path} has no config.json")
    if not list(path.glob("*.safetensors")):
        raise ValueError(f"{path} has no *.safetensors weights")
    missing = require_base_files(path)
    if missing:
        raise ValueError(f"{path} is an incomplete base model, missing: {missing}")
    parts = path.parts
    if revision is not None:
        snapshot = revision
    elif "snapshots" in parts[:-1]:
        snapshot = parts[parts.index("snapshots") + 1]
    elif (path / REVISION_FILE).is_file():
        snapshot = (path / REVISION_FILE).read_text().strip()
    else:
        snapshot = None
    return {"config": json.loads(config.read_text()), "snapshot": snapshot,
            "matches_author_snapshot": None if snapshot is None else snapshot == AUTHOR_SNAPSHOT}


def missing_files(dest: Path, wanted: list[str]) -> list[str]:
    return [w for w in wanted if not (Path(dest) / w).is_file()]


def require_base_files(dest: Path) -> list[str]:
    dest = Path(dest)
    required = ["config.json", "model.safetensors.index.json", "experiment_cfg/metadata.json"]
    missing = [r for r in required if not (dest / r).is_file()]
    index = dest / "model.safetensors.index.json"
    if index.is_file():
        try:
            shards = sorted(set(json.loads(index.read_text())["weight_map"].values()))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:  # JSONDecodeError is a ValueError
            missing.append(f"model.safetensors.index.json is not valid: {exc!r}"[:200])
            return missing
        missing += [s for s in shards if not (dest / s).is_file()]
    return missing


def _safetensors_files(directory: Path, only: list[str] | None) -> list[Path]:
    """Scoped to `only` (paths relative to directory, as listed in wanted) when given; else the whole tree."""
    if only is None:
        return sorted(Path(directory).rglob("*.safetensors"))
    rels = [str(o) for o in only]
    return sorted(Path(directory) / o for o in rels
                  if o.endswith(".safetensors") and (Path(directory) / o).is_file())


def count_safetensors(directory: Path, only: list | None = None) -> int:
    return len(_safetensors_files(directory, only))


def _check_safetensors_header(path: Path) -> None:
    """Dtype-agnostic structural check (bfloat16 safe): header JSON, offsets, exact file size, readable tail."""
    import struct
    size = path.stat().st_size
    with open(path, "rb") as fh:
        raw = fh.read(8)
        if len(raw) < 8:
            raise ValueError("file shorter than 8 bytes")
        (hlen,) = struct.unpack("<Q", raw)
        if hlen == 0 or 8 + hlen > size:
            raise ValueError(f"bad header length {hlen} for file size {size}")
        header = json.loads(fh.read(hlen))
        if not isinstance(header, dict):
            raise ValueError("header is not a JSON object")
        spans = []
        for name, ent in header.items():
            if name == "__metadata__":
                continue
            if not isinstance(ent, dict) or not {"dtype", "shape", "data_offsets"} <= set(ent):
                raise ValueError(f"tensor {name!r} lacks dtype/shape/data_offsets")
            off = ent["data_offsets"]
            if (not isinstance(off, list) or len(off) != 2 or not all(isinstance(x, int) for x in off)
                    or not 0 <= off[0] <= off[1]):
                raise ValueError(f"tensor {name!r} has bad data_offsets {off}")
            spans.append((off[0], off[1], name))
        if not spans:
            raise ValueError("no tensors")
        spans.sort()
        for (_, e0, n0), (s1, _, n1) in zip(spans, spans[1:]):
            if s1 < e0:
                raise ValueError(f"tensors {n0!r} and {n1!r} overlap")
        data_len = max(e for _, e, _ in spans)
        if size != 8 + hlen + data_len:
            raise ValueError(f"file size {size} != expected {8 + hlen + data_len}")
        if data_len:
            fh.seek(8 + hlen + max(0, data_len - 16))
            if len(fh.read(16)) != min(16, data_len):
                raise ValueError("tail unreadable")


def validate_safetensors_dir(directory: Path, only: list | None = None) -> list[tuple[Path, str]]:
    bad: list[tuple[Path, str]] = []
    for p in _safetensors_files(directory, only):
        try:
            _check_safetensors_header(p)
        except Exception as exc:
            bad.append((p, str(exc)[:80]))
    return bad


def post_checks(what: str, dest: Path, task: str, wanted: list[str], revision: str | None = None) -> list[str]:
    """Return human-readable problems; an empty list means the download is complete and valid."""
    dest = Path(dest)
    problems = [f"missing: {m}" for m in missing_files(dest, wanted)]
    if what == "base":
        problems += [f"missing base file: {m}" for m in require_base_files(dest)]
        try:
            info = verify_base_model(dest, revision=revision)
            if info["matches_author_snapshot"] is not True:
                problems.append(f"base revision {info['snapshot']} != author {AUTHOR_SNAPSHOT}")
        except ValueError as exc:
            problems.append(str(exc))
    if what in ("ckpt", "base"):
        scope = [w for w in wanted if w.endswith(".safetensors")]
        if count_safetensors(dest, only=scope) == 0:
            problems.append("no *.safetensors files")
        problems += [f"bad {p}: {msg}" for p, msg in validate_safetensors_dir(dest, only=scope)]
    if what == "teleop":
        from validate_h5 import find_bad
        for sub in ("origin-generalization", "replay-generalization"):
            try:
                problems += [f"bad {p}: {msg}" for p, msg in find_bad(dest / "dataset" / task / sub)]
            except FileNotFoundError as exc:
                problems.append(str(exc))
    return problems


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", choices=sorted(REPOS), required=True)
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--task", default="06_fruit_bowl_loading")
    ap.add_argument("--embodiment", default="multi_ur5_rh56dfx_with_flange")
    ap.add_argument("--min-free-gb", type=float, default=100)
    ap.add_argument("--workers", type=int, default=8, help="snapshot_download max_workers (lower it on HTTP 429)")
    return ap


def main() -> None:
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")     # the xet transport stalled on this network in Phase A
    from huggingface_hub import HfApi, snapshot_download

    args = build_parser().parse_args()

    kind, repo = REPOS[args.what]
    if args.what == "base":
        reject_wavehand(args.dest)  # refuse the WaveHand default before any download
    check_disk(args.dest, args.min_free_gb)
    if args.what == "assets":
        patterns = ["*"]
    elif args.what == "teleop":
        patterns = task_patterns(args.task)
    elif args.what == "ckpt":
        patterns = ckpt_patterns(args.task.split("_")[0], args.embodiment)
    else:
        patterns = ["*.json", "*.safetensors", "*.md", "*.txt"]
    revision = AUTHOR_SNAPSHOT if args.what == "base" else None
    listing = retry_download(
        lambda _: HfApi().list_repo_files(repo, repo_type=kind, revision=revision), repo)
    wanted = select_files(listing, patterns)
    if not wanted:
        raise SystemExit(f"nothing matches {patterns} in {repo}")
    print(f"{repo}: {len(wanted)} files -> {args.dest}", flush=True)
    try:
        sha = str(HfApi().repo_info(repo, repo_type=kind, revision=revision).sha)
    except Exception:
        sha = "unknown"
    source = source_record(repo, kind, sha, patterns, len(wanted))
    if args.what == "base":
        (args.dest / REVISION_FILE).unlink(missing_ok=True)   # no stale marker may outlive a failed re-download
    retry_download(
        lambda _: snapshot_download(repo, repo_type=kind, revision=revision, allow_patterns=patterns,
                                    local_dir=args.dest, max_workers=args.workers),
        repo)
    problems = finalize_download(args.what, args.dest, args.task, wanted, source, revision=revision)
    if args.what in ("ckpt", "base"):
        print(f"safetensors found: {count_safetensors(args.dest, only=[w for w in wanted if w.endswith('.safetensors')])}")
    print(f"problems: {problems}")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
