"""Object pose from head RGB-D: SAM3 mask -> depth back-projection -> world points -> position (+ mug yaw).

Also holds the ZED 2i stereo depth noise model and an SGBM stereo-depth path, so the same
estimator can be scored on (a) perfect sim depth, (b) depth + ZED 2i noise, (c) depth from
left/right images. Pure numpy (+ cv2 for SGBM).
"""

import base64
import io
import json
import urllib.request

import numpy as np
from scipy.spatial.transform import Rotation

ZED2I_BASELINE_M = 0.12
ZED2I_MIN_DEPTH_M = 0.3
ZED2I_MAX_DEPTH_M = 12.0
# The bottle also stands on a (black) mat, so the mug mat is named by its look ("brown octagon" 20/20, "brown coaster" 13/20). The sim
# "bottle" is a plain capped cylinder with a random colour: SAM3 finds "bottle" 0/50, "cylinder" 12/12.
SAM3_PROMPTS = {"mug": "black mug", "mug_mat": "brown octagon", "bottle": "cylinder"}


# --------------------------------------------------------------------- depth
def stereo_depth_noise(depth, fx, rng, baseline=ZED2I_BASELINE_M, sigma_disp_px=0.2,
                       z_min=ZED2I_MIN_DEPTH_M, z_max=ZED2I_MAX_DEPTH_M, edge_jump_m=0.02, edge_dropout=0.5):
    """ZED 2i-like depth: sigma_z = z^2 * sigma_d / (f * B), invalid outside [z_min, z_max], holes at depth edges.

    Invalid pixels are set to 0.
    """
    depth = np.asarray(depth, dtype=np.float64)
    sigma = depth ** 2 * sigma_disp_px / (fx * baseline)
    noisy = depth + rng.normal(size=depth.shape) * sigma
    gy, gx = np.gradient(depth)
    edges = np.hypot(gx, gy) > edge_jump_m
    holes = edges & (rng.random(depth.shape) < edge_dropout)
    invalid = ~np.isfinite(depth) | (depth < z_min) | (depth > z_max) | holes
    noisy[invalid] = 0.0
    return noisy.astype(np.float32)


def sgbm_depth(left_rgb, right_rgb, fx, baseline=ZED2I_BASELINE_M, num_disp=192, block=5):
    """Depth from rectified left/right images with OpenCV SGBM (0 where no match)."""
    import cv2

    left = cv2.cvtColor(np.ascontiguousarray(left_rgb), cv2.COLOR_RGB2GRAY)
    right = cv2.cvtColor(np.ascontiguousarray(right_rgb), cv2.COLOR_RGB2GRAY)
    matcher = cv2.StereoSGBM_create(
        minDisparity=0, numDisparities=num_disp, blockSize=block,
        P1=8 * block * block, P2=32 * block * block, uniquenessRatio=10, speckleWindowSize=100, speckleRange=2,
        mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
    )
    disp = matcher.compute(left, right).astype(np.float32) / 16.0
    depth = np.zeros_like(disp)
    valid = disp > 0.5
    depth[valid] = fx * baseline / disp[valid]
    return depth


# --------------------------------------------------------------------- geometry
def backproject(depth, K, cam_pos_w, cam_quat_w_ros, mask):
    """World points of masked pixels. Camera convention: ROS/OpenCV (x right, y down, z forward); quat wxyz."""
    v, u = np.nonzero(mask & (depth > 0) & np.isfinite(depth))
    z = depth[v, u].astype(np.float64)
    x = (u - K[0, 2]) * z / K[0, 0]
    y = (v - K[1, 2]) * z / K[1, 1]
    pts_cam = np.stack([x, y, z], axis=1)
    rot = Rotation.from_quat(np.asarray(cam_quat_w_ros, float)[[1, 2, 3, 0]])
    return rot.apply(pts_cam) + np.asarray(cam_pos_w, float)


def robust_inliers(points, k=3.0):
    """Drop points farther than k * MAD (per axis) from the median: background leaking through mask edges."""
    if len(points) < 10:
        return points
    med = np.median(points, axis=0)
    mad = np.median(np.abs(points - med), axis=0) + 1e-4
    keep = np.all(np.abs(points - med) <= k * 1.4826 * mad, axis=1)
    return points[keep]


def fit_circle_xy(points, iters=3, inlier_m=0.005):
    """Least-squares circle (Kasa) in xy, refit on inliers. Returns center (2,), radius, inlier mask."""
    xy = points[:, :2]
    keep = np.ones(len(xy), dtype=bool)
    center, radius = xy.mean(axis=0), 0.0
    for _ in range(iters):
        a = np.column_stack([2 * xy[keep], np.ones(keep.sum())])
        b = (xy[keep] ** 2).sum(axis=1)
        sol, *_ = np.linalg.lstsq(a, b, rcond=None)
        center = sol[:2]
        radius = float(np.sqrt(max(sol[2] + center @ center, 1e-12)))
        resid = np.abs(np.linalg.norm(xy - center, axis=1) - radius)
        new_keep = resid <= inlier_m
        if new_keep.sum() < 10 or np.array_equal(new_keep, keep):
            break
        keep = new_keep
    return center, radius, keep


def estimate_object(points, kind):
    """Position estimate from world points of one object.

    mat    : mean of top-surface points (flat, fully visible)
    bottle : circle-fit axis (visible side only shows half the cylinder, so the centroid is biased)
    mug    : circle-fit axis on the body; handle = points outside the circle -> yaw of the handle
    z is the top of the visible points (object origins differ per asset; scored separately).
    """
    points = robust_inliers(points)
    if len(points) < 20:
        return {"ok": False, "n_points": int(len(points))}
    z_top = float(np.percentile(points[:, 2], 98))
    if kind == "mug_mat":
        xy = points[:, :2].mean(axis=0)
        return {"ok": True, "xy": xy, "z_top": z_top, "n_points": int(len(points))}
    center, radius, inliers = fit_circle_xy(points)
    out = {"ok": True, "xy": center, "radius": radius, "z_top": z_top, "n_points": int(len(points))}
    if kind == "mug":
        dist = np.linalg.norm(points[:, :2] - center, axis=1)
        handle = points[dist > radius + 0.01]
        if len(handle) >= 10:
            direction = handle[:, :2].mean(axis=0) - center
            out["handle_yaw_deg"] = float(np.degrees(np.arctan2(direction[1], direction[0])))
            out["n_handle"] = int(len(handle))
    return out


def yaw_deg(quat_wxyz):
    return float(Rotation.from_quat(np.asarray(quat_wxyz, float)[[1, 2, 3, 0]]).as_euler("xyz", degrees=True)[2])


def wrap_deg(angle):
    return (angle + 180.0) % 360.0 - 180.0


# --------------------------------------------------------------------- SAM3
class Sam3Http:
    """Minimal client for perception/sam3_server.py (POST /call, method sam3.segment)."""

    def __init__(self, url="http://127.0.0.1:8114", timeout_s=120.0):
        self.url = url.rstrip("/") + "/call"
        self.timeout_s = timeout_s

    def segment(self, rgb, prompt, min_score=0.2):
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(rgb, dtype=np.uint8)).save(buf, format="PNG")
        body = {"method": "sam3.segment", "args": [], "kwargs": {
            "image_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
            "text_prompt": prompt, "min_score": float(min_score)}}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            payload = json.loads(resp.read())
        if not payload.get("ok"):
            raise RuntimeError(f"sam3.segment failed: {payload}")
        result = payload["result"]
        if not result.get("found"):
            return None, result
        mask = np.asarray(Image.open(io.BytesIO(base64.b64decode(result["mask_png_base64"]))))
        if mask.ndim == 3:
            mask = mask[..., 0]
        return mask > 0, result
