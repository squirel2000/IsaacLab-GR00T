"""Offline reach check of a Packing flow (CPU): waypoints -> collector actions -> Pink IK replay (verify/ik_replay.py).

For one layout (pouch and plate poses, start joints, DR pose offsets) it builds exactly the actions the task runner
sends (flow_waypoints -> TrajectoryPlayer interpolation -> adjust_action_coord) and replays them through the CPU IK.
Reports per flow step whether a right-arm joint reached its limit and how far the EEF stayed from each commanded
waypoint. Validated against the M2.1 simulator traces before use (validate.py next to the M2.2 run folder).

Design knobs (runtime/motion_variants.MotionChoice), applied without touching gr00t_script: approach path, grasp yaw
(k * pouch yaw + offset, rotated about the pouch's vertical axis through its centroid so the pinch point stays on the
pouch) and pinch dwell. ``preview`` replays one choice; ``select_motion`` previews candidates in order of distance from
the nominal grasp and returns the first that passes ``FEASIBLE`` (the task runner's --motion_select). A candidate that
only comes down too close to the tray wall is tried again with the grasp moved along the pouch (``ALONG_M``).
"""

from __future__ import annotations

import types
from dataclasses import replace

import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent.runtime import quat
from openarm_agent.runtime.action_coord import adjust_action_coord
from openarm_agent.runtime.motion_variants import MotionChoice, plan_motion, player_config
from openarm_agent.runtime.robo_api import TRAJECTORY_PLAYER_CONFIG, PacedTrajectoryPlayer
from openarm_agent.runtime.trace import collector_initial_poses, flow_waypoints
from openarm_agent.verify.ik_replay import ArmIK
from openarm_agent.verify.pad_clearance import PAD_CLEAR_MIN_MM, TRAY_GAP_MIN_MM, pad_clearance_mm, tray_gap_mm

ENV_ID = "Isaac-Packing-Scene-0-OpenArm-DexHand-v0"
O6_KEYS = ["index_mcp_pitch", "middle_mcp_pitch", "ring_mcp_pitch", "pinky_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw"]
HAND_JOINT_NAMES = [f"L_{k}" for k in O6_KEYS] + [f"R_{k}" for k in O6_KEYS]
REACH_FAIL_MM = 10.0
RIGHT = slice(7, 14)


class _Row:
    def __init__(self, a):
        self.a = np.asarray(a, float)

    def __getitem__(self, i):
        return _Row(self.a[i])

    def cpu(self):
        return self

    def numpy(self):
        return self.a.copy()


def _fake_env():
    term = types.SimpleNamespace(cfg=types.SimpleNamespace(hand_joint_names=HAND_JOINT_NAMES))
    return types.SimpleNamespace(action_manager=types.SimpleNamespace(_terms={"arm_action_cfg": term}))


def virtual_pouch_quat(pouch_quat, yaw_coupling: float):
    """Pouch orientation with its yaw scaled by k (roll/pitch kept)."""
    r = quat.to_rotation(pouch_quat)
    yaw = r.as_euler("ZYX")[0]
    return quat.from_rotation(Rotation.from_euler("Z", (yaw_coupling - 1.0) * yaw) * r)


def make_obs(pouch_pose, plate_pose, eef: dict, yaw_coupling: float = 1.0):
    pouch = np.asarray(pouch_pose, float).copy()
    if yaw_coupling != 1.0:
        pouch[3:7] = virtual_pouch_quat(pouch[3:7], yaw_coupling)
    robot = {k: _Row([eef[k]]) for k in ("left_eef_pos", "left_eef_quat", "right_eef_pos", "right_eef_quat")}
    return {"robot_obs": robot, "scene_obs": {"target_pouch_pose": _Row([pouch]), "plate_pose": _Row([plate_pose])}}


def waypoint_actions(obs, waypoints, choice: MotionChoice | None = None) -> list:
    """Env actions the task runner sends for these waypoints (RoboAPI's player + adjust_action_coord)."""
    config = TRAJECTORY_PLAYER_CONFIG if choice is None else player_config(choice)
    player = PacedTrajectoryPlayer(_fake_env(), initial_obs=obs, **config)
    player.set_waypoints(waypoints)
    player.prepare_playback_trajectory(is_continuation=False)
    return [adjust_action_coord(a) for a in player.playback_trajectory_actions]


def flow_actions(obs, flow, pose_offsets, choice: MotionChoice | None = None, object_key: str = "target_pouch_pose",
                 side: str = "right") -> tuple[list, list, list]:
    """(actions, waypoints, labels) exactly as the task runner plays them (collector motion when choice is None)."""
    if choice is None:
        waypoints, labels = flow_waypoints(obs, flow, collector_initial_poses(obs), ENV_ID, pose_offsets)
    else:
        waypoints, labels, _ = plan_motion(obs, flow, collector_initial_poses(obs), ENV_ID, pose_offsets, choice,
                                           object_key, side)
    return waypoint_actions(obs, waypoints, choice), waypoints, labels


def check(ik: ArmIK, q_start, obs, flow, pose_offsets) -> dict:
    actions, waypoints, labels = flow_actions(obs, flow, pose_offsets)
    q = ik.replay(actions, q_start)
    right_lo, right_hi = ik.lower[RIGHT], ik.upper[RIGHT]
    margin = np.minimum(q[:, RIGHT] - right_lo, right_hi - q[:, RIGHT])
    per_wp = []
    for i, wp in enumerate(waypoints):
        hits = np.flatnonzero(np.linalg.norm(np.asarray(actions)[:, 7:10] - wp["right_eef"][:3], axis=1) < 1e-6)
        if not len(hits):
            continue
        k = int(hits[-1])
        fk = ik.fk(q[k])
        per_wp.append({
            "wp": i, "step": labels[i]["step"], "index": labels[i]["index"], "action_step": k,
            "pos_err_mm": float(np.linalg.norm(fk["right_eef_pos"] - wp["right_eef"][:3]) * 1000),
            "rot_err_deg": quat.angle_deg(fk["right_eef_quat"], wp["right_eef"][3:7]),
            "min_margin_rad": float(margin[: k + 1].min()),
        })
    pick = flow[0]
    pick_rows = [r for r in per_wp if r["step"] == pick]
    target = next((r for r in pick_rows if r["index"] == 2), pick_rows[-1] if pick_rows else None)
    return {
        "reach_fail": bool(target and target["pos_err_mm"] > REACH_FAIL_MM),
        "pick_target_err_mm": target["pos_err_mm"] if target else None,
        "min_right_margin_rad": float(margin.min()),
        "right_joint_at_limit": sorted({f"j{j + 1}" for j in np.flatnonzero((margin <= 1e-3).any(axis=0))}),
        "waypoints": per_wp,
        "steps": len(actions),
    }


# ------------------------------------------------------------------ preview and selection (M2.3b)
# Feasible = the pick and place targets are tracked and right joint1 keeps off its lower limit for the whole flow.
# Thresholds from the M2.1/M2.3a traces: every success tracked its pick within 3.2 mm (offline) with joint1 >= 0.16 rad
# off the limit; both failures were 5.4 mm (pinch too high) and 25.7 mm with joint1 at the limit.
FEASIBLE = {"pick_mm": 3.0, "pick_deg": 3.0, "place_mm": 5.0, "j1_margin_rad": 0.05}
# Candidate grasp yaw offsets in preview order: the nominal grasp first, then the smallest rotation either way.
YAW_OFFSETS_DEG = (0.0, -10.0, 10.0, -20.0, 20.0, -30.0, 30.0)
APPROACHES = ("collector", "translate_first")
# Grasp shifts along the pouch's long side tried when only the tray wall is in the way: up to ALONG_MAX_M [m]. Errors of
# +-15 mm in the pouch plane cost no pick (packing_r9, packing_sata_s4, packing_tie_s4). SATA, 24 picks on Isaac Lab 3.1
# (packing_sata_shift_sweep): the bag turned in the hand by 10 deg at most with a 24 mm shift, 25 deg with 28 mm or a grasp
# turned by 10 deg as well, but 17-107 deg with one turned by 20-30 deg (all 9 picks; the thumb no longer faces the
# two fingers, 8116 lost the bag over the tray). So a turned grasp is shifted only when nothing else keeps ALONG_LOW_MM.
ALONG_STEP_M = 0.004
ALONG_MAX_M = {"sata_cable": 0.028, "m2_qlatch": 0.016, "tie_bag": 0.016}
ALONG_YAW_DEG = 10.0
ALONG_LOW_MM = 2.0


def _target_error(ik: ArmIK, q, actions, waypoints, labels, step: str, side: str) -> tuple[float | None, float | None]:
    """(mm, deg) between the EEF and a flow step's target waypoint at the last action step commanding it."""
    rows = [j for j, label in enumerate(labels) if label["step"] == step and label["index"] == 2]
    if not rows:
        return None, None
    pose = np.asarray(waypoints[rows[0]][f"{side}_eef"], float)
    cols = slice(7, 10) if side == "right" else slice(0, 3)
    hits = np.flatnonzero(np.linalg.norm(np.asarray(actions)[:, cols] - pose[:3], axis=1) < 1e-6)
    if not len(hits):
        return None, None
    fk = ik.fk(q[int(hits[-1])])
    return (float(np.linalg.norm(fk[f"{side}_eef_pos"] - pose[:3]) * 1000),
            float(quat.angle_deg(fk[f"{side}_eef_quat"], pose[3:7])))


def preview(ik: ArmIK, q_start, obs, flow, pose_offsets, choice: MotionChoice,
            object_key: str = "target_pouch_pose", side: str = "right", pouch: str | None = None,
            plate_key: str | None = None) -> dict:
    """Replay one motion choice offline; pick/place target error (end of the grasp/release segment) and joint margins.
    With ``pouch`` in pad_clearance.PAD_CLEAR_MIN_MM also the finger-pad side clearance of the pick descent, which
    then gates feasibility (SATA S3); with ``plate_key`` also the gap between the fingertips and the tray wall."""
    actions, waypoints, labels = flow_actions(obs, flow, pose_offsets, choice, object_key, side)
    q = ik.replay(actions, q_start)
    arm = RIGHT if side == "right" else slice(0, 7)
    margin = np.minimum(q[:, arm] - ik.lower[arm], ik.upper[arm] - q[:, arm]).min(axis=0)
    pick_mm, pick_deg = _target_error(ik, q, actions, waypoints, labels, flow[0], side)
    place_mm, place_deg = _target_error(ik, q, actions, waypoints, labels, flow[1], side) if len(flow) > 1 else (None, None)
    out = {
        "choice": choice.as_dict(),
        "pick_mm": pick_mm, "pick_deg": pick_deg, "place_mm": place_mm, "place_deg": place_deg,
        "j1_margin_rad": float(margin[0]),
        "min_margin_rad": [round(float(m), 4) for m in margin],
        "steps": len(actions),
    }
    if pouch in PAD_CLEAR_MIN_MM and side == "right":
        from openarm_agent.perception.pouch import FOOTPRINT_M, HALF_THICKNESS_M

        pose = np.asarray(obs["scene_obs"][object_key][0].cpu().numpy(), float)
        out["pad_clear_mm"] = pad_clearance_mm(q, actions, waypoints, labels, flow[0], pose, FOOTPRINT_M[pouch],
                                               HALF_THICKNESS_M[pouch])
        out["pad_clear_min_mm"] = PAD_CLEAR_MIN_MM[pouch]
    if plate_key is not None and side == "right":
        plate = np.asarray(obs["scene_obs"][plate_key][0].cpu().numpy(), float)
        out["tray_gap_mm"] = tray_gap_mm(q, actions, waypoints, labels, flow[0], plate)
    out["feasible"] = is_feasible(out)
    return out


def is_tracked(p: dict) -> bool:
    """Both targets reached (pick within FEASIBLE pick_mm / pick_deg, place within place_mm)."""
    return (p["pick_mm"] is not None and p["pick_mm"] <= FEASIBLE["pick_mm"] and p["pick_deg"] <= FEASIBLE["pick_deg"]
            and (p["place_mm"] is None or p["place_mm"] <= FEASIBLE["place_mm"]))


def is_feasible(p: dict) -> bool:
    return is_feasible_but_tray(p) and p.get("tray_gap_mm", np.inf) >= TRAY_GAP_MIN_MM


def is_feasible_but_tray(p: dict) -> bool:
    return (is_tracked(p) and p["j1_margin_rad"] >= FEASIBLE["j1_margin_rad"]
            and p.get("pad_clear_mm", np.inf) >= p.get("pad_clear_min_mm", -np.inf))


def candidates(base: MotionChoice, yaw_offsets=YAW_OFFSETS_DEG, approaches=APPROACHES) -> list[MotionChoice]:
    """Base choice first, then each yaw offset (nearest first) with each approach path (the base's path first)."""
    paths = [base.approach_path] + [a for a in approaches if a != base.approach_path]
    out = []
    for dyaw in yaw_offsets:
        for path in paths:
            c = replace(base, approach_path=path, yaw_offset_deg=base.yaw_offset_deg + dyaw)
            if c not in out:
                out.append(c)
    return out


def along_shifts(pouch: str | None) -> list[float]:
    n = round(ALONG_MAX_M.get(pouch, 0.016) / ALONG_STEP_M)
    return [sign * i * ALONG_STEP_M for i in range(1, n + 1) for sign in (-1, 1)]


def select_motion(ik: ArmIK, q_start, obs, flow, pose_offsets, base: MotionChoice,
                  object_key: str = "target_pouch_pose", side: str = "right", yaw_offsets=YAW_OFFSETS_DEG,
                  pouch: str | None = None, plate_key: str | None = None):
    """(choice, previews): the first feasible candidate; one turned by at most ALONG_YAW_DEG that only misses the tray gap
    is tried again with the grasp moved along the pouch, smallest shift first. Else the earliest of those within 1 mm of
    the largest tray gap (under ALONG_LOW_MM: the candidates turned further are shifted too); else the tracked candidate
    off the joint1 limit with the most pad clearance (gated pouches); else the tracked candidate with the most joint1
    margin; else the candidate with the smallest pick + place error. The chosen preview is the last one returned."""
    previews = []

    def feasible(c):
        previews.append(preview(ik, q_start, obs, flow, pose_offsets, c, object_key, side, pouch=pouch, plate_key=plate_key))
        return previews[-1]["feasible"]

    def shifted(c):
        return next((s for a in along_shifts(pouch) if feasible(s := replace(c, along_m=round(c.along_m + a, 4)))), None)

    turned = []
    for c in candidates(base, yaw_offsets):
        if feasible(c):
            return c, previews
        if is_feasible_but_tray(previews[-1]) and c.approach_path == base.approach_path:  # the path keeps the descent
            if abs(c.yaw_offset_deg - base.yaw_offset_deg) > ALONG_YAW_DEG:
                turned.append(c)
            elif (s := shifted(c)) is not None:
                return s, previews
    gap = lambda: max((p["tray_gap_mm"] for p in previews if is_feasible_but_tray(p)), default=np.inf)  # noqa: E731
    for c in turned:
        if gap() < ALONG_LOW_MM and (s := shifted(c)) is not None:
            return s, previews
    near_tray = [p for p in previews if is_feasible_but_tray(p)]
    if near_tray:
        best = next(p for p in near_tray if p["tray_gap_mm"] >= gap() - 1.0)
        previews.remove(best)
        previews.append(best)
        return MotionChoice(**best["choice"]), previews
    tracked = [p for p in previews if is_tracked(p)]
    off_limit = [p for p in tracked if p["j1_margin_rad"] >= FEASIBLE["j1_margin_rad"] and "pad_clear_mm" in p]
    if off_limit:
        best = max(off_limit, key=lambda p: p["pad_clear_mm"])
    elif tracked:
        best = max(tracked, key=lambda p: p["j1_margin_rad"])
    else:
        best = min(previews, key=lambda p: (p["pick_mm"] is None, (p["pick_mm"] or 0.0) + (p["place_mm"] or 0.0)))
    previews.remove(best)
    previews.append(best)
    return MotionChoice(**best["choice"]), previews
