"""Motion variants applied on top of the collector's flow waypoints (agentbot side; gr00t_script stays unchanged).

Packing M2.2/M2.3 findings (offline Pink replay, validated against the simulator traces):

- Reach failures are path- and branch-dependent: the pick target is reachable within the joint limits, but the local
  Pink IK with its null-space posture can slide right joint1 into its lower limit on the way down (seed 1024: 25 mm
  short at the pick whatever the approach path). Rotating the grasp about the pouch's vertical axis moves the IK
  onto another branch, so the runner can preview candidates offline and take the nearest feasible one
  (verify/packing_reach.select_motion).
- The collector closes the hand while descending the last centimetre (hand joints interpolate over the
  pre_target -> target segment), so a lagging arm pinches too high (seed 1017: 4 mm high, 3 mm short -> shallow
  pinch -> dropped in transport).

Variants (``MotionChoice``):

- ``approach_path="translate_first"``: one via-point before the pick's approach waypoint: the approach position with
  the start orientation (move over the pouch, then turn the wrist).
- ``yaw_coupling`` k and ``yaw_offset_deg`` d: plan the grasp in a virtual pouch frame whose yaw is k * yaw + d
  (rotation about the pouch's vertical axis through its centroid; the pinch point stays on the pouch).
- ``along_m`` s: the grasp moves s along the pouch's long side (its y axis), so that no fingertip comes down on the tray
  wall; the place moves with it, the pouch lands where it would have.
- ``lean`` g: slope of a pouch leaning on the tray wall along its y axis (perception.pouch.leaning): a grasp moved by
  ``along_m`` is g * along_m higher. Not a choice, it comes with the perceived pose.
- ``pinch_dwell``: reach the pick target with the hand still open, then close it while the arm holds the target
  (a stationary grasp segment), as a person stops before pinching.

Packing M2.3c (M2.3b seed 2017 and the two worst placements 2025/2005): the carried pouch hangs ~15 cm below the
wrist; it slipped in the pinch (6.5-23.5 mm) only when it crossed into the tray zone <= 9 mm above the 20 mm wall.
Two causes put it there: a 75-step movement segment over a long transport outran the env's Pink IK (wrist lag up to
18 cm, then a fast low catch-up sweep), and the DR place-approach z offset (std 20 mm, unbounded) put the approach
as low as 12 mm below the place target.

- ``paced``: movement segments lengthened so their peak per-step change stays within MOVEMENT_PACE
  (robo_api.PacedTrajectoryPlayer), i.e. move only as fast as the arm can follow.
- ``place_clearance``: the place approach stays at least PLACE_APPROACH_MIN_DZ above the place target (the DR
  approach z offset is floored).
- ``place_carry``: carry the pouch at carry height (>= CARRY_MIN_DZ above the place target, at least the pick-leave
  height) to above the place approach, hold there CARRY_HOLD steps (the arm catches up, the pouch stops swinging),
  then lower vertically to the approach. In 2017 the transport drove right joint4 and joint6 into their limits; the
  wrist stalled ~40 steps and caught up in a sweep that ended at the (low) approach; with the carry point the catch-up
  happens at carry height and the pouch enters the tray only by the vertical descent.
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass

import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent.runtime import quat

APPROACH_PATHS = ("collector", "translate_first")
VIA_INDEX = -1    # label index of the translate_first via-point
DWELL_INDEX = -2  # label index of the pinch_dwell arrival waypoint
CARRY_INDEX = -3  # label index of the place_carry waypoint (above the place approach, at carry height)
CARRY_HOLD_INDEX = -4  # label index of the place_carry hold (same pose: a stationary short-shift segment)
HOVER_INDEX = -5       # label index of the pick_hover waypoint (above the pick target, hand open)
HOVER_HOLD_INDEX = -6  # label index of the pick_hover hold (same pose: a stationary short-shift segment)
HOVER_DZ = 0.03        # pick_hover: 3 cm above the pick target / pre-target (the pads ~16 mm over a SATA pouch top)
CARRY_MIN_DZ = 0.08  # carry height >= 8 cm above the place target (pouch centre ~8 cm over the tray wall)
MOVEMENT_PACE = {"max_step_m": 0.005, "max_step_rad": float(np.radians(3.0))}  # peak per-step change (M2.3c)
PLACE_APPROACH_NOMINAL_DZ = 0.05  # SKILLS place approach: 5 cm above the place target (z in the tray frame)
PLACE_APPROACH_MIN_DZ = 0.04      # M2.3c: >= 4 cm above it -> DR approach z offset floored at -1 cm


@dataclass(frozen=True)
class MotionChoice:
    approach_path: str = "collector"
    yaw_coupling: float = 1.0
    yaw_offset_deg: float = 0.0
    pinch_dwell: bool = False
    paced: bool = False
    place_clearance: bool = False
    place_carry: bool = False
    pick_hover: bool = False
    along_m: float = 0.0
    lean: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)


def player_config(choice: MotionChoice) -> dict:
    """TrajectoryPlayer kwargs (robo_api.PacedTrajectoryPlayer) for a motion choice."""
    from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG

    return {**TRAJECTORY_PLAYER_CONFIG, **(MOVEMENT_PACE if choice.paced else {})}


def effective_offsets(pose_offsets: dict | None, choice: MotionChoice, place_action: str = "place") -> dict | None:
    """DR pose offsets the motion actually uses: with place_clearance, the place approach z offset is floored so the
    approach stays >= PLACE_APPROACH_MIN_DZ above the place target. The input is not modified."""
    if pose_offsets is None or not choice.place_clearance or place_action not in pose_offsets:
        return pose_offsets
    floor = PLACE_APPROACH_MIN_DZ - PLACE_APPROACH_NOMINAL_DZ
    xyz = np.asarray(pose_offsets[place_action]["approach_xyz"], float)
    if xyz[2] >= floor:
        return pose_offsets
    out = copy.deepcopy(pose_offsets)
    out[place_action]["approach_xyz"] = np.r_[xyz[:2], floor]
    return out


def virtual_yaw_quat(q, yaw_coupling: float, yaw_offset_deg: float = 0.0) -> np.ndarray:
    """Orientation with its yaw (about world Z) mapped to k * yaw + offset; roll/pitch kept."""
    r = quat.to_rotation(q)
    yaw = r.as_euler("ZYX")[0]
    return quat.from_rotation(Rotation.from_euler("Z", (yaw_coupling - 1.0) * yaw + np.radians(yaw_offset_deg)) * r)


class _PoseRow:
    def __init__(self, row):
        self.row = np.asarray(row, float)

    def __getitem__(self, i):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.row.copy()


def planning_obs(obs, object_key: str, yaw_coupling: float, yaw_offset_deg: float = 0.0, along_m: float = 0.0,
                 lean: float = 0.0):
    """Shallow obs copy whose scene_obs[object_key] is moved ``along_m`` along the object's own y axis (which rises by
    ``lean`` per metre) and has the yaw k * yaw + offset (the env is untouched)."""
    if yaw_coupling == 1.0 and yaw_offset_deg == 0.0 and along_m == 0.0:
        return obs
    row = getattr(obs["scene_obs"][object_key], "torch", obs["scene_obs"][object_key])
    pose = np.asarray(row[0].cpu().numpy(), float).copy()
    pose[:3] += quat.to_rotation(pose[3:7]).apply([0.0, along_m, 0.0]) + [0.0, 0.0, lean * along_m]
    pose[3:7] = virtual_yaw_quat(pose[3:7], yaw_coupling, yaw_offset_deg)
    return {**obs, "scene_obs": {**obs["scene_obs"], object_key: _PoseRow(pose)}}


def _index_of(labels: list, step: str, index: int) -> int:
    return next(j for j, label in enumerate(labels) if label["step"] == step and label["index"] == index)


def apply_approach_path(waypoints: list, labels: list, pick_step: str, variant: str, side: str = "right"):
    """Insert the variant's via-point before the pick's approach waypoint (labels get index -1 for it)."""
    if variant == "collector":
        return waypoints, labels
    if variant != "translate_first":
        raise ValueError(f"approach path must be one of {APPROACH_PATHS}, got {variant!r}")
    i = _index_of(labels, pick_step, 0)
    start, approach = waypoints[i - 1], waypoints[i]
    key = f"{side}_eef"
    via = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in approach.items()}
    via[key] = np.r_[np.asarray(approach[key][:3], float), np.asarray(start[key][3:7], float)]
    return waypoints[:i] + [via] + waypoints[i:], labels[:i] + [{"step": pick_step, "index": VIA_INDEX}] + labels[i:]


def _hand_keys(waypoint: dict, side: str) -> list[str]:
    return [k for k in waypoint if k == f"{side}_hand_bool" or k.startswith((f"{side}_grasp", f"{side}_release"))]


def apply_pinch_dwell(waypoints: list, labels: list, pick_step: str, side: str = "right"):
    """Insert an arrival waypoint before the pick target: the target pose with the hand as before (open).

    pre_target -> arrival is then a plain move with the hand open, and arrival -> target a stationary grasp segment
    (the trajectory player closes the hand over it). No-op when the target does not change the grasp.
    """
    i = _index_of(labels, pick_step, 2)
    before, target = waypoints[i - 1], waypoints[i]
    if before.get(f"{side}_hand_bool") == target.get(f"{side}_hand_bool"):
        return waypoints, labels
    arrival = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v)
               for k, v in target.items() if k not in _hand_keys(target, side)}
    arrival.update({k: before[k] for k in _hand_keys(before, side)})
    return waypoints[:i] + [arrival] + waypoints[i:], labels[:i] + [{"step": pick_step, "index": DWELL_INDEX}] + labels[i:]


def apply_place_carry(waypoints: list, labels: list, place_step: str, side: str = "right"):
    """Insert a carry waypoint and its hold before the place approach: the approach orientation and xy, at
    max(previous waypoint z, approach z, place target z + CARRY_MIN_DZ); hand as at the approach (still holding)."""
    i = _index_of(labels, place_step, 0)
    target = waypoints[_index_of(labels, place_step, 2)]
    key = f"{side}_eef"
    before, approach = waypoints[i - 1], waypoints[i]
    z = max(float(before[key][2]), float(approach[key][2]), float(target[key][2]) + CARRY_MIN_DZ)
    carry = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in approach.items()}
    carry[key] = np.r_[np.asarray(approach[key][:2], float), z, np.asarray(approach[key][3:7], float)]
    hold = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in carry.items()}
    new_labels = [{"step": place_step, "index": CARRY_INDEX}, {"step": place_step, "index": CARRY_HOLD_INDEX}]
    return waypoints[:i] + [carry, hold] + waypoints[i:], labels[:i] + new_labels + labels[i:]


def apply_pick_hover(waypoints: list, labels: list, pick_step: str, side: str = "right"):
    """Insert a hover waypoint and its hold between the pick approach and the descent: the pick target's orientation
    and xy, HOVER_DZ above the higher of pre-target and target; hand as at the approach (open). The arm catches up
    over the pouch, then lowers the last few centimetres slowly instead of arriving with the approach's lag."""
    i = _index_of(labels, pick_step, 0)
    key = f"{side}_eef"
    target = waypoints[_index_of(labels, pick_step, 2)]
    pre = next((waypoints[j] for j, lab in enumerate(labels) if lab["step"] == pick_step and lab["index"] == 1), target)
    approach = waypoints[i]
    z = max(float(pre[key][2]), float(target[key][2])) + HOVER_DZ
    hover = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in approach.items()}
    hover[key] = np.r_[np.asarray(target[key][:2], float), z, np.asarray(target[key][3:7], float)]
    hold = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in hover.items()}
    new_labels = [{"step": pick_step, "index": HOVER_INDEX}, {"step": pick_step, "index": HOVER_HOLD_INDEX}]
    return waypoints[:i + 1] + [hover, hold] + waypoints[i + 1:], labels[:i + 1] + new_labels + labels[i + 1:]


def apply_along_place(waypoints: list, labels: list, pick_step: str, place_step: str, pouch_quat, along_m: float,
                      side: str = "right"):
    """Move the place step by the grasp's shift along the pouch, turned with the hand from the pick to the place."""
    key = f"{side}_eef"
    pick, place = (quat.to_rotation(waypoints[_index_of(labels, s, 2)][key][3:7]) for s in (pick_step, place_step))
    move = (place * pick.inv() * quat.to_rotation(pouch_quat)).apply([0.0, along_m, 0.0])
    out = [{**wp, key: np.r_[np.asarray(wp[key][:3], float) + move, np.asarray(wp[key][3:7], float)]}
           if lab["step"] == place_step else wp for wp, lab in zip(waypoints, labels)]
    return out, labels


def plan_motion(obs, flow, initial_poses, env_id, pose_offsets, choice: MotionChoice,
                object_key: str | None, side: str = "right"):
    """(waypoints, labels, plan_obs) of a flow under a motion choice; the runner and the offline preview share it."""
    from openarm_agent.runtime.trace import flow_waypoints

    plan_obs = obs if object_key is None else planning_obs(obs, object_key, choice.yaw_coupling, choice.yaw_offset_deg,
                                                           choice.along_m, choice.lean)
    waypoints, labels = flow_waypoints(plan_obs, flow, initial_poses, env_id, effective_offsets(pose_offsets, choice))
    waypoints, labels = apply_approach_path(waypoints, labels, flow[0], choice.approach_path, side=side)
    if choice.pick_hover:
        waypoints, labels = apply_pick_hover(waypoints, labels, flow[0], side=side)
    if choice.pinch_dwell:
        waypoints, labels = apply_pinch_dwell(waypoints, labels, flow[0], side=side)
    if choice.place_carry and len(flow) > 1:
        waypoints, labels = apply_place_carry(waypoints, labels, flow[1], side=side)
    if choice.along_m and len(flow) > 1:
        row = getattr(obs["scene_obs"][object_key], "torch", obs["scene_obs"][object_key])  # its real yaw, no offset
        waypoints, labels = apply_along_place(waypoints, labels, flow[0], flow[1], row[0].cpu().numpy()[3:7],
                                              choice.along_m, side=side)
    return waypoints, labels, plan_obs
