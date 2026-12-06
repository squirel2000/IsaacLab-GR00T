"""Offline tests for the ZED 2i HD720 -> dataset-frame preprocessing."""

import importlib
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
zed2i = importlib.import_module("openarm_agent.perception.zed2i")

SIM_640_FX = 640 * 2.12 / 3.8  # current scene: USD focal 2.12 mm, aperture 3.8 mm


def test_center_crop_matches_existing_640x480_sim_view():
    K = zed2i.dataset_intrinsics(zed2i.hd720_intrinsics(530.0))
    assert K[0, 0] == pytest.approx(353.33, abs=0.01)
    assert K[0, 2] == pytest.approx(320.0) and K[1, 2] == pytest.approx(240.0)
    # Within 1.1% of the current sim camera (fx 357 px, HFOV 83.7 deg).
    assert abs(K[0, 0] / SIM_640_FX - 1) < 0.011
    assert zed2i.hfov_deg(K, 640) == pytest.approx(84.3, abs=0.1)


def test_squash_gives_non_square_pixels():
    K = zed2i.dataset_intrinsics(zed2i.hd720_intrinsics(530.0), mode="squash")
    assert K[0, 0] == pytest.approx(265.0) and K[1, 1] == pytest.approx(353.33, abs=0.01)


def test_to_dataset_frame_shape_and_crop_content():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :160] = 255  # left band outside the 960-px centre crop
    img[:, 1120:] = 255
    out = zed2i.to_dataset_frame(img)
    assert out.shape == (480, 640, 3)
    assert out.max() == 0
    squashed = zed2i.to_dataset_frame(img, mode="squash")
    assert squashed.shape == (480, 640, 3) and squashed[:, :40].min() == 255


def test_point_projects_to_same_place_in_raw_and_dataset_frame():
    K = zed2i.hd720_intrinsics(530.0)
    Kd = zed2i.dataset_intrinsics(K)
    p = np.array([0.05, -0.03, 0.65])
    u_raw = K[0, 0] * p[0] / p[2] + K[0, 2]
    u_ds = Kd[0, 0] * p[0] / p[2] + Kd[0, 2]
    assert u_ds == pytest.approx((u_raw - 160) * 640 / 960)


def test_bad_mode():
    with pytest.raises(ValueError):
        zed2i.dataset_intrinsics(np.eye(3), mode="stretch")
