"""Agentbot overrides of gr00t_script's object-centric skill constants (Packing M3; the IsaacLab tree stays unmodified).

A registry skill node's ``config`` holds the constants it was measured with (registry/registry.json, built by
tools/build_registry.py). ``applied(overrides)`` patches ``utils.constants`` in-process for the whole run, so
planning, the offline preview and playback all read the node's values:

- ``pinch_t``: the grasp pattern of the node's skill = its pinch function at t (Q-Latch: pouch_pinch, collector 0.53,
  M2.3 v2 0.56);
- ``target_rel_pose``: the skill's target rel_pose {"pos_m", "euler_xyz_deg"} in the object frame (approach /
  pre-target / leave are deltas from it and follow);
- ``open_t``: the skill's release (open) pattern = its pinch function at t. SATA S3: the tripod opened at 0.38 left
  the pads ~3 mm beside the 41 mm wide pouch on a 20 deg rotated grasp; 0.30 adds ~5 mm without lowering the pads.

Packing M2.3 ran the 0.56 closure through ``--pick_sweep`` (dclose +0.03 on every seed); from M3 the closure comes
from the registry node, and ``pick_perturb.applied`` perturbs around the overridden value.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# registry slot -> (SKILLS key, side, grasp pattern, pinch function in utils.constants.openarm_linkerhand_o6)
SKILL_SLOTS = {
    "pick.pouch.m2_qlatch": ("right_m2_qlatch_pinch", "right", "m2_qlatch_pinch", "pouch_pinch"),
    "pick.pouch.sata_cable": ("right_sata_cable_tripod", "right", "sata_cable_tripod", "pouch_tripod"),
    "pick.pouch.tie_bag": ("right_tie_bag_pinch", "right", "tie_bag_pinch", "pouch_pinch"),
}


@dataclass(frozen=True)
class SkillOverride:
    node: str  # registry node id
    skill: str
    side: str
    pattern: str
    pinch_fn: str
    pinch_t: float | None = None
    target_pos: tuple | None = None
    target_euler: tuple | None = None
    open_t: float | None = None

    def as_dict(self) -> dict:
        return {"node": self.node, "skill": self.skill, "pattern": self.pattern, "pinch_t": self.pinch_t,
                "target_pos": self.target_pos, "target_euler": self.target_euler, "open_t": self.open_t}


def from_node(node: dict) -> SkillOverride:
    slot = node["slot"]
    if slot not in SKILL_SLOTS:
        raise ValueError(f"no skill override mapping for slot {slot!r} (known: {sorted(SKILL_SLOTS)})")
    skill, side, pattern, fn = SKILL_SLOTS[slot]
    cfg = node.get("config", {})
    rel = cfg.get("target_rel_pose") or {}
    return SkillOverride(node["id"], skill, side, pattern, fn,
                         pinch_t=float(cfg["pinch_t"]) if "pinch_t" in cfg else None,
                         target_pos=tuple(float(v) for v in rel["pos_m"]) if "pos_m" in rel else None,
                         target_euler=tuple(float(v) for v in rel["euler_xyz_deg"]) if "euler_xyz_deg" in rel else None,
                         open_t=float(cfg["open_t"]) if "open_t" in cfg else None)


def from_registry(path: str | Path, node_ids: list[str]) -> list[SkillOverride]:
    nodes = {n["id"]: n for n in json.loads(Path(path).read_text())["nodes"]}
    missing = [i for i in node_ids if i not in nodes]
    if missing:
        raise KeyError(f"registry {path} has no nodes {missing}")
    return [from_node(nodes[i]) for i in node_ids]


def pinch_t(overrides: list[SkillOverride], pattern: str) -> float | None:
    """The overridden pinch t of a grasp pattern (None when no override sets it)."""
    return next((o.pinch_t for o in overrides if o.pattern == pattern and o.pinch_t is not None), None)


@contextmanager
def applied(overrides: list[SkillOverride]):
    """Patch utils.constants with the overrides; restored on exit."""
    from utils import constants as C
    from utils.constants import openarm_linkerhand_o6 as O6

    saved = []
    try:
        for o in overrides:
            cfg = C.SKILLS[o.skill][o.side]
            saved.append((cfg, "target", cfg["target"]))
            saved.append((C.FINGER_PATTERNS, o.pattern, C.FINGER_PATTERNS[o.pattern]))
            if o.open_t is not None:
                release = cfg["release"]
                saved.append((C.FINGER_PATTERNS, release, C.FINGER_PATTERNS[release]))
                C.FINGER_PATTERNS[release] = getattr(O6, o.pinch_fn)(o.open_t)
            if o.target_pos is not None or o.target_euler is not None:
                cfg["target"] = {**cfg["target"],
                                 **({"pos": np.asarray(o.target_pos, float)} if o.target_pos is not None else {}),
                                 **({"euler": np.asarray(o.target_euler, float)} if o.target_euler is not None else {})}
            if o.pinch_t is not None:
                C.FINGER_PATTERNS[o.pattern] = getattr(O6, o.pinch_fn)(o.pinch_t)
        yield
    finally:
        for holder, key, value in reversed(saved):
            holder[key] = value
