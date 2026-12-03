"""P4b: the right hand's rest (idle) position at reset, kept off the bottle.

The collector adds N(0, 3 cm) per axis to the right hand's idle position. Draws toward the bottle (+x forward, +y to
the left) put the fingertips on it during the 30 stabilization steps (p44_reset_sweep.py: 7/150 resets with the
bottle down or leaning; the a9d39203 thumb rest pose was already applied). The fix moves the idle position away
from the bottle and caps the noise toward it; the rest of the draw (other axes, the left hand) is unchanged.
"""

import numpy as np

RIGHT_IDLE_POS = slice(7, 10)  # idle action: [left pos(3), quat(4), right pos(3), quat(4), hand joints]
RIGHT_IDLE_SHIFT = (-0.015, -0.03, 0.015)  # m: back, to the robot's right, up
RIGHT_IDLE_MAX = (0.015, 0.0, None)  # m: largest delta from the nominal idle after the shift (None: no cap)


def right_idle(noisy: np.ndarray, idle: np.ndarray, shift=RIGHT_IDLE_SHIFT, cap=RIGHT_IDLE_MAX) -> np.ndarray:
    """noisy idle action with the right hand's position shifted by `shift` and its delta from `idle` capped."""
    out = np.asarray(noisy, float).copy()
    delta = out[RIGHT_IDLE_POS] - np.asarray(idle, float)[RIGHT_IDLE_POS] + np.asarray(shift, float)
    for i, limit in enumerate(cap or ()):
        if limit is not None:
            delta[i] = min(delta[i], limit)
    out[RIGHT_IDLE_POS] = np.asarray(idle, float)[RIGHT_IDLE_POS] + delta
    return out
