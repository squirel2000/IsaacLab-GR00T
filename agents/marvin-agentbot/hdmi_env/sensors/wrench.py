"""Hand wrench from the joint torques, as on the real arm: torque minus gravity, inertia and tare, then through the Jacobian.

Wrench of the surroundings on the hand at the TCP, base frame: Fx, Fy, Fz [N], Mx, My, Mz [N m].
"""
from collections import deque

import numpy as np


class WrenchEstimator:
    def __init__(self, arm, spec: dict, dt: float, armature: float = 0.0, seed: int = 0):
        self.arm, self.spec = arm, {k: np.array(v) for k, v in spec.items()}
        self.armature, self.rng = armature, np.random.default_rng(seed)
        self.zero, self.drift = np.zeros(7), self.spec["drift"].astype(float)
        self.late = deque(maxlen=int(round(spec["delay"] / dt)) + 1)
        self.stuck = None

    def _residual(self, state, opening):
        q, tau, qdd = state
        return np.asarray(tau) - self.arm.torque(q, opening, qdd, self.armature)

    def tare(self, state, opening=0.0):
        """Call without contact, close to the pose where the force matters. state = angles, torques, accelerations of the 7 joints."""
        self.zero, self.drift, self.stuck = self._residual(state, opening), np.zeros(6), None
        self.late.clear()

    def __call__(self, state, opening=0.0) -> tuple[np.ndarray, np.ndarray]:
        """(estimate without sensor errors, estimate with the measured errors of the real arm)"""
        r = self._residual(state, opening) - self.zero
        clean = -np.linalg.lstsq(self.arm.jacobian(state[0]).T, r, rcond=None)[0]
        self.late.append(clean)
        value, half = self.late[0], self.spec["hysteresis"] / 2
        self.stuck = value if self.stuck is None else np.clip(self.stuck, value - half, value + half)
        noisy = self.spec["gain"] * self.stuck + self.drift + self.rng.normal(0.0, self.spec["noise"])
        return clean, noisy
