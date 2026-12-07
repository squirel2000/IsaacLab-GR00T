"""P4b right-hand rest position: shift away from the bottle, cap the noise toward it, leave the rest unchanged."""

import numpy as np

from openarm_agent.runtime.reset_pose import RIGHT_IDLE_POS, right_idle


def test_shift_and_cap_only_touch_the_right_hand_position():
    idle = np.arange(26, dtype=float) * 0.01
    noisy = idle.copy()
    noisy[RIGHT_IDLE_POS] += [0.049, 0.103, -0.02]  # P4b seeds 6025 (x) and 6050 (y): far toward the bottle
    noisy[0:3] += 0.05
    out = right_idle(noisy, idle, shift=(-0.015, -0.03, 0.015), cap=(0.015, 0.0, None))
    np.testing.assert_allclose(out[RIGHT_IDLE_POS] - idle[RIGHT_IDLE_POS], [0.015, 0.0, -0.005], atol=1e-12)
    np.testing.assert_allclose(np.delete(out, range(7, 10)), np.delete(noisy, range(7, 10)))


def test_draws_away_from_the_bottle_are_only_shifted():
    idle = np.zeros(26)
    noisy = idle.copy()
    noisy[RIGHT_IDLE_POS] = [-0.02, -0.04, 0.01]
    out = right_idle(noisy, idle)
    np.testing.assert_allclose(out[RIGHT_IDLE_POS], [-0.035, -0.07, 0.025], atol=1e-12)
