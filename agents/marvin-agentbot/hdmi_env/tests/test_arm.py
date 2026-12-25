import unittest

import numpy as np

from hdmi_env.assets.build import robot_usd
from hdmi_env.config.load import load
from hdmi_env.env import linkage
from hdmi_env.env.arm import Arm


class ArmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = load("robot")
        cls.arm = Arm(robot_usd(cls.r), cls.r["side"])
        cls.q = np.array(cls.r["start_joints"])

    def test_carried_mass(self):
        """Links 1-7 are 11.25 kg, the gripper with camera and fingers 1.02 kg."""
        links = [b for b in self.arm.carried if b.startswith("tianji_left_link")]
        total = lambda names: sum(self.arm._mass[b][0] for b in names)
        self.assertAlmostEqual(total(links), 11.246, places=2)
        self.assertAlmostEqual(total(self.arm.carried) - total(links), 1.02, delta=0.02)
        self.assertFalse([b for b in self.arm.carried if "right" in b or "link0" in b])

    def test_jacobian_is_the_derivative_of_the_pose(self):
        J, h = self.arm.jacobian(self.q), 1e-6
        for i in range(7):
            d = np.eye(7)[i] * h
            a, b = self.arm.tcp(self.q - d), self.arm.tcp(self.q + d)
            np.testing.assert_allclose((b - a)[:3, 3] / (2 * h), J[:3, i], atol=1e-6)
            W = (b - a)[:3, :3] / (2 * h) @ self.arm.tcp(self.q)[:3, :3].T
            np.testing.assert_allclose([W[2, 1], W[0, 2], W[1, 0]], J[3:, i], atol=1e-6)

    def test_gravity_is_the_derivative_of_the_height(self):
        def energy(q):
            return sum(m * 9.81 * (self.arm.frame(b, q, 0.01) @ np.r_[c, 1])[2] for b, (m, c) in self.arm._mass.items()
                       if b in self.arm.carried)
        h, g = 1e-5, self.arm.torque(self.q, 0.01)
        for i in range(7):
            d = np.eye(7)[i] * h
            self.assertAlmostEqual((energy(self.q + d) - energy(self.q - d)) / (2 * h), g[i], places=4)

    def test_inertia_is_symmetric_and_positive(self):
        still = self.arm.torque(self.q)
        m = np.array([self.arm.torque(self.q, qdd=e, armature=0.1) - still for e in np.eye(7)])
        np.testing.assert_allclose(m, m.T, atol=1e-9)
        self.assertTrue((np.linalg.eigvalsh(m) >= 0.1 - 1e-9).all())

    def test_inverse_kinematics(self):
        goal = self.arm.tcp(self.q)
        goal[:3, 3] += (0.02, -0.02, -0.04)
        q = self.arm.solve(goal, self.q)
        np.testing.assert_allclose(self.arm.tcp(q), goal, atol=1e-5)
        with self.assertRaises(ValueError):
            goal[0, 3] += 2.0
            self.arm.solve(goal, self.q)

    def test_linkage(self):
        self.assertAlmostEqual(float(linkage.motor(0.0)), 0.0, places=6)
        self.assertAlmostEqual(np.degrees(float(linkage.motor(self.r["finger_stroke"]))), -66.7, delta=0.5)
        self.assertEqual(linkage.joints("left", 0.0)["left_gripper_link_joint1"], 0.0)


if __name__ == "__main__":
    unittest.main()
