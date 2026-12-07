"""Verifier decisions at unrounded p45 sampling boundaries, no simulator."""

import importlib

import numpy as np
import pytest

importlib.import_module("test_robo_api")
from openarm_agent.rl_grasp import rewards as R


def axes():
    return {axis: {"drift_m": 0.001, "drift_deg": 1.0, "rise_m": 0.05} for axis in R.AXES}


def test_pass_and_small_shaping():
    success, row, terms = R.evaluate(0.003, 30, 0.03, axes(), close_in_hand=True)
    assert success and row["passed"] and row["lifted"]
    assert terms["success"] == 10
    assert terms["in_hand"] > abs(terms["stability"])
    assert sum(abs(v) for k, v in terms.items() if k != "success") < 1


@pytest.mark.parametrize("rise,tilt,lift", [(0.0029, 0, 0.05), (0.01, 30.01, 0.05), (0.01, 0, 0.0299)])
def test_pick_or_lift_fails(rise, tilt, lift):
    success, row, terms = R.evaluate(rise, tilt, lift, axes())
    assert not success and terms["success"] == 0
    assert row["failed_axis"] == "lift"


@pytest.mark.parametrize("key,value", [("drift_m", 0.0120001), ("drift_deg", 10.00001), ("rise_m", 0.009999)])
def test_axis_failure_uses_unrounded_sample(key, value):
    samples = axes()
    samples["pitch"][key] = value
    success, row, _ = R.evaluate(0.01, 0, 0.05, samples)
    assert not success and not row["passed"] and row["failed_axis"] == "pitch"


def test_axis_inclusive_thresholds_and_missing_axis():
    samples = {axis: {"drift_m": 0.012, "drift_deg": 10, "rise_m": 0.01} for axis in R.AXES}
    assert R.evaluate(0.01, 0, 0.05, samples)[0]
    del samples["yaw"]
    assert not R.evaluate(0.01, 0, 0.05, samples)[0]


def test_p45_passed_is_distinct_from_strict_success():
    success, row, _ = R.evaluate(0.01, 0, 0.02, axes())
    assert row["passed"] and not row["lifted"] and not success


def test_push_and_residual_penalties():
    _, _, terms = R.evaluate(0, 0, 0, {}, pushed_m=0.02)
    assert terms["push"] < 0
    assert R.residual_penalty([[0] * 8], 100)[0] == 0
    assert R.residual_penalty([[1] * 8], 100)[0] == pytest.approx(-R.RESIDUAL_L2_WEIGHT / 100)


def test_lift_stability_weight_and_normalization():
    metrics = {"drift_m": 0.012, "drift_deg": 10}
    assert 30 * R.lift_stability_penalty(metrics, 30) == pytest.approx(-2 * R.LIFT_STABILITY_WEIGHT)
    assert 2 * R.LIFT_STABILITY_WEIGHT < R.IN_HAND_WEIGHT


def test_tilt_penalty_only_in_hand_and_off_by_default():
    assert R.evaluate(0.01, 10, 0.03, axes())[2]["tilt"] == 0
    assert R.evaluate(0.01, 10, 0.03, axes(), tilt_weight=1)[2]["tilt"] == pytest.approx(-1)
    assert R.evaluate(0.01, 25, 0.03, axes(), tilt_weight=1)[2]["tilt"] == pytest.approx(-2)  # capped
    assert R.evaluate(0.0, 10, 0.0, axes(), tilt_weight=1)[2]["tilt"] == 0  # not in hand
    assert R.evaluate(0.01, 3.6, 0.03, axes(), tilt_weight=1)[2]["tilt"] > -R.SUCCESS_WEIGHT / 10


def test_in_hand_pose_penalty_against_the_base_grasp():
    nominal = (np.array(R.NOMINAL_IN_HAND_POS_M), np.array(R.NOMINAL_IN_HAND_QUAT))
    assert R.in_hand_deviation(*nominal) == pytest.approx((0, 0), abs=1e-6)
    r2 = (np.array([0.1488, -0.1024, 0.0113]), np.array(R.NOMINAL_IN_HAND_QUAT))  # R2's median offset, ~12 mm
    assert R.evaluate(0.01, 5, 0.03, axes(), grasp_rel=r2)[2]["in_hand_pose"] == 0  # off by default
    term = R.evaluate(0.01, 5, 0.03, axes(), grasp_rel=r2, in_hand_weight=1)[2]["in_hand_pose"]
    assert term == pytest.approx(-min(np.linalg.norm(r2[0] - nominal[0]) / 0.01, 2) / 2)
    assert R.evaluate(0.0, 5, 0.0, axes(), grasp_rel=r2, in_hand_weight=1)[2]["in_hand_pose"] == 0  # not in hand
    assert R.evaluate(0.01, 5, 0.03, axes(), grasp_rel=nominal, in_hand_weight=1)[2]["in_hand_pose"] == pytest.approx(0, abs=1e-6)
