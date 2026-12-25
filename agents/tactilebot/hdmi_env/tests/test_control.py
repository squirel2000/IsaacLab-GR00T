import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_env.config.load import load
from hdmi_env.control.compliance import Admittance, guard
from hdmi_env.env.labels import Labeler, smooth

DT = 0.002


class Slider:
    """An arm whose joints are x, y, z of the hand."""

    def tcp(self, q):
        t = np.eye(4)
        t[:3, 3] = q[:3]
        return t

    def solve(self, goal, q):
        return np.r_[goal[:3, 3], q[3:]]


def at(x, y, z):
    t = np.eye(4)
    t[:3, 3] = x, y, z
    return t


class GuardTest(unittest.TestCase):
    def test_stops_only_the_part_that_presses_deeper(self):
        out = guard(at(0.001, 0, -0.001), at(0, 0, 0), (0, 0, 40.0), 36.0)
        np.testing.assert_allclose(out[:3, 3], (0.001, 0, 0))
        np.testing.assert_allclose(guard(at(0, 0, 0.001), at(0, 0, 0), (0, 0, 40.0), 36.0)[:3, 3], (0, 0, 0.001))
        np.testing.assert_allclose(guard(at(0, 0, -0.001), at(0, 0, 0), (0, 0, 35.0), 36.0)[:3, 3], (0, 0, -0.001))

    def test_limit_counts_along_a_slanted_socket(self):
        """40 N along a socket tilted by 45 deg is only 28 N on each base axis: a check per base axis would let it pass."""
        frame = Rotation.from_euler("y", 45, degrees=True).as_matrix()
        push = frame @ (0, 0, 40.0)
        self.assertLess(np.abs(push).max(), 36.0)
        step = at(*(frame @ (0.0005, 0, -0.001)))
        np.testing.assert_allclose(guard(step, at(0, 0, 0), push, 36.0)[:3, 3], step[:3, 3])
        np.testing.assert_allclose(guard(step, at(0, 0, 0), frame.T @ push, 36.0, frame)[:3, 3], frame @ (0.0005, 0, 0), atol=1e-12)


class AdmittanceTest(unittest.TestCase):
    def run_against(self, wall, stiffness, want, damping=None, seconds=3.0, frame=np.eye(3)):
        """Position following arm (first order, 15 ms, as our simulated drive) against springs of `wall` N/m per socket axis; the force is felt 5 ms late."""
        spec, delay = load_spec() | ({"damping": damping} if damping else {}), load("measured")["delay"]
        c = Admittance(Slider(), spec, DT, frame)
        c.start(np.zeros(7))
        hand, seen, forces = np.zeros(3), [np.zeros(3)] * (round(delay / DT) + 1), []
        for _ in range(round(seconds / DT)):
            q = c(at(0, 0, 0), stiffness, np.array(want, float), np.r_[frame @ seen[0], 0, 0, 0], None)
            hand = hand + (q[:3] - hand) * DT / 0.015
            force = -np.asarray(wall) * (frame.T @ hand)
            seen = seen[1:] + [force]
            forces.append(force)
        return np.array(forces), frame.T @ hand

    def test_reaches_the_wanted_force_and_stays_calm(self):
        for name, phase in load("control")["phases"].items():
            with self.subTest(name):
                f, _ = self.run_against((0, 0, 40e3), phase["stiffness"], (0, 0, 10.0))  # a rigid wall: only the arm gives way, 40 N/mm
                k = phase["stiffness"][1]
                self.assertAlmostEqual(f[-1, 2], 10.0 * 40e3 / (40e3 + k), delta=0.1)
                self.assertLess(np.ptp(f[-250:, 2]), 0.05)

    def test_sideways_against_a_wall(self):
        f, _ = self.run_against((40e3, 0, 0), (500, 2000), (10.0, 0, 0))
        self.assertLess(np.ptp(f[-250:, 0]), 0.05)

    def test_too_little_damping_shakes(self):
        """The reason for the damping: with what the 5 ms force delay alone would need, the lag of the arm makes the loop unstable."""
        f, _ = self.run_against((0, 0, 40e3), (500, 2000), (0, 0, 10.0), damping=[160, 160], seconds=1.0)
        self.assertGreater(np.ptp(f[-100:, 2]), 20.0)

    def test_gives_way_sideways_like_the_set_spring(self):
        """Pushed 5 N sideways, a 500 N/m hand moves 10 mm."""
        c = Admittance(Slider(), load_spec(), DT)
        c.start(np.zeros(7))
        for _ in range(12000):
            q = c(at(0, 0, 0), (500, 2000), np.zeros(3), np.array([5.0, 0, 0, 0, 0, 0]), None)
        self.assertAlmostEqual(q[0], 0.010, delta=1e-4)

    def test_new_rules_do_not_move_the_hand(self):
        c = Admittance(Slider(), load_spec(), DT)
        c.start(np.zeros(7))
        for _ in range(500):
            q = c(at(0, 0, 0), (500, 2000), np.zeros(3), np.array([5.0, 0, 3.0, 0, 0, 0]), None)
        goal = c.anchor(at(0, 0, 0))
        np.testing.assert_allclose(c(goal, (2000, 2000), np.zeros(3), np.zeros(6), None), q, atol=1e-12)


def load_spec():
    return load("control")


class LabelTest(unittest.TestCase):
    def feed(self, labeler, path):
        """path = [(seconds, depth from, to, lateral from, to, blocked)]"""
        out, t = [], 0.0
        for seconds, d0, d1, l0, l1, blocked in path:
            n = round(seconds / 0.02)
            for i in range(n):
                a = (i + 1) / n
                t += 0.02
                out.append(labeler(t, d0 + a * (d1 - d0), l0 + a * (l1 - l0), blocked))
        names = smooth([n for n, _ in out])
        return [n for i, n in enumerate(names) if i == 0 or n != names[i - 1]], [w for _, w in out]

    def test_a_recovery_is_told_and_only_the_bad_part_is_masked(self):
        """Pressing beside the hole, back off, over to the hole, in."""
        names, wrong = self.feed(Labeler(6.8, wrong=True), [(0.4, 0, 0, 1.5, 1.5, 8), (0.3, 0, -3, 1.5, 1.5, 0), (0.5, -3, -3, 1.5, 0.05, 0),
                                                           (0.4, -3, 0.4, 0.05, 0.05, 0), (0.6, 0.4, 6.7, 0.05, 0.05, 0), (0.5, 6.7, 6.7, 0.05, 0.05, 0)])
        self.assertEqual(names, ["stuck", "withdraw", "correct", "retry", "insert", "seated"])
        self.assertTrue(all(wrong[:20]))
        self.assertFalse(any(wrong[40:]))

    def test_relaxing_gels_are_no_correction(self):
        _, wrong = self.feed(Labeler(6.8, wrong=True), [(0.2, 0, 0, 1.5, 1.5, 8), (0.1, 0, -0.2, 1.5, 1.45, 0), (0.3, -0.2, -0.2, 1.45, 1.45, 0)])
        self.assertTrue(all(wrong))

    def test_smooth(self):
        self.assertEqual(smooth(list("aaaaabbccccc"), 3), list("aaaaaaaccccc"))


if __name__ == "__main__":
    unittest.main()
