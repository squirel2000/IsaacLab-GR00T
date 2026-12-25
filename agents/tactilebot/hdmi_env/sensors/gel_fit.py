"""Find the softness of a real GF220 gel from marker pictures of presses with known force: shear modulus, Poisson's ratio and thickness.

Every press compares all 10 x 7 dots, not their mean. The side force, the twist and the exact place of each press are found along with the
gel, because a side force of 1 N moves the dots as much as 2 N of normal force and would otherwise be taken for a softer gel.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import torch

from hdmi_env.sensors.gel import CELL, Gel

LOW, HIGH = np.array([0.03, 0.30, 1.0]), np.array([1.0, 0.4999, 6.0])  # shear modulus [MPa], Poisson's ratio, thickness [mm]


@dataclass
class Press:
    shape: str  # ball | flat
    radius: float  # mm
    force: float  # N, force gauge
    shift: np.ndarray  # rows x columns x 2, movement of the dots since rest, px of the straightened picture; nan = lost
    place: np.ndarray  # u, v of the middle of the press, mm, as set up
    name: str = ""
    found: dict = field(default_factory=dict)


def gap(gel: Gel, press: Press, place) -> torch.Tensor:
    r = torch.hypot(gel.u - place[0], gel.v - place[1])
    inside = r < press.radius * (0.99 if press.shape == "ball" else 1.0)
    height = press.radius - torch.sqrt((press.radius**2 - r**2).clamp(min=0)) if press.shape == "ball" else torch.zeros_like(r)
    return torch.where(inside, height, torch.inf)


def dots(sensor, skin) -> np.ndarray:
    """Movement of the dots in the straightened picture [px], with the change of view caused by the imprint."""
    rest = torch.as_tensor(sensor.rest_uv, dtype=torch.float32, device=sensor.device)
    fields, eye, seen = torch.stack((skin.height, skin.du, skin.dv)), torch.tensor(sensor.o["mirror_eye"], device=sensor.device), rest
    for _ in range(4):
        height = sensor._at(fields[:1], seen)[0]
        ink = seen + (eye[:2] - seen) * (height / eye[2])[..., None]
        seen = seen + rest + sensor._at(fields[1:], ink).permute(1, 2, 0) - ink
    return ((seen - rest) / sensor.c["straight_scale"]).cpu().numpy().astype(float)


def predict(sensor, gel, press: Press, pressure, side: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Dots for the best side force and twist, and those three numbers (N, N, N mm)."""
    p = pressure
    rest = dots(sensor, gel.skin(p))
    if not side:
        return rest, np.zeros(3)
    ways = np.stack([dots(sensor, gel.skin(p, s, t)) - rest for s, t in (((1.0, 0.0), 0.0), ((0.0, 1.0), 0.0), ((0.0, 0.0), 10.0))], -1)
    ok = np.isfinite(press.shift)
    load = np.linalg.lstsq(ways[ok], (press.shift - rest)[ok], rcond=None)[0]
    return rest + ways @ load, load * (1, 1, 10)


def fit(sensor, presses: list[Press], start=(0.135, 0.47, 3.0), rounds: int = 12, side: bool = True, free=(True, True, True)) -> dict:
    """Gauss-Newton over the gel and the place of every press. free = which of shear modulus, Poisson's ratio and thickness may change."""
    x, places = np.array(start, float), np.array([p.place for p in presses], float)
    steps, use = np.array([0.03 * start[0], -0.01, 0.1]), np.flatnonzero(free)
    make = lambda v: Gel(sensor.size, v[2], v[0], v[1], sensor.device)
    ok = [np.isfinite(p.shift) for p in presses]

    def miss(v, at, move=None):
        """Dots left over per press. move = axis along which the known pressures are pushed by one cell."""
        gel = make(v)
        def one(i):
            p = presses[i]
            pressure = gel.touch(gap(gel, p, at[i]), p.force) if move is None else torch.roll(base[i], 1, move)
            return pressure, (p.shift - predict(sensor, gel, p, pressure, side)[0])[ok[i]]

        pressures, left = zip(*pool.map(one, range(len(presses))))
        if move is None:
            last[:] = pressures
        return left

    cost = lambda r: float(np.concatenate(r) @ np.concatenate(r))
    last, pool = [], ThreadPoolExecutor(len(presses))
    now, damp, base = miss(x, places), 1e-3, list(last)
    for _ in range(rounds):
        cut = np.cumsum([0] + [len(r) for r in now])
        j = np.zeros((cut[-1], len(use) + 2 * len(presses)))
        for k, i in enumerate(use):
            v = x.copy()
            v[i] += steps[i]
            j[:, k] = (np.concatenate(now) - np.concatenate(miss(v, places))) / steps[i]
        for axis in (0, 1):
            moved = miss(x, places, axis)
            for n in range(len(presses)):
                j[cut[n]:cut[n + 1], len(use) + 2 * n + axis] = (now[n] - moved[n]) / CELL
        r, a = np.concatenate(now), j.T @ j
        while damp < 1e3:
            step = np.linalg.solve(a + damp * np.diag(np.diag(a) + 1e-9), j.T @ r)
            v = x.copy()
            v[use] = np.clip(x[use] + step[:len(use)], LOW[use], HIGH[use])
            at = places + step[len(use):].reshape(-1, 2).clip(-1, 1)
            new = miss(v, at)
            if cost(new) < cost(now):
                break
            damp *= 10
        else:
            break
        done = cost(now) - cost(new) < 1e-3 * cost(now)
        x, places, now, damp, base = v, at, new, damp / 10, list(last)
        if done:
            break
    pool.shutdown()
    r = np.concatenate(now)
    spread = np.sqrt(np.diag(np.linalg.pinv(j.T @ j)) * (r @ r) / max(len(r) - j.shape[1] - 3 * len(presses) * side, 1))
    error, gel = np.zeros(3), make(x)
    error[use] = spread[:len(use)]
    for p, q, pressure in zip(presses, places, base):
        shown, load = predict(sensor, gel, p, pressure, side)
        p.found = dict(place=q.tolist(), side=load[:2].tolist(), twist=float(load[2]), miss_px=float(np.sqrt(np.nanmean((p.shift - shown) ** 2))))
    return dict(shear_modulus=float(x[0]), poisson=float(x[1]), thickness=float(x[2]), error=error.tolist(), miss_px=float(np.sqrt((r**2).mean())))
