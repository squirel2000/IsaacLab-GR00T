# agents/tactilebot/tests/test_ovt_gate.py
import ovt_gate as G
from stats import Rate


def r(s, n=100):
    return Rate(s, n)


def test_necessary_when_vision_at_chance_and_big_gap():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(80), "univtac": r(55)})
    assert g.decision == "necessary"


def test_invalid_when_vision_off_chance_even_with_big_gap():
    """Vision at 80% means the task leaks the label visually; never read it as 'necessary'."""
    g = G.weight_gate({"vision_only": r(80), "tactile": r(100), "univtac": r(100)})
    assert g.decision == "invalid"
    assert any("0.5" in x for x in g.reasons)


def test_no_evidence_when_gap_under_five_points():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(52), "univtac": r(51)})
    assert g.decision == "no_evidence"


def test_uncertain_between():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(65), "univtac": r(60)})
    assert g.decision == "uncertain"


def test_big_gap_but_overlapping_ci_is_uncertain():
    g = G.weight_gate({"vision_only": r(5, 10), "tactile": r(8, 10)})   # gap 0.3, tiny n: CIs overlap
    assert g.decision == "uncertain"


def test_missing_vision_is_uncertain():
    g = G.weight_gate({"tactile": r(80)})
    assert g.decision == "uncertain" and "vision_only" in g.reasons[0]


def test_missing_tactile_is_uncertain():
    g = G.weight_gate({"vision_only": r(50)})
    assert g.decision == "uncertain"


def test_zero_n_vision_is_uncertain():
    g = G.weight_gate({"vision_only": Rate(0, 0), "tactile": r(80)})
    assert g.decision == "uncertain"


def test_missing_one_tactile_variant_is_not_no_evidence():
    # univtac absent: spec §6 needs ALL tactile gaps < 5 pp for no_evidence, so partial data must stay uncertain
    g = G.weight_gate({"vision_only": r(50), "tactile": r(52)})
    assert g.decision == "uncertain"
    assert any("univtac" in x for x in g.reasons)


def test_necessary_from_single_qualifying_variant():
    # only univtac present, gap 0.30 with separated CIs: a single qualifying variant is enough for necessary
    g = G.weight_gate({"vision_only": r(50), "univtac": r(80)})
    assert g.decision == "necessary"


def test_necessary_boundary_gap_exactly_020_separated():
    # vision 50/100 CI [0.404, 0.596]; tactile 70/100 gap 0.20, CI [0.604, 0.781] separated
    g = G.weight_gate({"vision_only": r(50), "tactile": r(70)})
    assert g.decision == "necessary"


def test_necessary_boundary_gap_019_is_uncertain():
    # tactile 69/100 gap 0.19 (< 0.20), CI [0.594, 0.772] overlaps vision CI
    g = G.weight_gate({"vision_only": r(50), "tactile": r(69)})
    assert g.decision == "uncertain"


def test_no_evidence_boundary_gap_004():
    # tactile 54/100 gap 0.04 (< 0.05) for every variant
    g = G.weight_gate({"vision_only": r(50), "tactile": r(54), "univtac": r(54)})
    assert g.decision == "no_evidence"


def test_no_evidence_boundary_gap_exactly_005_is_uncertain():
    # tactile 55/100 gap exactly 0.05: not strictly < 0.05, so not no_evidence
    g = G.weight_gate({"vision_only": r(50), "tactile": r(55), "univtac": r(55)})
    assert g.decision == "uncertain"


def test_one_variant_under_5pp_other_5_to_20pp_is_uncertain():
    # tactile gap 0.02 (no_evidence-level), univtac gap 0.15 (between thresholds, CIs overlap): uncertain
    g = G.weight_gate({"vision_only": r(50), "tactile": r(52), "univtac": r(65)})
    assert g.decision == "uncertain"


def test_separated_cis_but_gap_under_020_is_uncertain_at_large_n():
    # vision 250/500 CI [0.456, 0.544]; tactile 300/500 gap 0.10, CI [0.557, 0.642] separated, but gap < 0.20
    g = G.weight_gate({"vision_only": Rate(250, 500), "tactile": Rate(300, 500)})
    assert g.decision == "uncertain"


def test_tactile_far_worse_than_vision_is_not_no_evidence():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(10), "univtac": r(12)})
    assert g.decision == "uncertain"
    assert any("below vision_only" in x and "pipeline" in x for x in g.reasons)


def test_mixed_negative_and_tiny_positive_gap_is_uncertain():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(30), "univtac": r(51)})
    assert g.decision == "uncertain"
    assert any("tactile" in x and "below vision_only" in x for x in g.reasons)


def test_invalid_below_chance_has_distinct_reason():
    g = G.weight_gate({"vision_only": r(35), "tactile": r(90), "univtac": r(90)})
    assert g.decision == "invalid"
    assert any("below chance" in x for x in g.reasons) and not any("leakage" in x for x in g.reasons)


def test_invalid_above_chance_mentions_leakage():
    g = G.weight_gate({"vision_only": r(80), "tactile": r(90), "univtac": r(90)})
    assert any("above chance" in x and "qpos" in x for x in g.reasons)


def test_all_tactile_variants_listed_when_necessary():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(80), "univtac": r(60)})
    assert g.decision == "necessary"
    assert any(x.startswith("tactile") for x in g.reasons) and any(x.startswith("univtac") for x in g.reasons)
