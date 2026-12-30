"""LeRobot folders -> Episode, for looking back at sets that were converted before the platform existed."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

import numpy as np
import pandas as pd
import yaml

from curation.episode import OUTCOMES, SOURCES, Episode

CARDS = Path(__file__).parent / "cards"


def _flat_names(feature: dict) -> list[str]:
    names = feature.get("names") or []
    names = names[0] if names and isinstance(names[0], list) else names
    dim = (feature.get("shape") or [len(names)])[0]
    return list(names) if len(names) == dim else [f"ch{i}" for i in range(dim)]


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.is_file() else []


def load_card(name: str, robot_type: str | None) -> dict:
    """Declared facts win. A fact nobody declared stays 'unknown', so it shows up as a gap and never as a pass."""
    card = {
        "source": {"value": "unknown", "origin": "missing"},
        "embodiment": {"value": robot_type or "unknown", "origin": "info.json" if robot_type else "missing"},
        "outcome": {"value": "unknown", "origin": "missing"},
    }
    for f in sorted(CARDS.glob("*.yaml")):
        for rule in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
            if re.fullmatch(rule["match"], name):
                for k, v in rule.items():
                    if k != "match":
                        card[k] = {"value": v, "origin": f"cards/{f.name}"}
    if card["source"]["value"] not in SOURCES:
        raise ValueError(f"cards: source={card['source']['value']!r} for {name} is not one of {SOURCES}")
    if card["outcome"]["value"] not in OUTCOMES:
        raise ValueError(f"cards: outcome={card['outcome']['value']!r} for {name} is not one of {OUTCOMES}")
    return card


def _refs(root: Path) -> dict[int, dict]:
    """Lineage written by our own tools: regrouped sets and DAgger cuts."""
    out = {}
    p = root / "meta/rearrange_source.json"
    if p.is_file():
        for e in json.loads(p.read_text(encoding="utf-8")).get("episodes", []):
            out[e["episode_index"]] = {"dataset": e["source_dataset"], "episode": e["source_episode"]}
    for e in _jsonl(root / "meta/rac_provenance.jsonl"):
        out[e["episode_index"]] = {"dataset": e["src_dataset"], "episode": e["src_episode_index"],
                                   "frames": e.get("src_kept_ranges") or [[e.get("src_start_frame"), e.get("src_end_frame")]]}
    return out


def _videos(base: Path) -> dict[int, dict[str, Path]]:
    out: dict[int, dict[str, Path]] = {}
    for v in base.glob("videos/**/episode_*.mp4"):
        out.setdefault(int(v.stem.split("_")[-1]), {})[v.parent.name.removeprefix("observation.images.")] = v
    return out


def episode_files(record: dict) -> tuple[Path, dict[str, Path]]:
    """Parquet and videos of a scanned episode."""
    base = Path(record["root"])
    _, split, i = record["uid"].split(":")
    base = base / "_failed" if split == "failed" else base
    f = next(iter(base.glob(f"data/**/episode_{i}.parquet")), None)
    if f is None:
        raise FileNotFoundError(f"{base}/data/**/episode_{i}.parquet: missing, but the scan lists {record['uid']}")
    return f, {v.parent.name.removeprefix("observation.images."): v for v in base.glob(f"videos/**/episode_{i}.mp4")}


def load_labels(path: Path | None) -> dict[tuple[str, str, int], dict]:
    """Outcomes marked at collection time, one JSON line each: dataset, episode, outcome, by, origin (human or script).
    A later line replaces an earlier one, so the file only ever grows."""
    out = {}
    for n, r in enumerate(_jsonl(path) if path else [], 1):
        for k in ("dataset", "episode", "outcome", "by", "origin"):
            if k not in r:
                raise ValueError(f"{path}:{n}: {k} is missing")
        if r["outcome"] not in OUTCOMES:
            raise ValueError(f"{path}:{n}: outcome={r['outcome']!r} is not one of {OUTCOMES}")
        out[(r["dataset"], r.get("split", "main"), int(r["episode"]))] = r
    return out


def lerobot_v2(root: Path, limit: int | None = None, labels: dict | None = None) -> Iterator[Episode]:
    """LeRobot v2.0/v2.1 folder, plus the '_failed/' folder our collector writes beside it."""
    info_path = root / "meta/info.json"
    if not info_path.is_file():
        raise FileNotFoundError(f"{info_path}: missing, so this is not a LeRobot v2 dataset")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    if not str(info.get("codebase_version", "")).startswith("v2"):
        raise ValueError(f"{info_path}: codebase_version={info.get('codebase_version')!r}, this adapter reads v2.x only")
    feats = info["features"]
    for k in ("observation.state", "action"):
        if k not in feats:
            raise KeyError(f"{info_path}: features.{k} is missing")
    tasks = {r["task_index"]: r["task"] for r in _jsonl(root / "meta/tasks.jsonl")}
    cams = [k.removeprefix("observation.images.") for k in feats if k.startswith("observation.images.")]
    refs, name = _refs(root), root.name
    for split, base in (("main", root), ("failed", root / "_failed")):
        videos = _videos(base)
        for f in sorted(base.glob("data/**/episode_*.parquet"))[:limit]:
            idx = int(f.stem.split("_")[-1])
            d = pd.read_parquet(f)
            card = load_card(name, info.get("robot_type"))
            if split == "failed":
                card["outcome"] = {"value": "failure", "origin": "folder _failed/"}
            mark = (labels or {}).get((name, split, idx))
            if mark:
                card["outcome"] = {"value": mark["outcome"], "origin": f"{mark['origin']}: {mark['by']}", "reason": mark.get("reason")}
            ti = int(np.ravel(d["task_index"].iloc[0])[0]) if "task_index" in d else -1
            yield Episode(
                uid=f"{name}:{split}:{idx:06d}", dataset=name, split=split, index=idx, root=root, path=f, fps=float(info["fps"]),
                t=d["timestamp"].to_numpy(float).ravel(), state=np.stack(d["observation.state"]).astype(float),
                action=np.stack(d["action"]).astype(float), state_names=_flat_names(feats["observation.state"]),
                action_names=_flat_names(feats["action"]), videos=videos.get(idx, {}), declared_cameras=cams,
                task=tasks.get(ti), card=card, ref=refs.get(idx) if split == "main" else None)
