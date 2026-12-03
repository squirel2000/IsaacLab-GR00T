"""Offline tests for perception/pose.py on synthetic depth images (no SAM3, no Isaac Sim)."""

import importlib
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
perception = importlib.import_module("openarm_agent.perception.pose")

W, H = 640, 480
K = np.array([[357.0, 0.0, 320.0], [0.0, 357.0, 240.0], [0.0, 0.0, 1.0]])
# Camera 0.6 m above the table looking straight down: ROS camera z = world -z, x = world x, y = world -y.
CAM_POS = np.array([0.3, 0.0, 1.2])
CAM_QUAT_ROS = Rotation.from_matrix(np.diag([1.0, -1.0, -1.0])).as_quat()[[3, 0, 1, 2]]
TABLE_Z = 0.6


def render(objects):
    """Ray-cast a top-down depth image of the table plus vertical cylinders (x, y, r, h). Returns depth and per-object masks."""
    v, u = np.mgrid[0:H, 0:W]
    dirs_cam = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones_like(u, float)], axis=-1)
    rot = Rotation.from_quat(CAM_QUAT_ROS[[1, 2, 3, 0]])
    dirs_w = rot.apply(dirs_cam.reshape(-1, 3)).reshape(H, W, 3)
    depth = np.full((H, W), (CAM_POS[2] - TABLE_Z))  # straight down: z_cam = height
    masks = {}
    for name, (x, y, r, h) in objects.items():
        t = (CAM_POS[2] - (TABLE_Z + h)) / -dirs_w[..., 2]  # hit the cylinder top cap
        hit = CAM_POS + dirs_w * t[..., None]
        inside = np.hypot(hit[..., 0] - x, hit[..., 1] - y) <= r
        depth = np.where(inside, np.minimum(depth, t), depth)
        masks[name] = inside
    return depth, masks


def test_backproject_recovers_table_height():
    depth, _ = render({})
    pts = perception.backproject(depth, K, CAM_POS, CAM_QUAT_ROS, np.ones_like(depth, bool))
    assert np.allclose(pts[:, 2], TABLE_Z, atol=1e-9)


def test_top_cap_centroid_and_circle_fit_find_the_axis():
    depth, masks = render({"bottle": (0.32, -0.15, 0.035, 0.2), "mug_mat": (0.30, 0.02, 0.06, 0.003)})
    for name, kind in (("bottle", "bottle"), ("mug_mat", "mug_mat")):
        pts = perception.backproject(depth, K, CAM_POS, CAM_QUAT_ROS, masks[name])
        est = perception.estimate_object(pts, kind)
        truth = {"bottle": (0.32, -0.15), "mug_mat": (0.30, 0.02)}[name]
        assert est["ok"] and np.linalg.norm(est["xy"] - truth) < 0.002


def test_circle_fit_on_half_arc_is_unbiased_where_centroid_is_not():
    rng = np.random.default_rng(0)
    theta = rng.uniform(-np.pi / 2, np.pi / 2, 400)  # only the camera-facing half is visible
    pts = np.column_stack([0.4 + 0.04 * np.cos(theta), 0.1 + 0.04 * np.sin(theta), rng.uniform(0.6, 0.7, 400)])
    center, radius, _ = perception.fit_circle_xy(pts)
    assert np.linalg.norm(center - [0.4, 0.1]) < 1e-6 and abs(radius - 0.04) < 1e-6
    assert np.linalg.norm(pts[:, :2].mean(axis=0) - [0.4, 0.1]) > 0.02


def test_mug_handle_yaw():
    rng = np.random.default_rng(1)
    theta = rng.uniform(0, 2 * np.pi, 600)
    body = np.column_stack([0.04 * np.cos(theta), 0.04 * np.sin(theta), rng.uniform(0.6, 0.7, 600)])
    yaw = np.radians(35.0)
    handle = np.column_stack([(0.06 + rng.uniform(0, 0.01, 60)) * np.cos(yaw), (0.06 + rng.uniform(0, 0.01, 60)) * np.sin(yaw), rng.uniform(0.62, 0.68, 60)])
    est = perception.estimate_object(np.vstack([body, handle]) + [0.3, 0.2, 0.0], "mug")
    assert np.linalg.norm(est["xy"] - [0.3, 0.2]) < 1e-3
    assert abs(perception.wrap_deg(est["handle_yaw_deg"] - 35.0)) < 2.0


def test_stereo_noise_model():
    rng = np.random.default_rng(2)
    depth = np.full((200, 200), 0.65)
    depth[:, :5] = 0.2  # closer than the ZED 2i minimum
    noisy = perception.stereo_depth_noise(depth, fx=530.0, rng=rng, edge_dropout=0.0)
    sigma_model = 0.65 ** 2 * 0.2 / (530.0 * 0.12)
    sample = noisy[:, 20:] - 0.65
    assert abs(sample.std() / sigma_model - 1.0) < 0.05
    assert np.all(noisy[:, :5] == 0.0)


def test_wrap_deg():
    assert perception.wrap_deg(190.0) == -170.0
    assert perception.wrap_deg(-190.0) == 170.0
