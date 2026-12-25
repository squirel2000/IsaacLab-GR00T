import tempfile
import unittest
from pathlib import Path

import numpy as np

from hdmi_env.config.load import load
from hdmi_env.physics.curve import curve_error, load_curve
from hdmi_env.tests.test_latch import path

PIPE = Path(__file__).parents[1] / "config/curves/pipe_hdmi.csv"


class CurveTest(unittest.TestCase):
    def file(self, text):
        f = Path(self.enterContext(tempfile.TemporaryDirectory())) / "curve.csv"
        f.write_text(text)
        return f

    def test_the_springs_follow_an_imported_curve_both_ways(self):
        c = load("connector")
        new = load_curve(self.file("# a note\ndepth_mm,in_n,out_n\n0,0,0\n1,6,3\n3,20,12\n6.8,15,5\n"), 6.8)
        inward = np.arange(0, 6.801, 0.01)
        f = path(c | new, [*inward, *inward[::-1]])
        self.assertLess(curve_error(inward[20:], f[20:len(inward)], new, 6.8), 0.05)
        out = f[len(inward):][::-1]
        self.assertAlmostEqual(out.min(), -12.0, delta=0.1)
        self.assertAlmostEqual(np.interp(1.0, inward, out), -3.0, delta=0.1)

    def test_give_of_the_arm_is_taken_out(self):
        new = load_curve(self.file("depth_mm,in_n\n0,0\n2,20\n7.8,20\n"), 6.8, give=20.0)
        np.testing.assert_allclose(np.array(new["force_shape_depth"]) * 6.8, (0, 1.0, 6.8))

    def test_published_curve(self):
        new = load_curve(PIPE, 6.8, stretch=True)
        self.assertAlmostEqual(new["insert_peak"], 24.3, delta=0.2)
        with self.assertRaises(ValueError):
            load_curve(PIPE, 6.8)  # its real depth is unknown, so it needs stretch

    def test_bad_files(self):
        for text in ("0,0\n3,5\n2,6\n6.8,5\n", "0,0\n3,-5\n6.8,5\n", "0,0\n3,5\n"):
            with self.subTest(text), self.assertRaises(ValueError):
                load_curve(self.file("depth_mm,in_n\n" + text), 6.8)


if __name__ == "__main__":
    unittest.main()
