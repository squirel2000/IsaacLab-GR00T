"""A training set is a recipe plus the verified episodes, so a recombined set never has to be stored.

    name: OpenArm_O6_Packing_R1C1
    scan: <folder written by `scan`>
    outcome: [success]
    cameras: [head, wrist_L, wrist_R]      # optional; default: every camera the episodes share
    limbs: [right_arm, right_hand]         # optional; default: every limb that was not dropped
    validation: 0.1                        # optional; share of recordings held out, copies stay together
    episodes: ["OpenArm_O6_Packing_Real_dataset_SL1:21", "OpenArm_O6_Packing_Real_dataset_SL2:*"]
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from curation import policy as P
from .adapters import _flat_names, _jsonl, episode_files

KEYS = {"name", "scan", "outcome", "cameras", "limbs", "validation", "episodes"}


def load(path: Path) -> dict:
    r = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    for k in ("name", "scan", "episodes"):
        if not r.get(k):
            raise ValueError(f"{path}: {k} is missing")
    if set(r) - KEYS:
        raise ValueError(f"{path}: unknown field {sorted(set(r) - KEYS)[0]!r}")
    return r


def records(scan: Path) -> dict[str, dict]:
    p = Path(scan) / "records.jsonl"
    if not p.is_file():
        raise FileNotFoundError(f"{p}: missing, so this is not a scan folder")
    return {r["uid"]: r for r in _jsonl(p)}


def select(recipe: dict, recs: dict[str, dict], policy: dict, releases: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Episodes in recipe order, and every episode that was asked for but left out, with the reason."""
    wanted: dict[str, None] = {}                              # ordered, each episode once
    for pat in recipe["episodes"]:
        ds, _, ep = pat.rpartition(":")
        hit = [u for u in recs if fnmatch.fnmatch(u, f"{ds}:main:{int(ep):06d}" if ep.isdigit() else f"{ds}:main:*")]
        if not hit:
            raise KeyError(f"recipe {recipe['name']}: episodes entry {pat!r} matches nothing in {recipe['scan']}")
        wanted |= dict.fromkeys(hit)
    take, out, used = [], [], {}
    for u in wanted:
        r = recs[u]
        d = P.decide(r, policy, releases, recipe.get("cameras"), recipe.get("limbs"))
        outcome = r["card"]["outcome"]["value"]
        why = "; ".join(x for x in d["reasons"] if x.startswith("REJECT")) if d["verdict"] not in P.USABLE else ""
        if not why and outcome not in recipe.get("outcome", ["success"]):
            why = f"outcome is {outcome}"
        idle = set(recipe.get("cameras") or []) & set(d["drop_cameras"])
        if not why and idle:
            why = f"camera {sorted(idle)[0]} is not used in this recording"
        if not why and r["lineage"] in used:
            why = f"same recording as {used[r['lineage']]}"
        if why:
            out.append({"uid": u, "why": why})
            continue
        used[r["lineage"]] = u
        take.append({**r, **d})
    return take, out


def build(recipe: dict, out: Path, policy: dict, releases: dict | None = None, copy: bool = False) -> dict:
    """Write a LeRobot v2.1 folder GR00T N1.7 reads. Videos are links unless copy=True; sources are only read."""
    if out.exists():
        raise FileExistsError(f"{out}: already exists; a training set is never overwritten, change the name")
    take, left_out = select(recipe, records(recipe["scan"]), policy, releases)
    if not take:
        raise ValueError(f"recipe {recipe['name']}: no episode left; first reason: {left_out[0]['why'] if left_out else 'none asked for'}")
    infos = {root: json.loads((Path(root) / "meta/info.json").read_text(encoding="utf-8")) for root in {r["root"] for r in take}}
    first = infos[take[0]["root"]]
    drop = {x for r in take for x in r["drop_limbs"]}
    limbs = recipe.get("limbs")
    keep, names = {}, {}
    for key, field in (("observation.state", "limbs"), ("action", "action_limbs")):
        ref = _flat_names(first["features"][key])
        for root, i in infos.items():
            if _flat_names(i["features"][key]) != ref:
                raise ValueError(f"{root}/meta/info.json: features.{key}.names differ from {take[0]['root']}; one training set needs one layout")
        by = {g: ix for g, ix in take[0][field].items() if g not in drop and (limbs is None or g in limbs)}
        if limbs and set(limbs) - set(by):
            raise ValueError(f"recipe {recipe['name']}: limbs {sorted(set(limbs) - set(by))} are not in {key}, or were dropped")
        keep[key] = [i for ix in by.values() for i in ix]
        names[key] = {"flat": [ref[i] for i in keep[key]], "groups": by}
    have = [set(episode_files(r)[1]) - set(r["drop_cameras"]) for r in take]
    cams = recipe.get("cameras") or sorted(set.intersection(*have), key=lambda c: list(first["features"]).index(f"observation.images.{c}"))
    if any(set(cams) - h for h in have):
        bad = next(r["uid"] for r, h in zip(take, have) if set(cams) - h)
        raise ValueError(f"{bad}: a camera in recipe field cameras={cams} has no video file")
    val = _holdout([r["lineage"] for r in take], float(recipe.get("validation", 0)))

    tasks: dict[str, int] = {}
    meta, total = [], 0
    (out / "meta").mkdir(parents=True)
    for new, r in enumerate(take):
        parquet, videos = episode_files(r)
        d = pd.read_parquet(parquet)
        n, ti = len(d), tasks.setdefault(r["task"], len(tasks))
        cols = {k: list(np.stack(d[k]).astype(np.float32)[:, keep[k]]) for k in keep}
        cols |= {"timestamp": d["timestamp"].to_numpy(np.float32).ravel(), "frame_index": np.arange(n), "episode_index": np.full(n, new),
                 "index": np.arange(total, total + n), "task_index": np.full(n, ti)}
        f = out / f"data/chunk-{new // 1000:03d}/episode_{new:06d}.parquet"
        f.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(cols).to_parquet(f)
        for c in cams:
            v = out / f"videos/chunk-{new // 1000:03d}/observation.images.{c}/episode_{new:06d}.mp4"
            v.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(videos[c], v) if copy else os.symlink(Path(videos[c]).resolve(), v)
        meta.append({"episode_index": new, "tasks": [r["task"]], "length": n, "source": r["uid"], "lineage": r["lineage"],
                     "verdict": r["verdict"], "split": "validation" if r["lineage"] in val else "train"})
        total += n
    feats = {k: {"dtype": "float32", "shape": [len(v["flat"])], "names": [v["flat"]]} for k, v in names.items()}
    feats |= {f"observation.images.{c}": first["features"][f"observation.images.{c}"] for c in cams}
    feats |= {k: {"dtype": "float32" if k == "timestamp" else "int64", "shape": [1], "names": None}
              for k in ("timestamp", "frame_index", "episode_index", "index", "task_index")}
    _json(out / "meta/info.json", {
        "codebase_version": "v2.1", "robot_type": first.get("robot_type"), "total_episodes": len(take), "total_frames": total,
        "total_tasks": len(tasks), "total_videos": len(take) * len(cams), "total_chunks": (len(take) - 1) // 1000 + 1, "chunks_size": 1000,
        "fps": first["fps"], "splits": {"train": f"0:{len(take)}"},
        "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet",
        "video_path": "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4", "features": feats})
    _lines(out / "meta/episodes.jsonl", meta)
    _lines(out / "meta/tasks.jsonl", [{"task_index": i, "task": t} for t, i in tasks.items()])
    _json(out / "meta/modality.json", {
        "state": _ranges(names["observation.state"]["groups"]), "action": _ranges(names["action"]["groups"]),
        "video": {f"camera_{c}": {"original_key": f"observation.images.{c}"} for c in cams},
        "annotation": {"human.task_description": {"original_key": "task_index"}}})
    result = {"recipe": recipe, "policy": policy["version"], "episodes": len(take), "frames": total, "left_out": left_out,
              "dropped_limbs": sorted(drop), "content": hashlib.sha256("".join(k for r in take for k in r["keys"]).encode()).hexdigest()[:16]}
    _json(out / "meta/curation.json", result)
    return result


def like(dataset: str, scan: Path) -> dict:
    """The recipe that would produce an existing recombined set, found by content and not by name."""
    recs = records(scan)
    mine = sorted((r for r in recs.values() if r["dataset"] == dataset and r["uid"].split(":")[1] == "main"), key=lambda r: r["uid"])
    if not mine:
        raise KeyError(f"{scan}: no episode of {dataset}")
    source: dict[str, str] = {}
    for r in recs.values():
        if r["dataset"] != dataset:
            source.setdefault(r["keys"][0], r["uid"])
    eps, missing = [], []
    for r in mine:
        u = source.get(r["keys"][0])
        if u:
            ds, _, i = u.split(":")
            eps.append(f"{ds}:{int(i)}")
        else:
            missing.append(r["uid"])
    return {"recipe": {"name": dataset, "scan": str(scan), "outcome": ["success"], "episodes": eps}, "no_source_found": missing}


def _holdout(lineages: list[str], share: float) -> set[str]:
    """Stable choice by hash: adding episodes later never moves an old one across the split."""
    return {x for x in set(lineages) if int(hashlib.sha256(x.encode()).hexdigest()[:8], 16) / 2**32 < share}


def _ranges(groups: dict[str, list[int]]) -> dict:
    out, at = {}, 0
    for g, ix in groups.items():
        out[g] = {"start": at, "end": at + len(ix)}
        at += len(ix)
    return out


def _json(p: Path, x) -> None:
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _lines(p: Path, xs: list[dict]) -> None:
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs), encoding="utf-8")
