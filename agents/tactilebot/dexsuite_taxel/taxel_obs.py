"""ObsTerm functions: read the four TacmapSensors (skin depth), distribute each fingertip's net contact force over the taxels, express in the robot base frame, mask to 52."""
import numpy as np
import torch

from isaaclab.managers import SceneEntityCfg
from isaaclab.utils.math import quat_apply, quat_apply_inverse

from . import representations as rep
from . import taxel_force as tf
from .env_cfg import load_cfg, sensor_name
from .paths import ASSETS

_CACHE: dict = {}


def _state(env):
    key = id(env)
    if key in _CACHE:
        return _CACHE[key]
    cfg = load_cfg()
    lay = np.load(ASSETS / "taxel_layout.npz")
    mask = torch.tensor(lay["mask"].reshape(-1), dtype=torch.bool, device=env.device)
    normals = torch.tensor(np.stack([lay[f"{f}_normals_out"].reshape(-1, 3) for f in cfg["fingers"]]),
                           dtype=torch.float32, device=env.device)               # [4,64,3] link frame, outward
    # taxel coordinates for the centre of pressure: (distance along the finger, arc around it), from the layout
    xy = [torch.tensor(lay[f"{f}_xy"].reshape(-1, 2), dtype=torch.float32, device=env.device) for f in cfg["fingers"]]
    robot = env.scene["robot"]
    body_ids = [robot.body_names.index(cfg["link_for"][f]) for f in cfg["fingers"]]
    st = dict(cfg=cfg, mask=mask, normals=normals, xy=torch.stack(xy)[:, mask], body_ids=body_ids)
    _CACHE[key] = st
    return st


def taxel_forces_b(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"),
                   object_cfg: SceneEntityCfg = SceneEntityCfg("object")) -> torch.Tensor:
    """Masked taxel forces in the robot base frame, shape [N, 4, 52, 3]."""
    st = _state(env)
    cfg = st["cfg"]
    robot = env.scene[asset_cfg.name]
    out = []
    for fi, finger in enumerate(cfg["fingers"]):
        depth = env.scene.sensors[sensor_name(finger)].data.output["distance_along_normal_m"].view(env.num_envs, -1)
        bi = st["body_ids"][fi]
        q = robot.data.body_link_quat_w[:, bi].unsqueeze(1).expand(-1, depth.shape[1], -1)
        n_w = quat_apply(q, st["normals"][fi].unsqueeze(0).expand(env.num_envs, -1, -1))
        # net contact force on this fingertip from the object (official ContactSensor, same one the reward uses)
        f_net = env.scene.sensors[f"{cfg['link_for'][finger]}_object_s"].data.force_matrix_w.view(env.num_envs, 3)
        f_w = tf.distribute_masked(depth, n_w, f_net, st["mask"], cfg["force"])     # masked corners absorb no force
        root_q = robot.data.root_link_quat_w.unsqueeze(1).expand(-1, f_w.shape[1], -1)
        out.append(quat_apply_inverse(root_q, f_w))
    return torch.stack(out, dim=1)


def obs_binary(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"), object_cfg: SceneEntityCfg = SceneEntityCfg("object")):
    return rep.binary(taxel_forces_b(env, asset_cfg, object_cfg), _state(env)["cfg"]["force"]["binary_threshold"])


def obs_raw(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"), object_cfg: SceneEntityCfg = SceneEntityCfg("object")):
    return rep.raw(taxel_forces_b(env, asset_cfg, object_cfg))


def obs_resultant_cop(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"), object_cfg: SceneEntityCfg = SceneEntityCfg("object")):
    return rep.resultant_cop(taxel_forces_b(env, asset_cfg, object_cfg), _state(env)["xy"])


def obs_sum_force(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"), object_cfg: SceneEntityCfg = SceneEntityCfg("object")):
    return rep.sum_force(taxel_forces_b(env, asset_cfg, object_cfg))


def object_pos_window_b(env, steps: int = 30, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"),
                        object_cfg: SceneEntityCfg = SceneEntityCfg("object")) -> torch.Tensor:
    """Object position in the robot base frame, visible only during the first `steps` policy steps of an episode (zeros afterwards).
    Stateless (uses the episode step counter), so it is reset-safe. Used by the 'LiftHidden' variant so that, after the initial
    glimpse, the object can only be tracked through the hand (proprioception and, depending on the arm, touch)."""
    from isaaclab.utils.math import quat_apply_inverse as _inv
    robot, obj = env.scene[asset_cfg.name], env.scene[object_cfg.name]
    pos = _inv(robot.data.root_quat_w, obj.data.root_pos_w - robot.data.root_pos_w)
    visible = (env.episode_length_buf < steps).unsqueeze(-1).to(pos.dtype)
    return pos * visible
