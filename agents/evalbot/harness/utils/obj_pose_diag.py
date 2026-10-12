"""Per-step object-pose / subtask diagnostics for the evalbot rollout.

Pour-water's env (`engines/sim/IsaacLab/.../task_scenes/pour_water/pour_water_env_cfg.py`)
exposes two extra observation groups beyond the usual `robot_obs`:

- `obs["scene_obs"]`: a dict of per-object pose terms (`bottle_pose`, `mug_pose`,
  `mug_mat_pose`, `drawer_pose`, `cabinet_pose`, ...), each produced by
  `mdp.get_object_pose` / `mdp.get_frame_pose`
  (`dexhand_bimanual/mdp/observations.py:80`, `cabinet_pour/mdp/observations.py:105`).
  Both return a `(num_envs, 7)` tensor: `[pos_x, pos_y, pos_z, quat_w, quat_x, quat_y,
  quat_z]`, position already expressed relative to `env.scene.env_origins` (i.e. "env
  frame", not world frame).
- `obs["subtask_terms"]`: a dict of per-subtask boolean tensors (`mug_grasped`,
  `mug_placed`, `bottle_grasped`, `pouring`, ...), shape `(num_envs,)`.

Other tasks (can-sorting, G1, ...) either omit these groups entirely or key them
differently, so every lookup here is defensive: a missing group/key, or a scene entity
that doesn't exist (e.g. no `hand_frame` sensor), is swallowed and that column/value is
simply left out -- it must never raise and break the rollout.

The hand-return / bottle-placement thresholds below are duplicated (not imported) from
`pour_water/mdp/terminations.py:task_done` (lines ~31-78), because that module pulls in
`isaaclab`/`carb`/`termcolor` and is only importable inside a running Isaac Sim process.
Keep these two sets of constants in sync by hand if `task_done` ever changes.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

import numpy as np

try:
    import torch
except ImportError:  # pragma: no cover - torch is a hard dependency of this harness
    torch = None


# --- duplicated from pour_water/mdp/terminations.py:task_done (see module docstring) ---
XY_THRESHOLD = 0.1
HEIGHT_THRESHOLD = 0.01
HAND_DIST_THRESHOLD = 0.05
LEFT_HAND_INIT_POSE = (0.15, 0.25, 0.75)
RIGHT_HAND_INIT_POSE = (0.15, -0.25, 0.75)
BOTTLE_PLACE_POSE = (0.25, -0.15, 0.67)

# scene_obs pose terms we know how to record, if present for the current task.
POSE_TERM_NAMES = ("bottle_pose", "mug_pose", "mug_mat_pose")


def _to_numpy(value: Any) -> np.ndarray:
    """Best-effort conversion of a torch tensor / numpy array / python sequence to a
    plain float64 numpy array. Never raises for the inputs this module is expected to
    see; callers wrap this anyway since upstream shapes are not guaranteed."""
    if torch is not None and isinstance(value, torch.Tensor):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float64)


def extract_pose_columns(obs: Mapping[str, Any]) -> dict:
    """Pull the pour-water object-pose terms out of `obs["scene_obs"]`.

    Returns `{"obs.<name>_pose": [x, y, z, qw, qx, qy, qz]}` for whichever of
    `POSE_TERM_NAMES` are actually present (batch index 0 only -- this harness always
    runs a single env). Returns `{}` if `scene_obs` is missing or not dict-like, or if
    none of the known terms are present. A malformed individual term is skipped rather
    than aborting the whole extraction.
    """
    columns: dict = {}
    scene_obs = obs.get("scene_obs") if isinstance(obs, Mapping) else None
    if not isinstance(scene_obs, Mapping):
        return columns

    for name in POSE_TERM_NAMES:
        if name not in scene_obs:
            continue
        try:
            arr = _to_numpy(scene_obs[name])
            row = arr.reshape(-1, arr.shape[-1])[0]
            columns[f"obs.{name}"] = row.tolist()
        except Exception:  # noqa: BLE001 - a bad entry must not break the rollout
            continue
    return columns


def extract_subtask_columns(obs: Mapping[str, Any]) -> dict:
    """Pull every boolean subtask term out of `obs["subtask_terms"]`.

    Returns `{"obs.subtask.<name>": bool}` for every key found (batch index 0). Returns
    `{}` if the group is missing or not dict-like. A term that can't be coerced to a
    scalar bool is skipped.
    """
    columns: dict = {}
    subtask_terms = obs.get("subtask_terms") if isinstance(obs, Mapping) else None
    if not isinstance(subtask_terms, Mapping):
        return columns

    for name, value in subtask_terms.items():
        try:
            arr = _to_numpy(value).reshape(-1)
            columns[f"obs.subtask.{name}"] = bool(arr[0])
        except Exception:  # noqa: BLE001
            continue
    return columns


def get_hand_positions(env: Any) -> Tuple[Optional[list], Optional[list]]:
    """Left/right hand positions, matching exactly how `task_done` computes them:
    `env.scene["hand_frame"].data.target_pos_w[:, i] - env.scene.env_origins`.

    Returns `(left, right)` as plain python float lists (batch index 0), or `(None,
    None)` if `hand_frame` doesn't exist on this task's scene or the lookup otherwise
    fails for any reason.
    """
    try:
        hand_frame = env.scene["hand_frame"]
        env_origins = env.scene.env_origins
        target_pos_w = hand_frame.data.target_pos_w
        left = _to_numpy(target_pos_w[:, 0, :] - env_origins)[0].tolist()
        right = _to_numpy(target_pos_w[:, 1, :] - env_origins)[0].tolist()
        return left, right
    except Exception:  # noqa: BLE001 - missing entity on other tasks must not crash
        return None, None


def extract_hand_position_columns(env: Any) -> dict:
    """`{"obs.hand_pos_left": [...], "obs.hand_pos_right": [...]}` for whichever hand
    positions `get_hand_positions` could resolve; `{}` if neither is available."""
    left, right = get_hand_positions(env)
    columns: dict = {}
    if left is not None:
        columns["obs.hand_pos_left"] = left
    if right is not None:
        columns["obs.hand_pos_right"] = right
    return columns


def extract_step_diag_columns(obs: Mapping[str, Any], env: Any) -> dict:
    """All per-step diagnostic columns available this step: object poses, subtask
    booleans, and hand positions. Keys present depend entirely on what `obs`/`env`
    actually expose for the current task -- for a task with none of this (can-sorting,
    G1, ...) this returns `{}`."""
    columns: dict = {}
    columns.update(extract_pose_columns(obs))
    columns.update(extract_subtask_columns(obs))
    columns.update(extract_hand_position_columns(env))
    return columns


def compute_final_diag(
    mug_placed: Any,
    bottle_pos: Any,
    left_hand: Any,
    right_hand: Any,
    bottle_place_pose: Tuple[float, float, float] = BOTTLE_PLACE_POSE,
    xy_threshold: float = XY_THRESHOLD,
    height_threshold: float = HEIGHT_THRESHOLD,
    hand_dist_threshold: float = HAND_DIST_THRESHOLD,
    left_hand_init_pose: Tuple[float, float, float] = LEFT_HAND_INIT_POSE,
    right_hand_init_pose: Tuple[float, float, float] = RIGHT_HAND_INIT_POSE,
) -> dict:
    """Pure re-implementation of the per-env math in `task_done`
    (`pour_water/mdp/terminations.py`), for a single env (no batch dim).

    Args:
        mug_placed: scalar-ish bool/truthy value (the `subtask_terms["mug_placed"]` term).
        bottle_pos: length-3 array-like, bottle position in env frame.
        left_hand, right_hand: length-3 array-like, hand positions in env frame (as
            returned by `get_hand_positions`).

    Accepts python lists, numpy arrays, or torch tensors for the array-like args.

    Returns a dict with: `mug_placed`, `bottle_xy_dist`, `bottle_height_dist`,
    `bottle_placed`, `left_hand_dist`, `right_hand_dist`, `left_hand_back`,
    `right_hand_back`, `task_done` (the overall AND of all of the above, matching
    `task_done`'s own `done` tensor).
    """
    bottle_pos = _to_numpy(bottle_pos).reshape(-1)
    left_hand = _to_numpy(left_hand).reshape(-1)
    right_hand = _to_numpy(right_hand).reshape(-1)

    place_target = np.asarray(bottle_place_pose, dtype=np.float64)
    pos_diff = bottle_pos - place_target
    xy_dist = float(np.linalg.norm(pos_diff[:2]))
    height_dist = float(np.linalg.norm(pos_diff[2:]))
    bottle_placed = xy_dist < xy_threshold and height_dist < height_threshold

    left_init = np.asarray(left_hand_init_pose, dtype=np.float64)
    right_init = np.asarray(right_hand_init_pose, dtype=np.float64)
    left_dist = float(np.linalg.norm(left_hand - left_init))
    right_dist = float(np.linalg.norm(right_hand - right_init))
    left_hand_back = left_dist < hand_dist_threshold
    right_hand_back = right_dist < hand_dist_threshold

    mug_placed_bool = bool(_to_numpy(mug_placed).reshape(-1)[0]) if not isinstance(mug_placed, bool) else mug_placed

    done = bool(mug_placed_bool and bottle_placed and left_hand_back and right_hand_back)

    return {
        "mug_placed": mug_placed_bool,
        "bottle_xy_dist": xy_dist,
        "bottle_height_dist": height_dist,
        "bottle_placed": bottle_placed,
        "left_hand_dist": left_dist,
        "right_hand_dist": right_dist,
        "left_hand_back": left_hand_back,
        "right_hand_back": right_hand_back,
        "task_done": done,
    }
