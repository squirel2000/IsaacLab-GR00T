import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

from analysis.wilson_table import build_table, gate_lines, overlaps, wilson


def log_with(k, n, d):
    p = Path(d) / f"{k}_{n}.log"
    lines = [f"Episode {i} finished after 10 steps (Success: {i < k}, Terminated: tensor([False]), "
             f"Truncated: tensor([{i >= k}]))" for i in range(n)]
    p.write_text("\n".join(lines) + "\n")
    return p


class WilsonTest(unittest.TestCase):
    def test_known_interval(self):
        lo, hi = wilson(26, 200)
        self.assertAlmostEqual(lo, 0.0903, places=3)
        self.assertAlmostEqual(hi, 0.1838, places=3)

    def test_zero_successes_has_zero_lower_bound(self):
        lo, hi = wilson(0, 200)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.0188, places=3)

    def test_zero_episodes_is_rejected(self):
        with self.assertRaises(ValueError):
            wilson(0, 0)

    def test_overlap(self):
        self.assertTrue(overlaps((0.1, 0.2), (0.19, 0.3)))
        self.assertFalse(overlaps((0.1, 0.2), (0.21, 0.3)))

    def test_table_and_gate(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [("Isaac-GR00T N1.7", "clean", log_with(26, 200, d)),
                    ("FluxVLA N1.7", "clean", log_with(30, 200, d))]
            md = build_table(rows)
            self.assertIn("| Isaac-GR00T N1.7 | clean | 26/200 | 13.0% |", md)
            self.assertEqual(gate_lines(rows, n_expected=200), ["Gate A (clean): PASS"])

    def test_gate_invalid_when_n_short(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [("Isaac-GR00T N1.7", "clean", log_with(26, 200, d)),
                    ("FluxVLA N1.7", "clean", log_with(8, 40, d))]
            self.assertEqual(
                gate_lines(rows, n_expected=200),
                ["Gate A (clean): INVALID (n=200,40; expected 200)"])


if __name__ == "__main__":
    unittest.main()
