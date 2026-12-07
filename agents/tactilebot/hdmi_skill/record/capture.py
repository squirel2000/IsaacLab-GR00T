"""Capture native cameras and isolated A5 tactile frames on diagnostic ticks."""
import hashlib

import cv2
import h5py
import numpy as np
from scipy.spatial.transform import Rotation

from . import SIDES, TACTILE_HZ

IMAGE_KEYS = (
    "observation/head/rgb", "observation/wrist/rgb",
    "tactile/left_tactile/rgb_marker", "tactile/right_tactile/rgb_marker",
)
REQUIRED_KEYS = (*IMAGE_KEYS, "step", "phase", "time_s", "embodiment/joint",
                 "embodiment/ee", "action/joint_target", "action/ee_target_base_m_wxyz",
                 "estimate/wrench_tip_hole_N_Nmm")


def array(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.array(value, copy=True)


def joint8(value, robot):
    value = array(value).reshape(-1)
    return np.r_[value[array(robot._arm_ids).astype(int).reshape(-1)],
                 value[array(robot._gripper_ids).astype(int).reshape(-1)].mean()]


class Capture:
    def __init__(self, path, noise):
        self.path = path
        self.noise = noise
        self.tactile = None
        self.encoded_tactile_tick = -1
        self.encoded_tactile = {}
        self.file = None
        self.frames = 0
        self.error = None
        self.targets = {}

    def install(self):
        from fh_diag_log import DiagnosticLog
        from hdmi_gates.fh_lab_backend import LabBackend

        original_target = LabBackend.motion_target

        def motion_target(backend, *args, **kwargs):
            result = original_target(backend, *args, **kwargs)
            if self.error is None:
                try:
                    self.targets[id(backend)] = tuple(array(value) for value in result)
                except Exception as error:
                    self.error = type(error).__name__
            return result

        LabBackend.motion_target = motion_target
        original = DiagnosticLog.capture

        def capture(log, backend, *args, **kwargs):
            result = original(log, backend, *args, **kwargs)
            if self.error is None:
                try:
                    self.capture(backend, log.rows[-1])
                except Exception as error:
                    self.error = type(error).__name__
            return result

        DiagnosticLog.capture = capture

    def capture(self, backend, row):
        tick = int(row["tick"])
        if tick % 2:
            return
        task, robot = backend.task, backend.robot
        cameras = [task._camera_manager.cameras[name]
                   for name in ("head", "wrist")]
        # Camera.data can lazily update sensor buffers. Access only existing output.
        images = [cam._data.output.get("rgb") for cam in cameras]
        if any(image is None for image in images):
            return
        if self.tactile is None:
            from .tactile_a5 import RecorderTactile

            self.tactile = RecorderTactile()
        self.tactile.sample(task, tick, backend.dt)
        wrench = array(row["tared_wrench"])
        tared = bool(np.isfinite(wrench).all())
        p, rotation = self.targets.get(id(backend), (backend.p, backend.R))
        command_pose = np.r_[p, np.roll(Rotation.from_matrix(rotation).as_quat(), 1)]
        fields = {
            "step": np.int64(tick), "time_s": np.float64(tick * backend.dt),
            "phase": np.asarray(row["phase"], dtype="S64"),
            "embodiment/joint": joint8(robot.robot.data.joint_pos[0], robot),
            "embodiment/ee": array(row["hand_world_m_wxyz"]),
            "action/joint_target": joint8(robot.robot.data.joint_pos_target[0], robot),
            "action/ee_target_base_m_wxyz": command_pose,
            "estimate/wrench_tip_hole_N_Nmm": wrench if tared else array(row["raw_wrench"]),
            "estimate/wrench_tare_valid": np.uint8(tared),
        }
        for key, sensor, image in zip(IMAGE_KEYS[:2], cameras, images, strict=True):
            prefix = key.rsplit("/", 1)[0]
            fields[prefix + "/source_time_s"] = np.float64(
                array(sensor._timestamp_last_update).reshape(-1)[0])
            rgb = array(image[0, ..., :3])
            if rgb.dtype != np.uint8:
                raise ValueError("expected published uint8 RGB")
            if self.noise is not None:
                rgb = self.noise.image(rgb)
            fields[key] = jpeg(rgb)
        source_tick = self.tactile.source_tick
        if source_tick != self.encoded_tactile_tick:
            for side, sample in self.tactile.images.items():
                rgb = sample["rgb_marker"]
                clean_hash = hashlib.sha256(rgb.tobytes()).hexdigest().encode()
                if self.noise is not None:
                    rgb = self.noise.image(rgb, tactile=True)
                self.encoded_tactile[side] = jpeg(rgb), clean_hash
            self.encoded_tactile_tick = source_tick
        for index, side in enumerate(SIDES):
            prefix = f"tactile/{side}_tactile/"
            fields[prefix + "rgb_marker"], fields[prefix + "clean_rgb_sha256"] = self.encoded_tactile[side]
            fields[prefix + "source_tick"] = np.int64(source_tick)
            fields[prefix + "source_time_s"] = np.float64(source_tick * backend.dt)
            fields[prefix + "age_ticks"] = np.int64(tick - source_tick)
            fields[prefix + "age_s"] = np.float64((tick - source_tick) * backend.dt)
            fields[prefix + "wrench_world_N_Nm"] = array(row["pad_wrench_tared_world_N_Nm"][index])
        self.append(fields)

    def append(self, fields):
        if self.file is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.file = h5py.File(self.path, "x")
            self.file.attrs.update(complete=False, sample_hz=60, physics_hz=120,
                                   image_encoding="JPEG, OpenCV decode yields RGB",
                                   image_source="native cached cameras, current IPC gel (A5 tactile)",
                                   tactile_hz=TACTILE_HZ,
                                   quaternion="wxyz", committed_frames=0)
        for key, value in fields.items():
            value = np.asarray(value)
            if key not in self.file:
                kind = h5py.vlen_dtype(np.dtype("uint8")) if key in IMAGE_KEYS else value.dtype
                shape = () if key in IMAGE_KEYS else value.shape
                self.file.create_dataset(key, shape=(0, *shape), maxshape=(None, *shape),
                                         dtype=kind, chunks=True)
            dataset = self.file[key]
            dataset.resize(self.frames + 1, axis=0)
            dataset[self.frames] = value
        self.frames += 1
        self.file.attrs["committed_frames"] = self.frames

    def finish(self):
        if self.file is not None:
            try:
                self.file.attrs["complete"] = self.frames >= 2 and self.error is None
                self.file.attrs["capture_error"] = self.error or ""
            except Exception as error:
                self.error = type(error).__name__
            finally:
                try:
                    self.file.close()
                except Exception as error:
                    self.error = type(error).__name__
                self.file = None


def jpeg(rgb):
    # The historical UniVTAC exporter expects RGB ordering after cv2.imdecode.
    ok, encoded = cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return encoded


def validate(path):
    with h5py.File(path, "r") as data:
        n = int(data.attrs["committed_frames"])
        if not data.attrs.get("complete") or n < 2:
            raise ValueError("incomplete HDF5")
        if any(key not in data or len(data[key]) != n for key in REQUIRED_KEYS):
            raise ValueError("invalid HDF5 schema")
        if data["embodiment/joint"].shape != (n, 8) or data["action/joint_target"].shape != (n, 8):
            raise ValueError("invalid joint dimensions")
        if (data["embodiment/ee"].shape != (n, 7)
                or data["action/ee_target_base_m_wxyz"].shape != (n, 7)
                or data["estimate/wrench_tip_hole_N_Nmm"].shape != (n, 6)):
            raise ValueError("invalid pose or wrench dimensions")
        if not np.all(np.diff(data["time_s"][:]) > 0):
            raise ValueError("invalid sample clock")
        for key in IMAGE_KEYS:
            for index in (0, n - 1):
                if cv2.imdecode(data[key][index], cv2.IMREAD_COLOR) is None:
                    raise ValueError("invalid JPEG")
