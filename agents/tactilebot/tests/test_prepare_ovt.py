import pytest

import prepare_ovt as P
from test_ovt import fake_ovt, fake_univtac


def test_prepare_returns_wrapper_names(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    assert P.prepare(["weight_classify"], u, root) == ["ovt_weight_classify"]


def test_prepare_rejects_unknown_base(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    with pytest.raises(SystemExit):
        P.prepare(["grasp_fragile_chip"], u, root)
