import numpy as np
import pytest

import ovt_signal_check as C


def test_auc_perfect_tie_and_reversed():
    assert C.auc(np.array([3., 4.]), np.array([1., 2.])) == 1.0
    assert C.auc(np.array([1., 2.]), np.array([3., 4.])) == 0.0
    assert C.auc(np.array([1., 1.]), np.array([1., 1.])) == 0.5


def test_cohen_d_sign_and_zero_variance():
    assert C.cohen_d(np.array([2., 3., 4.]), np.array([0., 1., 2.])) == pytest.approx(2.0)
    assert C.cohen_d(np.array([1., 1.]), np.array([1., 1.])) == 0.0


def test_phase_slice_and_missing_atom():
    ids = np.array([1, 1, 4, 4, 4, 5, 6, 6])
    assert C.phase_slice(ids, 4) == slice(2, 5)
    with pytest.raises(ValueError):
        C.phase_slice(ids, 9)


def test_compare_flags_separated_feature():
    feats = {i: {"f": float(i % 2) * 10 + i * 0.01, "g": 0.0} for i in range(40)}
    labels = {i: ("heavy" if i % 2 else "light") for i in range(40)}
    rows = {r["feature"]: r for r in C.compare(feats, labels)}
    assert rows["f"]["auc"] == 1.0 and rows["f"]["auc_lo"] > 0.9
    assert rows["g"]["auc"] == 0.5
