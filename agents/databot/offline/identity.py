"""Which episodes are the same recording. Runs before anything counts, scores or splits."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from curation.episode import Episode


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:20]


def content_keys(ep: Episode, dead_cameras: set[str] = frozenset()) -> list[str]:
    """State and each video are separate keys: a re-aligned set keeps the video and changes the state.
    A stuck camera writes the same bytes in different episodes, so its video identifies nothing."""
    s = hashlib.sha256(np.round(ep.state, 5).astype("<f4").tobytes()).hexdigest()[:20]
    keys = [f"state:{s}"] + [f"video:{file_sha(p)}" for c, p in sorted(ep.videos.items()) if c not in dead_cameras]
    if ep.ref:                    # two different cuts of one recording share no bytes, only the recorded pointer
        keys.append(f"ref:{ep.ref['dataset']}:{ep.ref['episode']}")
    return keys


def lineage_groups(keys: dict[str, list[str]]) -> dict[str, str]:
    """Union episodes sharing any key. The group id is the split key, so copies never cross train and validation."""
    parent = {u: u for u in keys}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict[str, str] = {}
    for u, ks in keys.items():
        for k in ks:
            if k in owner:
                a, b = sorted((find(owner[k]), find(u)))
                parent[b] = a
            else:
                owner[k] = u
    return {u: find(u) for u in keys}
