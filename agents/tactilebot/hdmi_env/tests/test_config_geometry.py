import unittest

import numpy as np
from scipy.spatial import ConvexHull

from hdmi_env.config.load import load
from hdmi_env.physics.geometry import PLUG, SOCKET, max_tilt_deg, plug_hulls, profile, socket_floor, socket_walls


def inside(solid, points):
    """True for points deeper than 1e-6 mm inside a convex solid."""
    e = ConvexHull(np.array(solid.points)).equations
    return (np.asarray(points) @ e[:, :3].T + e[:, 3] < -1e-6).all(axis=1)


def in_profile(corners, points):
    """Even-odd test of (x, y) points against a closed polygon."""
    hit = np.zeros(len(points), bool)
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
        if y0 != y1:
            hit ^= ((y0 > points[:, 1]) != (y1 > points[:, 1])) & (
                points[:, 0] < x0 + (points[:, 1] - y0) * (x1 - x0) / (y1 - y0))
    return hit


def distance(corners, points):
    """Distance of (x, y) points to the outline of a closed polygon."""
    a, b = np.array(corners), np.array(corners[1:] + corners[:1])
    s = np.clip(((points[:, None] - a) * (b - a)).sum(-1) / ((b - a) ** 2).sum(-1), 0, 1)
    return np.linalg.norm(points[:, None] - (a + s[..., None] * (b - a)), axis=-1).min(axis=1)


class ConfigTest(unittest.TestCase):
    def test_values(self):
        c = load("connector")
        self.assertEqual((c["insertion_depth"], c["insert_peak"], c["unplug_peak"]), (9.91, 34.0, 12.9))
        self.assertEqual(load("success")["seat_max_gap"], 1.0)


class GeometryTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.walls = socket_walls(self.c)
        rng = np.random.default_rng(0)
        self.xy = rng.uniform((-8.5, -3.8), (8.5, 3.8), (20000, 2))

    def blocked(self, z):
        points = np.column_stack((self.xy, np.full(len(self.xy), z)))
        return np.any([inside(w, points) for w in self.walls], axis=0)

    def test_corners_follow_the_hdmi_drawing(self):
        corner = lambda part: [tuple(round(v, 3) for v in p) for p in profile(self.c, part)[:4]]
        self.assertEqual(corner(SOCKET), [(7.0, 2.275), (7.0, -0.725), (6.025, -1.025), (4.925, -2.275)])
        self.assertEqual(corner(PLUG), [(6.95, 2.225), (6.95, -0.575), (5.825, -0.925), (4.725, -2.225)])

    def test_walls_close_the_hole_without_reaching_into_it(self):
        corners = profile(self.c, SOCKET)
        hole, near = in_profile(corners, self.xy), distance(corners, self.xy) < 1.4
        self.assertFalse((self.blocked(-5.0) & hole).any())
        self.assertTrue(self.blocked(-5.0)[near & ~hole].all())

    def test_lead_in_widens_the_mouth_and_leaves_no_edge(self):
        lead = self.c["lead_in"]
        deep, middle, mouth = (self.blocked(z) for z in (-lead - 0.01, -lead / 2, -0.001))
        self.assertTrue(np.all(deep >= middle) and np.all(middle >= mouth))
        for w in self.walls:
            z = np.array(w.points)[:, 2]
            self.assertAlmostEqual(z.max(), 0.0)
            self.assertLess(z.min(), -self.c["insertion_depth"])
        f = socket_floor(self.c)
        self.assertAlmostEqual(f.pos[2] + f.half[2], -9.91)

    def test_plug_fits_with_clearance_and_only_one_way_up(self):
        hole = profile(self.c, SOCKET)
        for x, y in profile(self.c, PLUG):
            around = np.array([(x + 0.049 * np.cos(a), y + 0.049 * np.sin(a)) for a in np.linspace(0, 6.28, 60)])
            self.assertTrue(in_profile(hole, around).all())
        middle = np.column_stack((self.xy, np.zeros(len(self.xy))))
        for flipped in (False, True):
            plug = np.any([inside(h, middle) for h in plug_hulls(self.c, flipped)], axis=0)
            self.assertEqual(bool((plug & self.blocked(-5.0)).any()), flipped)

    def test_tilt_limit_is_above_what_fits(self):
        self.assertAlmostEqual(max_tilt_deg(self.c, 9.91), 0.578, places=3)
        self.assertLess(max_tilt_deg(self.c, 8.91), load("success")["seat_max_tilt"])


if __name__ == "__main__":
    unittest.main()
