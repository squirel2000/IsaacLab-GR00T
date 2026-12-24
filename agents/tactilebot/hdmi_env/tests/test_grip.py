import unittest

import warp as wp

from hdmi_env.physics.grip import GripCfg, hold, needed_friction

wp.config.quiet = True


class GripTest(unittest.TestCase):
    def test_slip_starts_where_friction_says(self):
        self.assertAlmostEqual(needed_friction(34, 20), 0.85)
        self.assertTrue(hold(GripCfg(friction=0.80))["slipped"])
        self.assertFalse(hold(GripCfg(friction=0.90))["slipped"])

    def test_a_held_plug_does_not_creep(self):
        r = hold(GripCfg())
        self.assertLessEqual(abs(r["creep_mm_10s"]), 0.05)
        self.assertLessEqual(abs(r["shift_mm"]), 0.05)


if __name__ == "__main__":
    unittest.main()
