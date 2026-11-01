import pytest
import stats as S


def R(s, n=100):
    return S.Rate(s, n)


def test_wilson_known_values():
    lo, hi = S.wilson_ci(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert S.wilson_ci(0, 0) == (0.0, 1.0)


def _base(over=None):
    rates = {
        ("insert_hole", "vision_only", "C0"): R(40), ("insert_hole", "univtac", "C0"): R(50),
        ("insert_hole", "vision_only", "C1"): R(20), ("insert_hole", "univtac", "C1"): R(50),
        ("insert_tube", "vision_only", "C0"): R(40), ("insert_tube", "univtac", "C0"): R(45),
        ("insert_tube", "vision_only", "C1"): R(30), ("insert_tube", "univtac", "C1"): R(33),
        ("lift_can", "vision_only", "C0"): R(60), ("lift_can", "univtac", "C0"): R(62),
    }
    rates.update(over or {})
    return rates


def test_gate_continue():
    g = S.gate_a1(_base(), "univtac")
    assert g.decision == "continue", g.reasons


def test_gate_hold_when_c1_gaps_small():
    g = S.gate_a1(_base({("insert_hole", "univtac", "C1"): R(22)}), "univtac")
    assert g.decision == "hold"


def test_gate_uncertain_when_lift_can_differs():
    g = S.gate_a1(_base({("lift_can", "univtac", "C0"): R(80)}), "univtac")
    assert g.decision == "uncertain"


def test_gate_missing_inputs_is_uncertain():
    rates = _base()
    del rates[("lift_can", "univtac", "C0")]
    g = S.gate_a1(rates, "univtac")
    assert g.decision == "uncertain" and any("lift_can" in r for r in g.reasons)


def test_gate_empty_rate_counts_as_missing():
    g = S.gate_a1(_base({("insert_hole", "univtac", "C1"): S.Rate(0, 0)}), "univtac")
    assert g.decision == "uncertain" and any("insert_hole/C1" in r for r in g.reasons)


def test_gate_uncertain_lists_missing_stress_conditions():
    rates = _base({("insert_hole", "univtac", "C1"): R(30)})
    g = S.gate_a1(rates, "univtac")
    assert g.decision == "uncertain"
    assert any("insert_hole/C2" in r and "insert_tube/C4" in r for r in g.reasons)


def test_gate_five_point_c1_gap_is_not_hold():
    # 0.29-0.24 < 0.05 is True in floating point; a gap of exactly 5 pp is not "< 5 pp"
    rates = _base({("insert_hole", "vision_only", "C1"): R(24), ("insert_hole", "univtac", "C1"): R(29),
                   ("insert_tube", "vision_only", "C1"): R(24), ("insert_tube", "univtac", "C1"): R(29)})
    assert S.gate_a1(rates, "univtac").decision != "hold"


def test_gate_negative_control_exactly_five_points_is_within_tolerance():
    # abs(0.65-0.60) <= 0.05 is False in floating point
    rates = _base({("lift_can", "vision_only", "C0"): R(60), ("lift_can", "univtac", "C0"): R(65)})
    g = S.gate_a1(rates, "univtac")
    assert g.decision == "continue", g.reasons


def test_gate_continue_at_exactly_fifteen_points():
    # 0.29-0.14 >= 0.15 is False in floating point; n=300 keeps the arms' CIs separated
    n = 300
    rates = {
        ("insert_hole", "vision_only", "C0"): S.Rate(42, n), ("insert_hole", "univtac", "C0"): S.Rate(48, n),
        ("insert_hole", "vision_only", "C1"): S.Rate(42, n), ("insert_hole", "univtac", "C1"): S.Rate(87, n),
        ("insert_tube", "vision_only", "C0"): R(40), ("insert_tube", "univtac", "C0"): R(40),
        ("insert_tube", "vision_only", "C1"): R(30), ("insert_tube", "univtac", "C1"): R(30),
        ("lift_can", "vision_only", "C0"): R(60), ("lift_can", "univtac", "C0"): R(60),
    }
    g = S.gate_a1(rates, "univtac")
    assert g.decision == "continue", g.reasons
