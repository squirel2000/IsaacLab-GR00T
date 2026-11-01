"""Tactile representations R2/R3/R4/R1b from the masked taxel forces f[N, 4, 52, 3] (pure torch)."""
import torch


def binary(f: torch.Tensor, thr: float) -> torch.Tensor:
    """R2: per-taxel contact flag from the force magnitude."""
    return (torch.linalg.norm(f, dim=-1) > thr).float().flatten(1)


def raw(f: torch.Tensor) -> torch.Tensor:
    """R3: raw 3-axis taxel array."""
    return f.flatten(1)


def sum_force(f: torch.Tensor) -> torch.Tensor:
    """R1b: per-fingertip resultant force (diagnostic, must agree with the official ContactSensor R1)."""
    return f.sum(dim=2).flatten(1)


def resultant_cop(f: torch.Tensor, xy: torch.Tensor, eps: float = 1e-6) -> torch.Tensor:
    """R4: per-fingertip resultant force (3) + centre of pressure (2); CoP is 0 without contact."""
    total = f.sum(dim=2)                                                         # [N,4,3]
    w = torch.linalg.norm(f, dim=-1)                                             # [N,4,T] weights
    denom = w.sum(dim=2, keepdim=True)                                           # [N,4,1]
    cop = (w.unsqueeze(-1) * xy.unsqueeze(0)).sum(dim=2) / (denom + eps)         # [N,4,2]
    cop = torch.where(denom > eps, cop, torch.zeros_like(cop))
    return torch.cat([total, cop], dim=-1).flatten(1)
