"""Synthetic CPU checks for the F-route readout audit."""
from pathlib import Path

import numpy as np

from hdmi_gates.fh_diag_log import axial_travel_mm
from hdmi_gates.fh_f4_readout_replay import (
    attachment_wrench, point_depths_mm, readout_features, shadow_scores, truth_labels,
)


def test_travel_projects_separate_start_poses_on_mainline_axes():
    normal = np.array([0., .6, .8])
    root_rotation = np.array([[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]])
    gc_start, ee_start = np.array([1., 2., 3.]), np.array([7., 8., 9.])
    measured_gc = gc_start + np.array([[-.01, -.003, -.004], [.01, .003, .004]])
    commanded_ee = ee_start + np.array([[-.006, .02, -.008], [.006, .02, .008]])
    np.testing.assert_allclose(axial_travel_mm(measured_gc, gc_start, normal), [5., -5.])
    np.testing.assert_allclose(axial_travel_mm(commanded_ee, ee_start, root_rotation.T @ normal), [10., -10.])


def test_shadow_replay_encodes_full_112_value_causal_ft_row(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "hdmi_gates"))
    from skill_s2_train import encode

    proprio = np.arange(16) + np.arange(3)[:, None] * 16
    wrench = np.arange(12).reshape(1, 2, 6) + np.arange(3)[:, None, None] * 12
    data = dict(tick=np.arange(3), dt_s=.25, q=proprio[:, :7],
                joint_target_rad=proprio[:, 7:14], sensor_proprio_travel_mm=proprio[:, 14],
                sensor_commanded_travel_mm=proprio[:, 15], pad_wrench_tared_world_N_Nm=wrench)
    features = readout_features(data)
    np.testing.assert_array_equal(features["window_start"], [0])
    np.testing.assert_array_equal(features["window_end"], [3])
    encoded = encode(features, "ft")["flat"]
    assert encoded.shape == (1, 112)
    assert encoded.dtype == np.float32
    pads = wrench.reshape(3, 12)
    expected = np.r_[proprio[2], proprio.mean(0), proprio.std(0), proprio[2] - proprio[0],
                     pads[2], pads.mean(0), pads.std(0), pads[2] - pads[0]]
    np.testing.assert_allclose(encoded[0], expected)

    class PositiveModel:
        def predict(self, flat):
            np.testing.assert_array_equal(flat, encoded)
            return np.ones(len(flat))

    bundle = dict(modality="ft", models=dict(t3=PositiveModel(), t4=PositiveModel()))
    labels = truth_labels(np.array([0., 0., 1.]), 9.91, .5)
    scores = shadow_scores(data, bundle, labels, np.ones(3, dtype=bool), seat=[2])
    assert scores["t3_false_seated"] == 1
    assert scores["t3_minus_seat_check_s"] == 0.
    assert scores["t4_false_clear_inside"] == 1
    assert scores["t4_gated_false_clear_inside"] == 0

    data["tick"] = np.array([0, 2, 3])
    assert not readout_features(data)["window_end"].size


def test_attachment_wrench_removes_per_pad_tare_and_unrotates_axes():
    half = np.sqrt(0.5)
    tare = np.full((1, 2, 6), 4.0)
    local = np.array([[[2, 0, 3, 0, 5, 6], [0, 1, 0, 2, 0, 0]]])
    data = dict(hand_world_m_wxyz=np.array([[1, 2, 3, half, 0, 0, half]]),
                pad_wrench_hand_N_Nm=tare + local, pad_tare_hand_N_Nm=tare)
    expected = [[[0, 2, 3, -5, 0, 6], [-1, 0, 0, 0, 2, 0]]]
    np.testing.assert_allclose(attachment_wrench(data), expected, atol=1e-12)


def test_true_depth_uses_both_poses_and_deepest_vertex_in_rim_frame():
    half = np.sqrt(0.5)
    data = dict(hand_world_m_wxyz=np.array([[0, 2, 3, half, 0, half, 0]]),
                plug_in_hand_m_wxyz=np.array([[0, 0, -0.009, half, 0, 0, half]]),
                socket_world_m_wxyz=np.array([0, 2, 3, half, 0, half, 0]),
                control_tip_world_m=np.zeros((1, 3)))
    depths = point_depths_mm(data, np.array([[0.01, 0, 0], [0, 0, -0.0005]]))
    np.testing.assert_allclose(depths, [[9, 9.5]])
    labels = truth_labels(depths.max(axis=1), 9.91, 0.5)
    assert labels["t3"].tolist() == [True]
    assert labels["t4_inside"].tolist() == [True]


def test_mainline_label_boundaries_and_inside_gate():
    threshold = 9.91 - 0.5 - 0.15
    depths = np.array([-0.5, -0.4999, 0, 0.0001, threshold - 0.0001, threshold])
    labels = truth_labels(depths, 9.91, 0.5)
    assert labels["t3"].tolist() == [False, False, False, False, False, True]
    assert labels["t4"].tolist() == [True, False, False, False, False, False]
    assert labels["t4_inside"].tolist() == [False, False, False, True, True, True]
