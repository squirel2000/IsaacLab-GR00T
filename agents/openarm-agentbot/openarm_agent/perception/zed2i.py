"""ZED 2i head camera: capture at the native HD720 mode, preprocess to the dataset frame afterwards.

The sim scene renders the head camera at 640x480 straight from the USD aperture (fx 357 px, HFOV 84 deg).
The real ZED 2i HD720 (2.1 mm lens) is 1280x720 with a wider HFOV, so Phase 2 renders HD720 and keeps
the raw frame for perception; frames written to LeRobot go through to_dataset_frame().

center_crop_4x3: crop the central 960x720 then resize to 640x480. With fx 530 px this gives fx 353 px /
                 HFOV 84 deg, i.e. the same picture as the existing 640x480 sim dataset.
squash:          resize 1280x720 straight to 640x480 (non-square pixels), what a plain cv2.resize does.
"""

import numpy as np

HD720 = (720, 1280)  # (height, width)
DATASET_HW = (480, 640)
# Placeholder until the real unit's SN<serial>.conf is read: [LEFT_CAM_HD] fx fy cx cy.
HD720_FX_PLACEHOLDER = 530.0
MODES = ("center_crop_4x3", "squash")


def hd720_intrinsics(fx: float = HD720_FX_PLACEHOLDER, fy: float | None = None, cx: float = 640.0, cy: float = 360.0) -> np.ndarray:
    return np.array([[fx, 0.0, cx], [0.0, fy if fy is not None else fx, cy], [0.0, 0.0, 1.0]])


def _crop_box(src_hw, mode):
    h, w = src_hw
    if mode == "center_crop_4x3":
        crop_w = min(w, round(h * 4 / 3))
        x0 = (w - crop_w) // 2
        return x0, 0, crop_w, h
    if mode == "squash":
        return 0, 0, w, h
    raise ValueError(f"mode must be one of {MODES}")


def to_dataset_frame(image: np.ndarray, mode: str = "center_crop_4x3", out_hw=DATASET_HW) -> np.ndarray:
    """Raw HD720 frame -> dataset frame (640x480 by default). INTER_AREA for down-scaling."""
    import cv2

    x0, y0, cw, ch = _crop_box(image.shape[:2], mode)
    crop = image[y0:y0 + ch, x0:x0 + cw]
    return cv2.resize(crop, (out_hw[1], out_hw[0]), interpolation=cv2.INTER_AREA)


def dataset_intrinsics(K: np.ndarray, src_hw=HD720, mode: str = "center_crop_4x3", out_hw=DATASET_HW) -> np.ndarray:
    """Intrinsics of the frame produced by to_dataset_frame (pixel-centre convention ignored, < 0.5 px)."""
    x0, y0, cw, ch = _crop_box(src_hw, mode)
    sx, sy = out_hw[1] / cw, out_hw[0] / ch
    K = np.asarray(K, dtype=float)
    return np.array([[K[0, 0] * sx, 0.0, (K[0, 2] - x0) * sx], [0.0, K[1, 1] * sy, (K[1, 2] - y0) * sy], [0.0, 0.0, 1.0]])


def hfov_deg(K: np.ndarray, width: int) -> float:
    return float(2 * np.degrees(np.arctan(width / 2 / K[0, 0])))


def configure_env_cfg(env_cfg, height: int = HD720[0], width: int = HD720[1]):
    """Render the head stereo pair at the ZED 2i mode (call before gym.make)."""
    for name in ("zed_left_cam", "zed_right_cam"):
        cam = getattr(env_cfg.scene, name)
        cam.height, cam.width = height, width


ZED2I_FOCAL_LENGTH_MM = 2.12


def apply_intrinsics(env, K: np.ndarray, focal_length_mm: float = ZED2I_FOCAL_LENGTH_MM):
    """Set the head cameras' pinhole intrinsics (call after gym.make; USD aperture otherwise keeps HFOV 84 deg).

    focal_length must be given: with the default (None) Isaac Lab writes focalLength = fx / width (0.41 mm at
    HD720) and the render came out at fx 640 instead of 530 while the reported K still said 530.
    With the real 2.12 mm the apertures become 5.12 x 2.88 mm. Verify against the rendered image, not the reported K.
    """
    import torch

    for name in ("zed_left_cam", "zed_right_cam"):
        cam = env.scene[name]
        cam.set_intrinsic_matrices(torch.tensor(np.asarray(K, dtype=np.float32)[None], device=cam.device), focal_length=focal_length_mm)
