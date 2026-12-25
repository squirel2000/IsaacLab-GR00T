import unittest

import numpy as np
import torch

from hdmi_env.sensors.gel import Gel
from hdmi_env.sensors.gel_fit import Press, dots, fit, gap
from hdmi_env.sensors.gf220 import Gf220


class GelFitTest(unittest.TestCase):
    def test_finds_an_unknown_gel_in_spite_of_side_forces_and_misplaced_presses(self):
        torch.set_num_threads(1)
        s = Gf220()
        real, presses = Gel(s.size, 2.6, 0.17, 0.48), []
        for shape, radius, force, u, v in (("ball", 6.0, 6.0, 14.9, 9.9), ("ball", 6.0, 12.0, 14.9, 9.9), ("flat", 7.5, 15.0, 14.9, 9.9), ("ball", 6.0, 8.0, 9.0, 6.5)):
            p = Press(shape, radius, force, None, np.array([u, v]))
            p.shift = dots(s, real.skin(real.touch(gap(real, p, (u + 0.2, v - 0.3)), force), (0.1 * force, -0.05 * force)))
            presses.append(p)
        presses[0].shift[2, 3] = np.nan  # a lost dot
        r = fit(s, presses)
        self.assertAlmostEqual(r["shear_modulus"], 0.17, delta=0.17 * 0.05)
        self.assertAlmostEqual(r["poisson"], 0.48, delta=0.01)
        self.assertAlmostEqual(r["thickness"], 2.6, delta=0.15)
        self.assertLess(np.abs(np.array(presses[1].found["side"]) - (1.2, -0.6)).max(), 0.15)
        self.assertGreater(fit(s, presses, side=False)["miss_px"], 5 * r["miss_px"])


if __name__ == "__main__":
    unittest.main()
