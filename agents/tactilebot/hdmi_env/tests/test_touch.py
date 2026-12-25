import unittest

import numpy as np
import torch
import warp as wp

from hdmi_env.assets.connector import OVERMOLD, housing
from hdmi_env.config.load import load
from hdmi_env.physics.gel_grip import GelGrip
from hdmi_env.sensors.fingers import Fingers
from hdmi_env.sensors.gel import CELL, PADDED, Gel
from hdmi_env.sensors.gf220 import Gf220
from hdmi_env.sensors.touch import Body

wp.config.quiet = True


def ball(s, u, v, r):
    d = (s.gel.u - u) ** 2 + (s.gel.v - v) ** 2
    return torch.where(d < r * r, r - torch.sqrt((r * r - d).clamp(min=0)), torch.inf)


class GelTest(unittest.TestCase):
    def test_uniform_pressure_gives_the_stiffness_of_a_glued_layer(self):
        g, nu, h = 0.135, 0.47, 3.0
        gel = Gel([n * CELL for n in PADDED], h, g, nu)  # pressed everywhere: no free edge
        height = gel.skin(torch.full(gel.shape, 0.01)).height
        want = 0.01 * h * (1 - 2 * nu) / (2 * g * (1 - nu))
        self.assertLess(float((height - want).abs().max()), 0.001 * want)

    def test_contact_carries_the_force_and_does_not_enter_the_body(self):
        s = Gf220()
        gap = ball(s, 14.9, 9.9, 6.0)
        p = s.gel.touch(gap, 10.0)
        self.assertAlmostEqual(float(p.sum()) * CELL**2, 10.0, places=2)
        reach = s.gel.skin(p).height + torch.where(torch.isfinite(gap), gap, 1e3)
        self.assertLess(float(reach[p > 0].std()), 0.005)
        self.assertGreater(float(reach.min()), float(reach[p > 0].mean()) - 0.02)


class PictureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Gf220()
        cls.rest = cls.s.straight(cls.s.raw(cls.s.press(torch.full(cls.s.gel.shape, torch.inf), 0.0)))

    def test_no_contact(self):
        shift = self.s.track(self.rest)
        self.assertFalse(np.isnan(shift).any())
        self.assertLess(np.abs(shift).max(), 0.6)

    def test_imprint_is_where_the_ball_is(self):
        for u, v in ((6.0, 5.0), (14.9, 9.9), (24.0, 15.0)):
            picture = self.s.straight(self.s.raw(self.s.press(ball(self.s, u, v, 6.0), 5.0)))
            at, _ = self.s.imprint(self.s.relief(picture, self.rest))
            self.assertLess(np.hypot(*(at - (u, v))), 0.5)

    def test_dots_follow_the_side_force(self):
        gap = ball(self.s, 14.9, 9.9, 10.0)
        still = self.s.track(self.s.straight(self.s.raw(self.s.press(gap, 15.0))))
        for shear in ((4.0, 0.0), (0.0, -4.0)):
            moved = self.s.track(self.s.straight(self.s.raw(self.s.press(gap, 15.0, shear))))
            d = np.nanmean(moved - still, (0, 1))
            self.assertGreater(d @ shear / np.linalg.norm(d) / 4.0, 0.98)


class FingersTest(unittest.TestCase):
    def test_both_fingers_see_the_plug_and_the_same_pull(self):
        f, plug, half = Fingers(), Body(*housing()), OVERMOLD[1] / 2
        pose = np.eye(4)
        pose[2, 3] = load("robot")["plug_z"] * 1e3
        a, b = f.read(plug, pose, (-half, half), ((3.0, -20.0, 5.0), (3.0, 20.0, 5.0)))
        for t in (a, b):
            self.assertAlmostEqual(float(t.skin.pressure.sum()) * CELL**2, 20.0, places=1)
            self.assertGreater(float(t.skin.du.mean()), 0)  # to the tip on both fingers
            self.assertEqual(float(t.skin.pressure[:40].sum()), 0.0)  # the housing ends 4.4 mm from the cable edge
        self.assertLess(float(a.skin.dv.mean()) * float(b.skin.dv.mean()), 0)  # across: the fingers face each other


class GelGripTest(unittest.TestCase):
    def test_plug_moves_with_the_gel_and_comes_back(self):
        k = dict(normal=208.0, u=36.7, v=39.2, tilt_u=9370.0, tilt_v=4110.0, twist=2302.0)
        g = GelGrip('type="box" size=".01025 .0055 .015"', 0.0055, k, at=(0.0, 0.0042))
        g.run(20.0, seconds=0.1)
        z = g.body()[2, 3]
        g.run(20.0, (0, 0, -20.0), seconds=0.1)
        g.run(20.0, (0, 0, -20.0), seconds=0.1, ramp=False)
        self.assertAlmostEqual((z - g.body()[2, 3]) * 1e3, 20.0 / 2 / 36.7, delta=0.01)
        np.testing.assert_allclose(g.finger(0)["force"], (0, -20.0, -10.0), atol=0.05)
        g.run(20.0, seconds=0.1)
        g.run(20.0, seconds=0.1, ramp=False)
        self.assertAlmostEqual(g.body()[2, 3] * 1e3, z * 1e3, delta=0.01)


if __name__ == "__main__":
    unittest.main()
