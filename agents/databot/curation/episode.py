"""Canonical episode record. Every check reads this, so no check knows a dataset layout or a robot's joint count."""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import signals

SOURCES = ("real_teleop", "real_policy", "real_dagger", "sim", "human_retargeted", "synthetic", "unknown")
OUTCOMES = ("success", "failure", "recovery", "discard", "unknown")

_SIDE = (("left", re.compile(r"(^|_)(left|l|lh)(_|$)")), ("right", re.compile(r"(^|_)(right|r|rh)(_|$)")))
_KIND = (
    ("eef", re.compile(r"eef|tcp|r6d|quat")),
    ("gripper", re.compile(r"gripper|jaw")),
    ("hand", re.compile(r"thumb|index|middle|ring|pinky|mcp|cmc|pip|dip")),
    ("torso", re.compile(r"waist|head|neck|torso|lift")),
    ("arm", re.compile(r"joint_?\d|shoulder|elbow|wrist")),
)


def group_of(name: str) -> str:
    """Limb group from the channel name, e.g. 'rh_index_mcp_pitch' -> 'right_hand'."""
    n = name.lower()
    side = next((s for s, r in _SIDE if r.search(n)), "")
    kind = next((k for k, r in _KIND if r.search(n)), "other")
    return f"{side}_{kind}" if side and kind != "torso" else kind


@dataclass
class Episode:
    uid: str                      # <dataset>:<split>:<index>; a file index alone is not unique
    dataset: str
    split: str
    index: int
    root: Path                    # dataset folder
    path: Path
    fps: float
    t: np.ndarray
    state: np.ndarray
    action: np.ndarray
    state_names: list[str]
    action_names: list[str]
    videos: dict[str, Path]       # what is on disk, not what info.json claims; or an object with read_frames()
    declared_cameras: list[str]
    task: str | None
    card: dict                    # source, embodiment, outcome..., each {value, origin}
    ref: dict | None = None       # pointer to the source episode when the dataset records one
    cache: dict = field(default_factory=dict, repr=False)      # camera -> signals.Camera, so a video is read once

    def camera(self, name: str) -> "signals.Camera":
        if name not in self.cache:
            self.cache[name] = signals.measure(self.videos[name])
        return self.cache[name]

    def groups(self, which: str = "state") -> dict[str, list[int]]:
        out: dict[str, list[int]] = {}
        for i, n in enumerate(self.state_names if which == "state" else self.action_names):
            out.setdefault(group_of(n), []).append(i)
        return out

    def used(self, kind: str, name: str) -> bool:
        """Does training take this camera or limb? card['use'] lists names or patterns under 'cameras' and 'limbs'; a list
        that is not there means all of them, so nothing goes unchecked by accident."""
        wanted = (self.card.get("use") or {}).get("value", {}).get(kind)
        return wanted is None or any(fnmatch.fnmatch(name, w) for w in wanted)

    def unused(self) -> dict[str, list[str]]:
        cams = dict.fromkeys([*self.declared_cameras, *self.videos])
        return {"cameras": [c for c in cams if not self.used("cameras", c)], "limbs": [g for g in self.groups() if not self.used("limbs", g)]}

    @property
    def cohort(self) -> str:
        """Thresholds are only compared inside one cohort."""
        return "|".join(str(self.card[k]["value"]) for k in ("source", "embodiment")) + f"|{self.task}"
