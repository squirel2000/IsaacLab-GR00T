"""Finger-pad side clearance of a pick descent (CPU), for the offline motion preview (Packing SATA S2/S3).

In the Packing scene the soft pouches meet the right hand only through kinematic pad boxes on the index, middle and
thumb distal links (packing_scene_0_env_cfg.FINGER_PADS). A pinch closes along the pouch's short axis (x of the
target_pouch_pose frame), so the open pads must come down beside the pouch, not on it.

SATA S1 (transfer baseline, 18/20): both failures were far-right layouts at +22 deg yaw whose nominal grasp put right
joint1 at its limit, so the motion select rotated the grasp (1112: -10 deg, 1115: +20 deg). Near that limit the
replayed arm lagged up to 35 mm on the 12 cm descent and swept the index pad 9-14 mm onto the 13.5 mm thick pouch
(1112: flipped it on edge) or grazed its side (1115: 0.8 mm; the pouch rose 13 mm before the pinch closed and slid
out at the transport). Every success kept >= 4.8 mm. The thin tie bag (3.5 mm) succeeded 20/20 with pads up to 5 mm
onto the film, so the gate is per pouch (``PAD_CLEAR_MIN_MM``).

Model: the kinematics URDF (arm joints from the IK replay, the six commanded O6 hand values, dips by the URDF mimic)
reproduces the simulator's distal link poses to 0.0 mm; the replayed pad clearance tracks the simulator's within
~1-4 mm on the 40 S1 episodes.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pinocchio as pin
from openarm_agent.runtime import quat
from openarm_agent.verify.ik_replay import ARM_JOINTS, BASE_POS, urdf_path

# packing_scene_0_env_cfg.FINGER_PADS: pad -> (distal link, box size [m], box centre in the link frame [m])
PADS = {"index": ("R_index_distal", (0.020, 0.012, 0.020), (0.007, 0.0, 0.028)),
        "middle": ("R_middle_distal", (0.020, 0.012, 0.020), (0.007, 0.0, 0.028)),
        "thumb": ("R_thumb_distal", (0.015, 0.016, 0.019), (-0.0045, 0.0, 0.0395))}
O6_KEYS = ("index_mcp_pitch", "middle_mcp_pitch", "ring_mcp_pitch", "pinky_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw")
MIMIC = {"R_index_dip": ("R_index_mcp_pitch", 0.89), "R_middle_dip": ("R_middle_mcp_pitch", 0.89),
         "R_ring_dip": ("R_ring_mcp_pitch", 0.89), "R_pinky_dip": ("R_pinky_mcp_pitch", 0.89),
         "R_thumb_dip": ("R_thumb_cmc_pitch", 2.29)}
RIGHT_HAND_ACTION = slice(20, 26)  # env action: left eef 7, right eef 7, left hand 6, right hand 6 (O6_KEYS order)
LOW_MARGIN_M = 0.005  # a pad counts while its bottom is below the pouch top + 5 mm
# Minimum pad side clearance [mm] on the pick descent, per pouch (no entry = not gated). SATA S1: failures <= 0.8 mm,
# successes >= 4.8 mm.
PAD_CLEAR_MIN_MM = {"sata_cable": 3.0}
_SIGNS = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)


class HandFK:
    """World poses of the right distal links from the 14 arm joints (ARM_JOINTS order) and the 6 right O6 values."""

    def __init__(self, urdf: str | None = None):
        self.model = pin.buildModelFromUrdf(str(urdf or urdf_path()))
        self.data = self.model.createData()
        self._qidx = {n: self.model.joints[self.model.getJointId(n)].idx_q for n in self.model.names[1:]}
        self._fid = {link: self.model.getFrameId(link) for link, _, _ in PADS.values()}

    def _q(self, arm14, hand6) -> np.ndarray:
        q = pin.neutral(self.model)
        for name, v in zip(ARM_JOINTS, arm14):
            q[self._qidx[name]] = v
        vals = {f"R_{k}": float(v) for k, v in zip(O6_KEYS, hand6)}
        vals.update({dip: m * vals[src] for dip, (src, m) in MIMIC.items()})
        for name, v in vals.items():
            q[self._qidx[name]] = v
        return q

    def pad_corners(self, arm14, hand6) -> dict[str, np.ndarray]:
        """pad -> (8, 3) world corners of its box."""
        pin.framesForwardKinematics(self.model, self.data, self._q(arm14, hand6))
        out = {}
        for pad, (link, size, off) in PADS.items():
            m = self.data.oMf[self._fid[link]]
            local = np.asarray(off) + 0.5 * _SIGNS * np.asarray(size)
            out[pad] = m.translation + BASE_POS + local @ m.rotation.T
        return out


@lru_cache(maxsize=1)
def hand_fk() -> HandFK:
    return HandFK()


def descent_window(actions, waypoints, labels, pick_step: str, side: str = "right") -> tuple[int, int]:
    """Action steps [a, b): from the pick approach waypoint to the pinch starting to close (pinch dwell: the hand
    arrives open at the target, holds, then closes; b = first step after the arrival whose hand command changes)."""
    actions = np.asarray(actions)
    cols = slice(7, 10) if side == "right" else slice(0, 3)
    idx = {lab["index"]: i for i, lab in enumerate(labels) if lab["step"] == pick_step}

    def hits(i):
        return np.flatnonzero(np.linalg.norm(actions[:, cols] - np.asarray(waypoints[i][f"{side}_eef"][:3]), axis=1) < 1e-6)

    a = int(hits(idx[0])[-1]) if 0 in idx and len(hits(idx[0])) else 0
    arrive = hits(idx[2])
    if not len(arrive):
        return a, len(actions)
    arrive = int(arrive[0])
    hand = actions[:, RIGHT_HAND_ACTION]
    moving = np.flatnonzero(np.abs(hand[arrive:] - hand[arrive]).max(axis=1) > 1e-3)
    return a, (arrive + int(moving[0])) if len(moving) else int(hits(idx[2])[-1]) + 1


def pad_clearance_mm(q, actions, waypoints, labels, pick_step: str, pouch_pose, footprint_m, half_thickness_m,
                     fk: HandFK | None = None) -> float:
    """Minimum over the pick descent and the three pads of (pad inner edge |x| - pouch half width) [mm], counting a
    pad only while its bottom is below the pouch top + LOW_MARGIN_M; x = the pouch's short axis. inf when no pad
    comes that low; negative = a pad comes down on the pouch."""
    fk = fk or hand_fk()
    actions = np.asarray(actions)
    p = np.asarray(pouch_pose, float)
    rot = quat.to_rotation(p[3:7])  # simulator quaternion order
    table_z = p[2] - half_thickness_m
    top_z = table_z + 2 * half_thickness_m + LOW_MARGIN_M
    half_w = footprint_m[0] / 2
    a, b = descent_window(actions, waypoints, labels, pick_step)
    best = np.inf
    for i in range(a, b):
        for corners in fk.pad_corners(q[i], actions[i, RIGHT_HAND_ACTION]).values():
            if corners[:, 2].min() >= top_z:
                continue
            x = rot.inv().apply(corners - p[:3])[:, 0]
            best = min(best, float(np.abs(x).min() - half_w))
    return best * 1000.0
