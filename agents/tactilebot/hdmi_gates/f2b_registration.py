"""Camera registration checks shared by the capture and CPU tests."""

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

OPTICAL = np.diag([1, -1, -1, 1])
EDGE_LIMIT_PX = 2.0
MIN_EDGE_FRACTION = 0.60


def pitched_optical_mount(stock_usd, pitch_deg):
    mount = stock_usd @ OPTICAL
    mount[:3, :3] = mount[:3, :3] @ Rotation.from_euler("x", -pitch_deg, degrees=True).as_matrix()
    return mount


def pose_errors(reference, measured):
    return {
        "angle_error_deg": float(np.degrees(
            Rotation.from_matrix(reference[:3, :3].T @ measured[:3, :3]).magnitude()
        )),
        "position_error_mm": float(1000 * np.linalg.norm(reference[:3, 3] - measured[:3, 3])),
    }


def project(points, intrinsics, camera_world):
    optical = (points - camera_world[:3, 3]) @ camera_world[:3, :3]
    pixels = np.full((len(points), 2), np.nan)
    forward = optical[:, 2] > 0
    pixels[forward] = (optical[forward] @ intrinsics.T)[:, :2] / optical[forward, 2, None]
    return pixels, optical[:, 2]


def outline_depth_gate(outline, depth, intrinsics, camera_world):
    """Match the rim to observed depth jumps with a near-side depth consistent with the rim."""
    following = np.roll(outline, -1, axis=0)
    fractions = np.arange(40) / 40
    samples = (outline[:, None] + (following - outline)[:, None] * fractions[None, :, None])
    pixels, z = project(samples.reshape(-1, 3), intrinsics, camera_world)
    height, width = depth.shape
    visible = ((pixels[:, 0] >= 0) & (pixels[:, 0] < width)
               & (pixels[:, 1] >= 0) & (pixels[:, 1] < height))
    edge_pixels, edge_depth = [], []
    for left, right, x_shift, y_shift in (
        (depth[:, :-1], depth[:, 1:], 1.0, 0.5),
        (depth[:-1, :], depth[1:, :], 0.5, 1.0),
    ):
        left = np.where(np.isfinite(left) & (left > 0), left, np.inf)
        right = np.where(np.isfinite(right) & (right > 0), right, np.inf)
        near, far = np.minimum(left, right), np.maximum(left, right)
        y, x = np.nonzero(np.isfinite(near) & (far > near + 0.001))
        edge_pixels.extend(np.column_stack((x + x_shift, y + y_shift)))
        edge_depth.extend(near[y, x])

    errors = np.full(len(pixels), np.inf)
    if edge_pixels:
        edges = np.asarray(edge_pixels)
        edge_depth = np.asarray(edge_depth)
        neighbors = cKDTree(edges).query_ball_point(pixels[visible], r=8)
        for index, nearby in zip(np.flatnonzero(visible), neighbors):
            matching = [edge for edge in nearby if abs(edge_depth[edge] - z[index]) <= 0.0015]
            if matching:
                errors[index] = np.linalg.norm(edges[matching] - pixels[index], axis=1).min()
    median = float(np.median(errors))
    fraction = float(np.mean(errors <= EDGE_LIMIT_PX))
    return dict(
        median_pixel_error=median if np.isfinite(median) else None,
        outline_in_frame_fraction=float(visible.mean()),
        outline_within_2px_fraction=fraction,
        passed=median <= EDGE_LIMIT_PX and fraction >= MIN_EDGE_FRACTION,
    )
