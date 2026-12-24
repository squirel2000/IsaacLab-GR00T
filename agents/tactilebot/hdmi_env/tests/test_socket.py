"""Uses the GPU when there is one and falls back to the CPU."""
import unittest

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.g0_scene import G0Cfg, run

wp.config.quiet = True


class SocketTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.full = self.c["insertion_depth"] - G0Cfg().stop_short_mm - 0.05

    def test_aligned_insertion_matches_the_set_peaks(self):
        r = run(self.c, G0Cfg())
        self.assertAlmostEqual(r["insert_peak"], 34.0, delta=3.4)
        self.assertAlmostEqual(r["unplug_peak"], 12.9, delta=1.29)
        self.assertGreater(r["seated"]["depth"], self.full)
        self.assertLess(abs(r["seated"]["push"]), 3.0)
        self.assertLessEqual(r["penetration_mm"], 0.02)
        self.assertTrue(r["out"])

    def test_offset_inside_the_lead_in_is_guided_and_outside_is_blocked(self):
        near, far = run(self.c, G0Cfg(offset_mm=0.5)), run(self.c, G0Cfg(offset_mm=1.0))
        self.assertGreater(near["seated"]["depth"], self.full)
        self.assertLessEqual(near["penetration_mm"], 0.02)
        self.assertLessEqual(near["seated"]["lateral"], 0.07)
        self.assertLess(far["seated"]["depth"], 0.5)

    def test_tilted_and_offset_plug_does_not_catch_on_the_lead_in(self):
        r = run(self.c, G0Cfg(offset_mm=0.5, tilt_deg=1.0))
        self.assertGreater(r["seated"]["depth"], self.full)
        self.assertLessEqual(r["penetration_mm"], 0.02)
        self.assertLess(r["insert_peak"], 60.0)

    def test_upside_down_plug_is_blocked_at_the_mouth(self):
        self.assertLess(run(self.c, G0Cfg(flipped=True))["seated"]["depth"], 0.5)


if __name__ == "__main__":
    unittest.main()
