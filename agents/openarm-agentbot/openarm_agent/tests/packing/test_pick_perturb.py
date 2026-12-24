"""Packing M2.3 pick tolerance sweep: Latin hypercube strata and the pick-target perturbation math."""
import numpy as np
from scipy.spatial.transform import Rotation

import pytest

from openarm_agent.runtime.pick_perturb import AXES, RANGES, PickDelta, lhs, perturbed_target


def test_lhs_one_sample_per_stratum_and_reproducible():
    n = 40
    ds = lhs(n, seed=2060)
    assert ds == lhs(n, seed=2060) and len(ds) == n
    for k in AXES:
        lo, hi = RANGES[k]
        strata = sorted(int((getattr(d, k) - lo) / (hi - lo) * n) for d in ds)
        assert strata == list(range(n)), k


def test_perturbed_target_moves_in_object_frame_and_rotates_about_hand_axes():
    target = {"pos": np.array([-0.08964, 0.00607, 0.14633]), "euler": np.array([-104.329, 35.918, -8.300])}
    d = PickDelta(dx=0.01, dy=-0.005, dz=0.002, droll=7.0, dpitch=-4.0, dyaw=3.0, dclose=0.02)
    out = perturbed_target(target, d)
    assert np.allclose(out["pos"] - target["pos"], [0.01, -0.005, 0.002])
    r0 = Rotation.from_euler("xyz", target["euler"], degrees=True)
    r1 = Rotation.from_euler("xyz", out["euler"], degrees=True)
    assert np.allclose((r0.inv() * r1).as_euler("xyz", degrees=True), [7.0, -4.0, 3.0], atol=1e-9)
    assert np.allclose(target["pos"], [-0.08964, 0.00607, 0.14633])  # input untouched
    assert perturbed_target(target, PickDelta())["pos"].tolist() == target["pos"].tolist()


def test_pouch_frame_error_moves_the_whole_target_rigidly_about_the_pouch_origin():
    target = {"pos": np.array([-0.08964, 0.00607, 0.14633]), "euler": np.array([-104.329, 35.918, -8.300])}
    d = PickDelta(dx=0.012, dy=-0.009, dyaw=8.0, frame="pouch")
    out = perturbed_target(target, d)
    e = Rotation.from_euler("z", 8.0, degrees=True)
    r0 = Rotation.from_euler("xyz", target["euler"], degrees=True)
    r1 = Rotation.from_euler("xyz", out["euler"], degrees=True)
    assert np.allclose(out["pos"], e.apply(target["pos"]) + [0.012, -0.009, 0.0])
    assert np.allclose((r1 * r0.inv()).as_rotvec(), e.as_rotvec(), atol=1e-12)
    tip = np.array([0.178, 0.055, 0.026])  # a point fixed in the hand frame (index tip region)
    before, after = target["pos"] + r0.apply(tip), out["pos"] + r1.apply(tip)
    assert np.isclose(after[2], before[2], atol=1e-12)  # a planar error keeps the hand point's height
    assert np.allclose(after, e.apply(before) + [0.012, -0.009, 0.0])
    # the hand-frame sweep with the same yaw value rotates about the hand's own z instead and changes that height
    hand = perturbed_target(target, PickDelta(dyaw=8.0))
    r2 = Rotation.from_euler("xyz", hand["euler"], degrees=True)
    assert abs((hand["pos"] + r2.apply(tip))[2] - before[2]) > 0.005


def test_frame_is_checked_and_kept_in_the_sweep_record():
    with pytest.raises(ValueError):
        PickDelta(frame="world")
    d = PickDelta(dx=0.01, frame="pouch")
    assert d.as_dict()["frame"] == "pouch" and PickDelta(**d.as_dict()) == d
    assert PickDelta(**{k: 0.0 for k in AXES}).frame == "hand"  # R6-R8 sweep files carry no frame
