import unittest

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.latch import Latch, latch_force, make_latch

wp.config.quiet = True


@wp.kernel
def _path(latch: Latch, depth: wp.array(dtype=wp.float32), out: wp.array(dtype=wp.float32)):
    held, last = float(0.0), float(0.0)
    for i in range(depth.shape[0]):
        held = latch_force(latch, depth[i], depth[i] - last, held)
        last = depth[i]
        out[i] = held


def path(c, mm):
    d, out = wp.array([v * 1e-3 for v in mm], dtype=wp.float32, device="cpu"), wp.zeros(len(mm), device="cpu")
    wp.launch(_path, 1, [make_latch(c, "cpu"), d], [out], device="cpu")
    return out.numpy()


class LatchTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.new = {**self.c, "connector_state": 1.0}
        self.inward = [i * 0.01 for i in range(681)]

    def test_peaks_and_direction(self):
        f = path(self.new, self.inward + self.inward[::-1])
        self.assertAlmostEqual(f.max(), 34.0, places=1)
        self.assertAlmostEqual(f.min(), -12.9, places=1)
        self.assertAlmostEqual(f[-1], 0.0, places=3)

    def test_worn_connector_scales_both_peaks(self):
        f = path({**self.c, "connector_state": 0.45}, self.inward + self.inward[::-1])
        self.assertAlmostEqual(f.max(), 15.3, places=1)
        self.assertAlmostEqual(f.min(), -5.8, places=1)

    def test_seated_plug_holds_without_a_push(self):
        f = path(self.c, self.inward + [6.79, 6.78, 6.77, 6.77, 6.77])
        self.assertEqual(f[-1], f[-3])
        self.assertLess(abs(f[-1]), 34 * 0.7)


if __name__ == "__main__":
    unittest.main()
