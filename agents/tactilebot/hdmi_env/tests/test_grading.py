import unittest
from dataclasses import replace

from hdmi_env.config.load import load
from hdmi_env.env.grading import PlugState, inserted, slipped, unplugged

FULL = 6.8
GOOD = PlugState(t=0, depth=6.79, lateral=0.05, tilt=0.3, push=1.0, in_hand=True, shift=0.02, turn=0.1)
BAD = {"not seated": dict(depth=5.79), "half way": dict(depth=3.4), "tilted": dict(tilt=1.1), "off centre": dict(lateral=0.11),
       "still pushed": dict(push=3.0), "slipped": dict(shift=-0.31), "turned": dict(turn=1.1), "dropped": dict(in_hand=False),
       "pulled out": dict(depth=-6.0)}


def hold(state, seconds=2.0, dt=0.1):
    return [replace(state, t=i * dt) for i in range(round(seconds / dt) + 1)]


class GradingTest(unittest.TestCase):
    def setUp(self):
        self.lim = load("success")

    def test_seated(self):
        self.assertTrue(inserted(hold(GOOD), self.lim, FULL))
        self.assertTrue(inserted(hold(replace(GOOD, depth=5.81)), self.lim, FULL))

    def test_known_failures(self):
        for name, change in BAD.items():
            with self.subTest(name):
                self.assertFalse(inserted(hold(replace(GOOD, **change)), self.lim, FULL))

    def test_hold_must_be_unbroken(self):
        trace = hold(GOOD, 3.0)
        trace[15] = replace(trace[15], depth=5.0)
        self.assertFalse(inserted(trace[:31], self.lim, FULL))
        self.assertFalse(inserted(hold(GOOD, 1.9), self.lim, FULL))

    def test_force_limit_counts_for_the_whole_insertion(self):
        trace = [replace(GOOD, t=-1, depth=2.7, push=44.2)] + hold(GOOD)
        self.assertFalse(inserted(trace, self.lim, FULL))

    def test_unplugged(self):
        out = replace(GOOD, depth=-5.0)
        self.assertTrue(unplugged(out, self.lim))
        for change in (dict(depth=-4.9), dict(in_hand=False), dict(shift=0.31)):
            self.assertFalse(unplugged(replace(out, **change), self.lim))
        self.assertFalse(slipped(replace(GOOD, shift=0.3), self.lim))


if __name__ == "__main__":
    unittest.main()
