"""Packing M2.3 pick tolerance sweep: perturb the object-centric pick pose and the pinch closure of one episode.

The collector's DR never perturbs the pick pose (gr00t_script `UnifiedPickPlaceSkill._target_pose` adds the action
offsets to place targets only), so the pick tolerance is measured with an explicit perturbation of the SKILLS
constants (an agentbot override; the IsaacLab tree is untouched):

- position: the rel_pose target in the pouch frame += (dx, dy, dz) [m]; approach / pre-target / leave follow it,
  since they are deltas from the target;
- orientation: the target rotation is post-multiplied by R_xyz(droll, dpitch, dyaw) [deg], i.e. a rotation about
  the hand's own axes at the target;
- closure: the pinch pattern t (pouch_pinch, nominal 0.53) += dclose; the carry uses the same pattern.

frame="pouch" models an error of the perceived pouch pose instead (M3b perception budget): the whole target pose is
moved by the error transform E = (dx, dy, dz; R_xyz(droll, dpitch, dyaw)) expressed in the pouch frame, i.e. the
target becomes E * T: its position rotates about the pouch origin (the node centroid) and its rotation is
pre-multiplied. A planar error (dx, dy, dyaw) keeps every hand point at its height above the pouch. The approach /
pre-target / leave deltas stay along the true pouch z, which is what the perceived frame gives under a yaw error.

`applied(delta)` patches `utils.constants` in place for the duration of one episode (planning, offline preview and
playback all read it) and restores it afterwards.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass

import numpy as np
from scipy.spatial.transform import Rotation

PICK_SKILL = {"m2_qlatch": "right_m2_qlatch_pinch", "sata_cable": "right_sata_cable_tripod", "tie_bag": "right_tie_bag_pinch"}
OBJECT_OF_SKILL = {v: k for k, v in PICK_SKILL.items()}
PINCH = {"m2_qlatch": ("m2_qlatch_pinch", 0.53), "sata_cable": ("sata_cable_tripod", 0.565), "tie_bag": ("tie_bag_pinch", 0.532)}
PINCH_FN = {"m2_qlatch": "pouch_pinch", "sata_cable": "pouch_tripod", "tie_bag": "pouch_pinch"}  # in openarm_linkerhand_o6
AXES = ("dx", "dy", "dz", "droll", "dpitch", "dyaw", "dclose")
RANGES = {"dx": (-0.015, 0.015), "dy": (-0.015, 0.015), "dz": (-0.006, 0.012),   # m, pouch frame
          "droll": (-10.0, 10.0), "dpitch": (-10.0, 10.0), "dyaw": (-10.0, 10.0),  # deg, hand frame
          "dclose": (-0.05, 0.05)}                                                  # pinch t
FRAMES = ("hand", "pouch")


@dataclass(frozen=True)
class PickDelta:
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    droll: float = 0.0
    dpitch: float = 0.0
    dyaw: float = 0.0
    dclose: float = 0.0
    frame: str = "hand"   # "hand": tolerance sweep (R6-R8); "pouch": perceived-pose error (see the module docstring)

    def __post_init__(self):
        if self.frame not in FRAMES:
            raise ValueError(f"frame must be one of {FRAMES}, got {self.frame!r}")

    def as_dict(self) -> dict:
        return asdict(self)


def lhs(n: int, seed: int, ranges: dict = RANGES) -> list[PickDelta]:
    """Latin hypercube over the sweep axes: each axis split into n equal strata, one sample per stratum."""
    rng = np.random.default_rng(seed)
    cols = {}
    for k in AXES:
        lo, hi = ranges[k]
        u = (rng.permutation(n) + rng.random(n)) / n
        cols[k] = lo + u * (hi - lo)
    return [PickDelta(**{k: float(round(cols[k][i], 6)) for k in AXES}) for i in range(n)]


def perturbed_target(target: dict, d: PickDelta) -> dict:
    err = Rotation.from_euler("xyz", [d.droll, d.dpitch, d.dyaw], degrees=True)
    pos, rot = np.asarray(target["pos"], float), Rotation.from_euler("xyz", target["euler"], degrees=True)
    if d.frame == "pouch":
        pos, rot = err.apply(pos), err * rot
    else:
        rot = rot * err
    return {**target, "pos": pos + np.array([d.dx, d.dy, d.dz]), "euler": rot.as_euler("xyz", degrees=True)}


@contextmanager
def applied(d: PickDelta | None, obj: str = "m2_qlatch", side: str = "right", t0: float | None = None):
    """Perturb around the current constants; ``t0`` is the pinch t the closure delta adds to (default: the collector's
    PINCH value; Packing M3 passes the registry override, skill_overrides.pinch_t)."""
    if d is None or d == PickDelta():
        yield
        return
    from utils import constants as C
    from utils.constants import openarm_linkerhand_o6 as O6

    cfg = C.SKILLS[PICK_SKILL[obj]][side]
    pattern, collector_t0 = PINCH[obj]
    t0 = collector_t0 if t0 is None else t0
    old_target, old_pattern = cfg["target"], C.FINGER_PATTERNS[pattern]
    cfg["target"] = perturbed_target(old_target, d)
    C.FINGER_PATTERNS[pattern] = getattr(O6, PINCH_FN[obj])(t0 + d.dclose)
    try:
        yield
    finally:
        cfg["target"] = old_target
        C.FINGER_PATTERNS[pattern] = old_pattern
