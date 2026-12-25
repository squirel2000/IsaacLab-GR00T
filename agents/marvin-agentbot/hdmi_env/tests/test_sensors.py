import unittest

import numpy as np

from hdmi_env.config.load import load
from hdmi_env.sensors import view
from hdmi_env.sensors.wrench import WrenchEstimator


class StraightArm:
    """Stands in for the arm: joint torques are the wrench itself plus one spare joint."""

    def torque(self, q, opening, qdd, armature):
        return np.full(7, 2.0)

    def jacobian(self, q):
        return np.eye(6, 7)


def state(wrench):
    return None, np.r_[-np.asarray(wrench, float), 0.0] + 2.0, None


class WrenchTest(unittest.TestCase):
    def setUp(self):
        self.spec = load("measured")
        self.quiet = {**self.spec, "noise": [0.0] * 6}

    def run_all(self, spec, loads, tare=True):
        e = WrenchEstimator(StraightArm(), spec, 0.001)
        if tare:
            e.tare(state([0] * 6))
        return np.array([e(state(w)) for w in loads])

    def test_clean_value_is_the_load(self):
        got = self.run_all(self.spec, [[10, -20, 30, 1, -2, 3]])[0, 0]
        np.testing.assert_allclose(got, [10, -20, 30, 1, -2, 3], atol=1e-9)

    def test_gain_and_hysteresis(self):
        up, down = np.linspace(0, 40, 400), np.linspace(40, 0, 400)
        noisy = self.run_all(self.quiet, [[f, 0, 0, 0, 0, 0] for f in np.r_[up, down]])[:, 1, 0]
        at = lambda part, f: np.interp(f, *(part if part[0][0] < part[0][-1] else (part[0][::-1], part[1][::-1])))
        a, b = at((up, noisy[:400]), 20.0), at((down, noisy[400:]), 20.0)
        self.assertAlmostEqual((a + b) / 2 / 20.0, 1.037, delta=0.002)
        self.assertAlmostEqual(b - a, 1.037 * 0.71 + 2 * 1.037 * 0.5, delta=0.05)  # hysteresis plus 5 ms at 100 N/s

    def test_delay_is_five_milliseconds(self):
        noisy = self.run_all(self.quiet, [[0] * 6] * 10 + [[30, 0, 0, 0, 0, 0]] * 10)[:, 1, 0]
        self.assertEqual(int(np.argmax(noisy > 15)) - 10, 5)

    def test_reading_without_tare_is_off_by_the_measured_drift(self):
        e = WrenchEstimator(StraightArm(), self.quiet, 0.001)
        self.assertAlmostEqual(e(state([0] * 6))[1][2], 6.0)
        e.tare(state([0, 0, 5, 0, 0, 0]))
        self.assertAlmostEqual(e(state([0, 0, 5, 0, 0, 0]))[1][2], 0.0)


class ViewTest(unittest.TestCase):
    k = view.intrinsics(84.0, (640, 480))
    pose = np.array([[1, 0, 0, 0.1], [0, -1, 0, 0.2], [0, 0, -1, 1.0], [0, 0, 0, 1.0]])  # looks straight down

    def test_focal_length(self):
        self.assertAlmostEqual(self.k[0, 0], 355.4, delta=0.1)

    def test_box_and_back_projection(self):
        d = view.box_depth(self.k, self.pose, (640, 480), (0.0, 0.1, 0.0), (0.2, 0.3, 0.4))
        inside = np.isfinite(d)
        self.assertAlmostEqual(d[240, 320], 0.6)
        self.assertAlmostEqual(np.sqrt(inside.sum()), 0.2 / 0.6 * self.k[0, 0], delta=1.0)
        p = view.world_points(np.where(inside, d, 0), self.k, self.pose)[inside]
        self.assertAlmostEqual(p[:, 0].min(), 0.0, delta=0.002)
        self.assertAlmostEqual(p[:, 2].max(), 0.4, places=6)

    def test_visible(self):
        d = np.full((480, 640), 1.0)
        d[:, :320] = 0.5  # something covers the left half
        points = [[0.0, 0.2, 0.0], [0.2, 0.2, 0.0], [2.0, 0.2, 0.0]]  # covered, seen, outside the picture
        self.assertEqual(view.visible(points, d, self.k, self.pose).tolist(), [False, True, False])

    def test_camera_noise(self):
        d = view.camera_depth(np.full((480, 640), 0.05), self.k, "d405", np.random.default_rng(0))
        self.assertEqual(float(d.max()), 0.0)  # nearer than the camera can measure
        d = view.camera_depth(np.full((480, 640), 0.8), self.k, "zed2i", np.random.default_rng(0))
        self.assertTrue(0.001 < d.std() < 0.005 and abs(d.mean() - 0.8) < 0.001)


if __name__ == "__main__":
    unittest.main()
