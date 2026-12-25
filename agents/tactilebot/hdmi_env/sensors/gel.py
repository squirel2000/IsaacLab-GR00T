"""The soft gel as an elastic layer glued to its back plate: pressure and surface movement from the shape and the force on it.

Exact linear response per wavelength (FFT). Units: mm, N, MPa. Axes: u (rows), v (columns), height into the gel.
"""
from dataclasses import dataclass

import numpy as np
import torch
from scipy.linalg import expm

CELL = 0.1  # mm
PADDED = (448, 384)  # cells; free room around the gel so that opposite edges do not see each other


@dataclass
class Skin:
    """State of the gel surface on the cell grid."""
    pressure: torch.Tensor
    height: torch.Tensor  # how far the surface is pushed in
    du: torch.Tensor  # sideways movement
    dv: torch.Tensor


def _response(q: float, h: float, g: float, nu: float):
    """Surface answer at wave number q: (height, spread) per pressure and (height, drag) per shear stress along the wave."""
    m, lam = 2 * g * (1 - nu) / (1 - 2 * nu), 2 * g * nu / (1 - 2 * nu)
    if q == 0:
        return h / m, 0.0, 0.0, h / g
    a = lam / m
    step = np.array([[0, -1, 1, 0], [a, 0, 0, g / m], [(m - lam * a) / g, 0, 0, -a], [0, 0, 1, 0]], float)
    t = expm(step * min(q * h, 8.0))  # deeper layers do not matter for short waves
    s = -np.linalg.solve(t[:2, :2], t[:2, 2:]) / (g * q)
    return -s[1, 1], -s[0, 1], s[1, 0], -s[0, 0]


class Gel:
    def __init__(self, size, thickness, shear_modulus, poisson, device="cpu"):
        self.shape, self.device = tuple(int(round(s / CELL)) for s in size), device
        qu = 2 * np.pi * np.fft.fftfreq(PADDED[0], CELL)[:, None]
        qv = 2 * np.pi * np.fft.rfftfreq(PADDED[1], CELL)[None]
        q = np.hypot(qu, qv)
        table = np.r_[0, np.geomspace(q[q > 0].min() * 0.99, q.max() * 1.01, 200)]
        rows = np.array([_response(x, thickness, shear_modulus, poisson) for x in table]).T
        side = np.where(q == 0, thickness / shear_modulus, np.tanh(np.minimum(q * thickness, 50)) / (shear_modulus * np.maximum(q, 1e-9)))
        unit = np.maximum(q, 1e-9)
        put = lambda x: torch.as_tensor(np.broadcast_to(x, q.shape).copy(), dtype=torch.float32, device=device)
        self.sink, self.spread, self.lift, self.drag = (put(np.interp(q, table, r)) for r in rows)
        self.side, self.nu, self.nv = put(side), put(qu / unit), put(qv / unit)
        axis = lambda n: (torch.arange(n, device=device, dtype=torch.float32) + 0.5) * CELL
        self.u, self.v = torch.meshgrid(axis(self.shape[0]), axis(self.shape[1]), indexing="ij")

    def _fft(self, x):
        return torch.fft.rfft2(x, s=PADDED)

    def _back(self, x):
        return torch.fft.irfft2(x, s=PADDED)[: self.shape[0], : self.shape[1]]

    def touch(self, gap: torch.Tensor, force: float, rounds: int = 60, tol: float = 1e-3) -> torch.Tensor:
        """Pressure under a rigid body. gap = height of the body over the flat gel up to a constant, inf where there is none."""
        p = torch.zeros(self.shape, device=self.device)
        under = torch.isfinite(gap)
        if force <= 0 or not under.any():
            return p
        gap = torch.where(under, gap - gap[under].min(), torch.zeros_like(gap))
        near = under & (gap < 3.0)  # deeper than the gel is thick cannot touch
        p[near] = force / (near.sum() * CELL**2)
        way, last, keep = torch.zeros_like(p), 1.0, 0.0
        for _ in range(rounds):  # conjugate gradients with p >= 0 and a fixed total force (Polonsky and Keer 1999)
            c = p > 0
            miss = self._back(self._fft(p) * self.sink) + gap
            miss = miss - miss[c].mean()
            norm = (miss[c] ** 2).sum()
            way = torch.where(c, miss + keep * norm / last * way, 0.0)
            r = self._back(self._fft(way) * self.sink)
            r = r - r[c].mean()
            tau = (miss[c] * way[c]).sum() / (r[c] * way[c]).sum()
            old, last = p, norm
            p = torch.where(near, (p - tau * way).clamp(min=0), 0.0)
            free = near & (p == 0) & (miss < 0)
            keep = 0.0 if free.any() else 1.0
            p = torch.where(free, -tau * miss, p)
            p = p * force / (p.sum() * CELL**2)
            if (p - old).abs().sum() * CELL**2 < tol * force:
                break
        return p

    def skin(self, pressure: torch.Tensor, shear=(0.0, 0.0), twist: float = 0.0) -> Skin:
        """Surface movement. shear = force of the body on the gel along u and v [N], twist = its moment about the height axis [N mm]."""
        area, total = CELL**2, pressure.sum() * CELL**2
        su = sv = torch.zeros_like(pressure)
        if total > 0:
            cu, cv = ((pressure * x).sum() * area / total for x in (self.u, self.v))
            ru, rv = self.u - cu, self.v - cv
            turn = twist / ((ru**2 + rv**2) * pressure).sum().clamp(min=1e-9) / area
            su, sv = pressure * (shear[0] / total - turn * rv), pressure * (shear[1] / total + turn * ru)
        p, a, b = self._fft(pressure), self._fft(su), self._fft(sv)
        along, across = a * self.nu + b * self.nv, b * self.nu - a * self.nv
        l, t = 1j * self.spread * p + self.drag * along, self.side * across
        return Skin(pressure, self._back(self.sink * p + 1j * self.lift * along), self._back(l * self.nu - t * self.nv), self._back(l * self.nv + t * self.nu))

    def springs(self, pressure: torch.Tensor, gap: torch.Tensor) -> dict:
        """Stiffness of the gel under this contact: normal, along u and v [N/mm]; tilt about v and u, twist [N mm/rad]."""
        p, area = pressure, CELL**2
        total = p.sum() * area
        mean = lambda x: float((p * x).sum() * area / total)
        ru, rv = self.u - mean(self.u), self.v - mean(self.v)
        low = torch.where(p > 0, gap - gap[torch.isfinite(gap)].min(), 0.0)
        s = self.skin(p)
        move = {k: self.skin(p, shear=x) for k, x in (("u", (1.0, 0.0)), ("v", (0.0, 1.0)))}
        turn = self.skin(p, twist=1.0)
        def tilt(r):
            q = p * r
            q = q / ((q * r).sum() * area)  # moment of 1 N mm
            return 1 / float((p * r * self._back(self._fft(q) * self.sink)).sum() * area / total / mean(r**2))
        return dict(normal=float(total) / mean(s.height + low), u=1 / mean(move["u"].du - s.du), v=1 / mean(move["v"].dv - s.dv),
                    tilt_u=tilt(ru), tilt_v=tilt(rv), twist=mean(ru**2 + rv**2) / mean(ru * (turn.dv - s.dv) - rv * (turn.du - s.du)))
