#!/usr/bin/env python3
"""scan      check LeRobot sets and learn what normal looks like; the source folders are only read
like      the recipe that would produce an existing recombined set
build     recipe -> training set for GR00T N1.7
objects   learn from the accepted episodes of a scan which object belongs to which task

    python -m offline.cli scan --out <new folder> <dataset> [<dataset> ...] [--baseline FILE] [--labels FILE] [--releases FILE]
    python -m offline.cli like <dataset name> --scan <scan folder> --out recipe.yaml
    python -m offline.cli build recipe.yaml --out <new folder> [--copy]
    python -m offline.cli objects --scan <scan folder> --out <new file.npz>

A new capture session is checked with run.py. To renew the reference of the group checks, scan accepted sets and copy the
baseline.json of that scan to curation/configs/baseline.json. The file of objects goes to curation/configs/objects.npz.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import yaml

from curation import baseline as B
from curation import policy as P
from curation.checks.registry import get_checks_by_category
from curation.config_utils import Config, apply_scenario, load_config
from curation.pipeline import compare, measure

from . import recipe as R
from .adapters import _jsonl, episode_files, lerobot_v2, load_labels
from .identity import content_keys, lineage_groups


def _one(job) -> dict:
    ep, cfg = job
    r = measure(ep, cfg)
    dead = {f["scope"][7:] for f in r["findings"] if f["check"] in ("camera.stuck", "camera.black")}
    r["keys"] = content_keys(ep, dead | set(r["unused"]["cameras"]))         # nobody looked at an unused camera; it may be stuck
    return r


def load_releases(path: Path | None) -> dict[tuple[str, str], dict]:
    out = {}
    for n, r in enumerate(_jsonl(path) if path else [], 1):
        for k in ("uid", "check", "by", "reason"):
            if not r.get(k):
                raise ValueError(f"{path}:{n}: {k} is missing")
        out[(r["uid"], r["check"])] = {"by": r["by"], "reason": r["reason"]}
    return out


def without_video(cfg: Config) -> Config:
    """For a quick look at the joint data only."""
    need = {c.name for c in get_checks_by_category("video_quality")} | {"camera_files"}
    return replace(cfg, process={k: [x for x in v if x not in need and k != "video_quality"] for k, v in cfg.process.items()})


def scan(roots: list[Path], out: Path, limit: int | None = None, video: bool = True, workers: int = 8,
         baseline: Path | None = None, labels: Path | None = None, releases: Path | None = None) -> list[dict]:
    if out.exists():
        raise FileExistsError(f"{out}: already exists; a scan never overwrites an earlier one")
    for r in roots:
        if out.resolve().is_relative_to(r.resolve()):
            raise ValueError(f"--out {out} is inside the source dataset {r}")
    cfg, marks, freed = load_config(), load_labels(labels), load_releases(releases)
    cfg = cfg if video else without_video(cfg)
    light = replace(cfg, baseline=None)                       # the reference pictures need not travel to every worker
    jobs = [(ep, light) for r in roots for ep in lerobot_v2(r, limit, marks)]
    for ep, _ in jobs:
        apply_scenario(ep.card, cfg.scenarios)
    with ProcessPoolExecutor(workers) as ex:
        recs = list(ex.map(_one, jobs, chunksize=4))
    for r in recs:
        r |= P.decide(r, cfg.policy, freed)                   # first pass: broken episodes must not shape the baseline
    base = json.loads(baseline.read_text(encoding="utf-8")) if baseline else B.build(recs, out.name, cfg)
    groups = lineage_groups({r["uid"]: r["keys"] for r in recs})
    for r in recs:
        compare(r, cfg, base)
        r |= P.decide(r, cfg.policy, freed)
        r |= {"lineage": groups[r["uid"]], "versions": {**cfg.versions, "baseline": base["name"]}}
        r["metrics"].pop("pictures", None)
    out.mkdir(parents=True)
    with open(out / "records.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if not baseline:
        (out / "baseline.json").write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    (out / "summary.md").write_text(summary(recs, cfg.policy), encoding="utf-8")
    write_issues(recs, cfg.policy, out / "issues.csv")
    return recs


def write_issues(recs: list[dict], policy: dict, path: Path) -> None:
    """One line per finding, for telling people which episode to look at. Faults of a limb that is left out anyway are not
    listed. The BOM makes Excel read it as UTF-8."""
    copies = defaultdict(list)
    for r in recs:
        copies[r["lineage"]].append(r)

    def name(r):
        _, split, i = r["uid"].split(":")
        return f"{r['dataset']}:{'_failed/' if split == 'failed' else ''}{int(i)}"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "episode", "episode_verdict", "verdict", "check", "problem", "scope", "detail", "same_recording", "video"])
        for r in recs:
            files = episode_files(r)[1] if r["findings"] else {}
            for x in r["findings"]:
                if x["scope"].removeprefix("limb:") in r["drop_limbs"] and policy["checks"][x["check"]].get("fix") != "drop_limb":
                    continue
                cam = x["scope"].removeprefix("camera:")
                w.writerow([r["dataset"], name(r).split(":")[1], r["verdict"], policy["checks"][x["check"]]["verdict"], x["check"], policy["checks"][x["check"]]["zh"], x["scope"],
                            x["detail"], " ".join(name(c) for c in copies[r["lineage"]] if c is not r), files.get(cam) or next(iter(files.values()), "")])


def summary(recs: list[dict], policy: dict) -> str:
    by = defaultdict(list)
    for r in recs:
        by[r["dataset"]].append(r)
    L = ["# Curation scan", "", f"{len(recs)} episodes, {len({r['lineage'] for r in recs})} distinct recordings, policy {policy['version']}, baseline {recs[0]['versions']['baseline'] if recs else '-'}", "",
         "| dataset | source | episodes | " + " | ".join(P.ORDER) + " | left out of training |", "|---|---|---|---|---|---|---|---|"]
    for d, rs in by.items():
        g = Counter(r["verdict"] for r in rs)
        L.append(f"| {d} | {rs[0]['card']['source']['value']} | {len(rs)} | " + " | ".join(str(g[v]) for v in P.ORDER) + " | "
                 + (", ".join(sorted({x for r in rs for x in r["drop_limbs"] + r["drop_cameras"]})) or "none") + " |")
    L += ["", "## Findings", "", "| dataset | verdict | finding | scope | episodes | example |", "|---|---|---|---|---|---|"]
    agg: dict = {}
    for r in recs:
        for f in r["findings"]:
            agg.setdefault((r["dataset"], f["check"], f["scope"]), [set(), f["detail"]])[0].add(r["uid"])
    order = sorted(agg.items(), key=lambda x: (-P.ORDER.index(policy["checks"][x[0][1]]["verdict"]), x[0][0], -len(x[1][0])))
    L += [f"| {d} | {policy['checks'][c]['verdict']} | {policy['checks'][c]['zh']} (`{c}`) | {s} | {len(v[0])} | {v[1]} |" for (d, c, s), v in order]
    skipped = Counter((r["dataset"], k, w) for r in recs for k, w in r["skipped"].items())
    if skipped:
        L += ["", "## Checks that did not run", ""] + [f"- {d}: {k}, {w} ({n} episodes)" for (d, k, w), n in skipped.items()]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("roots", nargs="+", type=Path)
    s.add_argument("--out", required=True, type=Path)
    s.add_argument("--limit", type=int)
    s.add_argument("--no-video", action="store_true")
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--baseline", type=Path, help="judge against a frozen baseline.json instead of this scan's own episodes")
    s.add_argument("--labels", type=Path)
    s.add_argument("--releases", type=Path)
    k = sub.add_parser("like")
    k.add_argument("dataset")
    k.add_argument("--scan", required=True, type=Path)
    k.add_argument("--out", required=True, type=Path)
    b = sub.add_parser("build")
    b.add_argument("recipe", type=Path)
    b.add_argument("--out", required=True, type=Path)
    b.add_argument("--releases", type=Path)
    b.add_argument("--copy", action="store_true", help="copy videos instead of linking, for sending the set elsewhere")
    o = sub.add_parser("objects")
    o.add_argument("--scan", required=True, type=Path)
    o.add_argument("--out", required=True, type=Path)
    o.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    if a.cmd == "like":
        x = R.like(a.dataset, a.scan)
        if a.out.exists():
            raise FileExistsError(f"{a.out}: already exists")
        a.out.write_text(yaml.safe_dump(x["recipe"], allow_unicode=True, sort_keys=False), encoding="utf-8")
        print(f"{len(x['recipe']['episodes'])} episodes -> {a.out}; no source found for {len(x['no_source_found'])}")
    elif a.cmd == "objects":
        from .objects import learn
        x = learn(a.scan, a.out, a.workers)
        for k, v in x["views"].items():
            t = v["tested"]
            print(f"{k}: {len(v['tasks'])} groups of tasks; tested on recordings it had not seen: {t['named']} of {t['episodes']} episodes "
                  f"named, {len(t['differ'])} differ from their label {t['differ'][:10]}")
        for k, why in x["left_out"].items():
            print(f"{k}: not used, {why}")
    elif a.cmd == "build":
        x = R.build(R.load(a.recipe), a.out, P.load(), load_releases(a.releases), a.copy)
        print(f"{x['episodes']} episodes, {x['frames']} frames -> {a.out}; left out {len(x['left_out'])}")
        for y in x["left_out"]:
            print(f"  {y['uid']}: {y['why']}")
    else:
        recs = scan(a.roots, a.out, a.limit, not a.no_video, a.workers, a.baseline, a.labels, a.releases)
        print(f"{len(recs)} episodes -> {a.out}/summary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
