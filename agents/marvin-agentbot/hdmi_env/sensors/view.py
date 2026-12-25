"""Pinhole camera geometry on depth images. m; camera frame: x right, y down, z forward."""
import importlib.util

import numpy as np

from hdmi_env.config.paths import where


def camera_depth(depth, k, model: str, rng) -> np.ndarray:
    """What the stereo camera would report, 0 = no value. The noise model is the one of the OpenArm environment."""
    file = where("openarm_agentbot") / "openarm_agent" / "perception" / "pose.py"
    spec = importlib.util.spec_from_file_location("openarm_pose", file)
    spec.loader.exec_module(pose := importlib.util.module_from_spec(spec))
    return pose.camera_depth_noise(depth, k[0, 0], rng, model)


def intrinsics(hfov_deg: float, size) -> np.ndarray:
    f = size[0] / 2 / np.tan(np.radians(hfov_deg) / 2)
    return np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1.0]])


def project(points, k, pose) -> tuple[np.ndarray, np.ndarray]:
    """Pixel positions and depths of world points. pose = camera in the world, 4 x 4."""
    p = (np.asarray(points) - pose[:3, 3]) @ pose[:3, :3]
    return p[:, :2] / p[:, 2:] * k[[0, 1], [0, 1]] + k[:2, 2], p[:, 2]


def world_points(depth, k, pose) -> np.ndarray:
    """World position of every pixel, h x w x 3."""
    v, u = np.mgrid[:depth.shape[0], :depth.shape[1]] + 0.5
    ray = np.stack(((u - k[0, 2]) / k[0, 0], (v - k[1, 2]) / k[1, 1], np.ones_like(u)), -1)
    return (ray * depth[..., None]) @ pose[:3, :3].T + pose[:3, 3]


def in_frame(uv, z, size, margin: float = 0.0) -> np.ndarray:
    return (z > 0) & (uv >= margin).all(1) & (uv[:, 0] <= size[0] - margin) & (uv[:, 1] <= size[1] - margin)


def visible(points, depth, k, pose, tol: float = 0.003) -> np.ndarray:
    """True for points inside the image that nothing covers."""
    uv, z = project(points, k, pose)
    ok = in_frame(uv, z, depth.shape[::-1], 1.0)
    px = np.clip(uv, 0, np.array(depth.shape[::-1]) - 1).astype(int)
    seen = depth[px[:, 1], px[:, 0]]
    return ok & (~np.isfinite(seen) | (seen >= z - tol))


def box_depth(k, pose, size, low, high) -> np.ndarray:
    """Depth image of a lone axis-aligned box, inf beside it."""
    v, u = np.mgrid[:size[1], :size[0]] + 0.5
    ray = np.stack(((u - k[0, 2]) / k[0, 0], (v - k[1, 2]) / k[1, 1], np.ones_like(u)), -1) @ pose[:3, :3].T
    with np.errstate(divide="ignore"):
        a, b = (np.asarray(low) - pose[:3, 3]) / ray, (np.asarray(high) - pose[:3, 3]) / ray
    near, far = np.minimum(a, b).max(-1), np.maximum(a, b).min(-1)
    return np.where((near <= far) & (near > 0), near, np.inf)
