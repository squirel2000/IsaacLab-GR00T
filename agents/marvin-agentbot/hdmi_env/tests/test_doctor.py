import unittest
from importlib.metadata import PackageNotFoundError

from hdmi_env.tools.doctor import PINS, TELEMETRY, problems


def missing(name):
    raise PackageNotFoundError(name)


class DoctorTest(unittest.TestCase):
    def check(self, installed=PINS.get, free=8000, env={TELEMETRY: "1"}):
        return problems(2000, installed, lambda: (free, "580.0"), env)

    def test_good_machine(self):
        self.assertEqual(self.check(), [])

    def test_each_problem_is_reported(self):
        self.assertEqual(len(self.check(installed=missing)), len(PINS))
        self.assertIn("1999", self.check(free=1999)[0])
        self.assertIn(TELEMETRY, self.check(env={})[0])


if __name__ == "__main__":
    unittest.main()
