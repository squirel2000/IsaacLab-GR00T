"""A2 stress conditions. Pure numpy so it can be unit-tested without Isaac Sim."""
from __future__ import annotations

import copy
import math
from collections import deque

import numpy as np

CONDITIONS: dict[str, dict] = {
    "C0": {},
    "C1": {"occlude_box": (0.35, 0.80, 0.30, 0.70)},          # y0, y1, x0, x1 (fractions)
    "C2": {"extra_xyz": [0.004, 0.004, 0.0], "extra_euler": [0.0, 0.0, math.radians(5)]},
    "C3": {"clearance": "min"},
    "C4": {"downscale": 2, "latency_steps": 1},
}

# UniVTAC tasks expose no clearance/tolerance parameter (checked in envs/insert_*.py at d541e55).
_UNSUPPORTED = {"C3": "UniVTAC assets have no clearance parameter; requires new hole/peg assets"}


def condition_support(condition: str, task: str) -> tuple[bool, str]:
    if condition not in CONDITIONS:
        raise KeyError(condition)
    if condition in _UNSUPPORTED:
        return False, _UNSUPPORTED[condition]
    return True, ""


def occlude(img: np.ndarray, box: tuple[float, float, float, float]) -> np.ndarray:
    h, w = img.shape[:2]
    y0, y1, x0, x1 = box
    out = img.copy()
    out[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = 0
    return out


def degrade(img: np.ndarray, factor: int) -> np.ndarray:
    small = img[::factor, ::factor]
    big = np.repeat(np.repeat(small, factor, axis=0), factor, axis=1)
    return big[: img.shape[0], : img.shape[1]]


class LatencyBuffer:
    def __init__(self, steps: int):
        self.steps = steps
        self._q: deque = deque()

    def push(self, x):
        self._q.append(x)
        if len(self._q) > self.steps + 1:
            self._q.popleft()
        return self._q[0]

    def reset(self) -> None:
        self._q.clear()


def _widen(axes: list, extra: list[float]) -> list:
    out = copy.deepcopy(list(axes))
    for i, e in enumerate(extra):
        if isinstance(out[i], (list, tuple, np.ndarray)):
            out[i] = [round(out[i][0] - e, 12), round(out[i][1] + e, 12)]
        else:
            out[i] = round(out[i] + e, 12)
    return out


def widen_noise(vec: list, euler: list, extra_xyz: list[float], extra_euler: list[float]):
    return _widen(vec, extra_xyz), _widen(euler, extra_euler)


def install_reset_scoped_noise(base_cls, task_cls, extra_xyz: list[float], extra_euler: list[float]) -> None:
    """Widen create_noise ranges only while task_cls._reset_actors runs (object placement),
    leaving scripted-motion noise (e.g. pre_move) untouched."""
    original_noise = base_cls.create_noise
    original_reset = task_cls._reset_actors
    state = {"active": False}

    def create_noise(self, vec=(0.0, 0.0, 0.0), euler=(0.0, 0.0, 0.0)):
        vec, euler = list(vec), list(euler)
        if state["active"]:
            vec, euler = widen_noise(vec, euler, extra_xyz, extra_euler)
            print(f"[TactileBot] C2 widened placement noise vec={vec} euler={euler}", flush=True)
        return original_noise(self, vec, euler)

    def _reset_actors(self, *args, **kwargs):
        state["active"] = True
        try:
            return original_reset(self, *args, **kwargs)
        finally:
            state["active"] = False

    base_cls.create_noise = create_noise
    task_cls._reset_actors = _reset_actors
