"""Depth -> taxel force (PaXini-like): linear normal force, friction-cone tangential force, quantisation. Pure torch."""
import torch


def normal_force(depth: torch.Tensor, k_n: float, f_n_max: float) -> torch.Tensor:
    return torch.clamp(k_n * depth, min=0.0, max=f_n_max)


def tangential_force(f_n: torch.Tensor, v_t: torch.Tensor, mu: float, c: float, f_t_max: float) -> torch.Tensor:
    """`v_t` is the sensor's sliding velocity relative to the object; the force on the sensor opposes it."""
    speed = torch.linalg.norm(v_t, dim=-1, keepdim=True)
    mag = torch.minimum(mu * f_n.unsqueeze(-1), c * speed)
    mag = torch.clamp(mag, max=f_t_max)
    return -mag * v_t / (speed + 1e-9)


def quantize(x: torch.Tensor, step: float) -> torch.Tensor:
    return torch.round(x / step) * step


def synthesize(depth: torch.Tensor, normals_w: torch.Tensor, v_rel_w: torch.Tensor, force_cfg: dict) -> torch.Tensor:
    """World-frame 3-axis taxel force. `normals_w` are unit OUTWARD normals; only the tangential part of `v_rel_w` is used."""
    f_n = normal_force(depth, force_cfg["k_n"], force_cfg["f_n_max"])
    v_t = v_rel_w - (v_rel_w * normals_w).sum(dim=-1, keepdim=True) * normals_w
    f_t = tangential_force(f_n, v_t, force_cfg["mu"], force_cfg["c"], force_cfg["f_t_max"])
    return quantize(f_n.unsqueeze(-1) * normals_w + f_t, force_cfg["step"])


def distribute(depth: torch.Tensor, normals_w: torch.Tensor, f_net_w: torch.Tensor, force_cfg: dict, eps: float = 1e-9) -> torch.Tensor:
    """Distribute a finger's net contact force (world frame, force ON the finger) over its taxels, weighted by skin depth.

    The resultant over taxels equals ``f_net_w`` (before the PaXini range clip and quantisation); taxels with no skin depth carry
    nothing, and a finger whose patch sees no depth reports zero (contact outside the patch is invisible, like a real patch sensor).
    depth [..., T]; normals_w [..., T, 3] unit outward normals; f_net_w [..., 3]. Returns [..., T, 3].
    """
    w = torch.clamp(depth, min=0.0)
    total = w.sum(dim=-1, keepdim=True)
    share = torch.where(total > eps, w / (total + eps), torch.zeros_like(w))
    f = share.unsqueeze(-1) * f_net_w.unsqueeze(-2)                              # [..., T, 3]
    f_dot_n = (f * normals_w).sum(dim=-1, keepdim=True)                         # negative when pressing into the finger
    f_n = f_dot_n * normals_w
    f_t = f - f_n
    lo = -force_cfg["f_n_max"] if force_cfg.get("allow_tension", False) else 0.0     # diagnostic only: signed normal force
    n_mag = torch.clamp(-f_dot_n, min=lo, max=force_cfg["f_n_max"])           # normal magnitude into the finger
    t_mag = torch.linalg.norm(f_t, dim=-1, keepdim=True)
    f_t = f_t * torch.clamp(force_cfg["f_t_max"] / (t_mag + eps), max=1.0)
    return quantize(-n_mag * normals_w + f_t, force_cfg["step"])


def distribute_masked(depth: torch.Tensor, normals_w: torch.Tensor, f_net_w: torch.Tensor, mask: torch.Tensor, force_cfg: dict) -> torch.Tensor:
    """`distribute` over the kept taxels only: the masked (corner) taxels carry no sensor, so their depth must not absorb force.
    depth [..., T]; normals_w [..., T, 3]; mask [T] bool. Returns [..., kept, 3]."""
    return distribute(depth[..., mask], normals_w[..., mask, :], f_net_w, force_cfg)
