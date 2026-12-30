"""Learn configs/objects.npz from accepted episodes: which picture belongs to which task."""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from curation import objects as O
from curation import policy as P
from curation.baseline import GOOD
from curation.checks.video_quality.task_object import TaskObject
from curation.config_utils import apply_scenario, load_config

from .adapters import _jsonl, lerobot_v2

PARTS = {"real_dagger"}        # corrections: they often end before the object is in the hand, so their pictures teach nothing


def _look(job) -> dict[str, np.ndarray]:
    ep, cfg = job
    c = TaskObject(cfg)
    v = O.views(ep, c.cameras(ep), c.limbs(ep, ("hand", "gripper")), c.th, (ep.card.get("place") or {}).get("value"))
    ep.cache.clear()
    return {k: {n: O.embed(x, 1) for n, x in p.items() if x} for k, p in v.items() if p["object"]}


def examples(scan: Path, workers: int) -> list[dict]:
    """One entry per distinct whole recording that was accepted."""
    cfg, recs = load_config(), {r["uid"]: r for r in _jsonl(scan / "records.jsonl")}
    ok, seen = set(), set()
    for u, r in recs.items():
        card = r["card"]
        if r["verdict"] in P.USABLE and card["outcome"]["value"] in GOOD and card["source"]["value"] not in PARTS and r["lineage"] not in seen:
            seen.add(r["lineage"])
            ok.add(u)
    jobs = []
    for root in sorted({recs[u]["root"] for u in ok}):
        for ep in lerobot_v2(Path(root)):
            if ep.uid in ok:
                apply_scenario(ep.card, cfg.scenarios)
                jobs.append((ep, cfg))
    with ProcessPoolExecutor(workers) as ex:
        found = list(ex.map(_look, jobs, chunksize=4))
    return [{"dataset": e.dataset, "index": e.index, "task": e.task, "card": e.card, "views": f} for (e, _), f in zip(jobs, found)]


def folds(rows: list[dict], n: int = 10) -> np.ndarray:
    """Recordings of one dataset look alike, so they stay together. With fewer than three datasets, blocks of episodes do."""
    names = [r["dataset"] for r in rows]
    unit = names if len(set(names)) > 2 else [f"{r['dataset']}/{r['index'] // 5}" for r in rows]
    order = {u: i % n for i, u in enumerate(dict.fromkeys(unit))}
    return np.array([order[u] for u in unit])


def train(rows: list[dict], y: np.ndarray, classes: int, th) -> tuple[np.ndarray, np.ndarray]:
    """Twice: the second time without the episodes whose pictures contradict their own label."""
    none = np.concatenate([r["x"]["nothing"] for r in rows if "nothing" in r["x"]])

    def once(keep):
        x = np.concatenate([rows[i]["x"]["object"] for i in keep] + [none])
        t = np.concatenate([np.repeat(y[keep], [len(rows[i]["x"]["object"]) for i in keep]), np.full(len(none), classes)])
        return O.fit(x, t, classes + 1)
    wb = once(np.arange(len(rows)))
    said = [O.vote(O.chances(r["x"]["object"], *wb), .6, 0) for r in rows]
    return once(np.array([i for i, s in enumerate(said) if s in (y[i], O.UNSURE)]))


def learn_view(rows: list[dict], th) -> tuple[dict, tuple] | None:
    """rows: dataset, index, task, x. Tasks that look the same in this view become one group."""
    count = Counter(r["task"] for r in rows)
    groups = [[t] for t, n in sorted(count.items()) if n >= th("object_min")]
    rows = [r for r in rows if count[r["task"]] >= th("object_min")]
    while len(groups) > 1:
        y, fold = np.array([next(i for i, g in enumerate(groups) if r["task"] in g) for r in rows]), folds(rows)
        said, mass = [None] * len(rows), np.zeros((len(groups), len(groups) + 1))
        for f in np.unique(fold):
            tr = np.flatnonzero(fold != f)
            if len(set(y[tr])) < len(groups):
                continue
            wb = train([rows[i] for i in tr], y[tr], len(groups), th)
            for i in np.flatnonzero(fold == f):
                c = O.chances(rows[i]["x"]["object"], *wb)
                said[i] = O.vote(c, th("object_agree"), th("object_sure"))
                mass[y[i]] += c.mean(0)
        mass /= mass.sum(1, keepdims=True)
        alike = np.minimum(mass[:, :-1], mass[:, :-1].T)
        np.fill_diagonal(alike, 0)
        if alike.max() > .2:                                    # both ways, so a block of wrong labels does not join two tasks
            a, b = sorted(np.unravel_index(alike.argmax(), alike.shape))
            groups[a] += groups.pop(b)
            continue
        named = [i for i, s in enumerate(said) if s not in (O.UNSURE, O.NOTHING)]
        differ = [f"{rows[i]['dataset']}:{rows[i]['index']}" for i in named if said[i] != y[i]]
        info = {"tasks": groups, "episodes": dict(Counter(r["task"] for r in rows)),
                "tested": {"episodes": len(rows), "named": len(named), "differ": differ}}
        return (info, train(rows, y, len(groups), th)) if len(named) >= len(rows) / 2 else None
    return None


def learn(scan: Path, out: Path, workers: int = 8) -> dict:
    if out.exists():
        raise FileExistsError(f"{out}: already exists")
    cfg, by = load_config(), defaultdict(list)
    for e in examples(scan, workers):
        for view, x in e["views"].items():
            by[O.key(e["card"], view)].append({**e, "x": x})
    info = {"name": scan.name, "model": O.model_id(str(O.model_path())), "views": {}, "left_out": {}}
    weights = {}
    for k, rows in sorted(by.items()):
        got = learn_view(rows, cfg)
        if got is None:
            info["left_out"][k] = f"{len(rows)} episodes: only one task, too few of each, or the view does not tell them apart"
            continue
        info["views"][k], weights[k] = got
        if k.endswith("|place"):
            info["views"][k]["place"] = rows[0]["card"]["place"]["value"]
    O.Reference.save(out, info, weights)
    return info
