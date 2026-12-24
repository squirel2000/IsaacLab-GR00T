"""Camera geometry of the recorded Packing episodes, shared by the S1 camera and visibility checks (CPU, no simulator).

The orange tray is the calibration target: a 125 x 125 x 20 mm box whose pose is in every trace. Camera values come
from the embodiment card, link poses from the kinematics URDF and the recorded joints.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pinocchio as pin
import yaml
from scipy.spatial.transform import Rotation

from openarm_agent.verify.ik_replay import ARM_JOINTS, BASE_POS, urdf_path
from openarm_agent.verify.pad_clearance import MIMIC, O6_KEYS
from openarm_agent.workspace import ws_path

SIZE = (640, 480)
TABLE_Z = 0.5964  # packing_scene_0_env_cfg.TABLE_TOP_Z
TRAY_SIZE, TRAY_HEIGHT, TRAY_WALL = 0.125, 0.020, 0.002  # PLATE_SIZE, PLATE_HEIGHT, PLATE_WALL
OPENGL_TO_ROS = np.diag([1.0, -1.0, -1.0])
CAMERAS = {"head": "zed_left", "wrist_R": "right_wrist", "wrist_L": "left_wrist"}  # dataset stream -> card id


def se3(rotation, translation) -> np.ndarray:
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = rotation, translation
    return out


def pose(p7) -> np.ndarray:
    """[x, y, z, qx, qy, qz, qw] -> 4 x 4 (the recordings are Isaac Lab 3.0, xyzw)."""
    p7 = np.asarray(p7, float)
    return se3(Rotation.from_quat(p7[3:7]).as_matrix(), p7[:3])


class Camera:
    """One camera of the embodiment card: K, and its pose in the parent link with ROS optical axes."""

    def __init__(self, row: dict):
        self.id = row["id"]
        k = row["intrinsics"]["v"]
        self.K = np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0, 0, 1.0]])
        ext = row["extrinsic"]["v"]
        rotation = Rotation.from_quat(ext["quat_xyzw"]).as_matrix()
        if ext["axes"] == "opengl":
            rotation = rotation @ OPENGL_TO_ROS
        elif ext["axes"] != "ros_optical":
            raise ValueError(f"{self.id}: unknown camera axes {ext['axes']!r}")
        self.parent, self.in_parent = ext["parent"], se3(rotation, ext["pos_m"])


@lru_cache(maxsize=1)
def card() -> dict:
    return yaml.safe_load((ws_path("commons") / "embodiments/openarm_o6.yaml").read_text())


def card_camera(cid: str) -> Camera:
    return Camera(next(row for row in card()["cameras"] if row["id"] == cid))


class RobotFK:
    """World pose of every link from the recorded 26 joints (arms 14, left hand 6, right hand 6)."""

    def __init__(self):
        self.model = pin.buildModelFromUrdf(str(urdf_path()))
        self.data = self.model.createData()
        self._idx = {n: self.model.joints[self.model.getJointId(n)].idx_q for n in self.model.names[1:]}

    def links(self, joints26, names=None) -> dict[str, np.ndarray]:
        q = pin.neutral(self.model)
        values = dict(zip(ARM_JOINTS, joints26[:14]))
        for side, hand in (("L", joints26[14:20]), ("R", joints26[20:26])):
            values.update({f"{side}_{key}": v for key, v in zip(O6_KEYS, hand)})
            values.update({dip.replace("R_", f"{side}_", 1): m * values[src.replace("R_", f"{side}_", 1)]
                           for dip, (src, m) in MIMIC.items()})
        for name, v in values.items():
            q[self._idx[name]] = v
        pin.framesForwardKinematics(self.model, self.data, q)
        names = names or [f.name for f in self.model.frames if f.type == pin.FrameType.BODY]
        out = {}
        for name in names:
            m = self.data.oMf[self.model.getFrameId(name)]
            out[name] = se3(m.rotation, m.translation + BASE_POS)
        return out


def project(points, K, cam_in_world) -> tuple[np.ndarray, np.ndarray]:
    """World points -> pixels (u, v) and depth along the optical axis."""
    local = (np.asarray(points, float) - cam_in_world[:3, 3]) @ cam_in_world[:3, :3]
    z = local[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        uv = local[:, :2] / z[:, None] * [K[0, 0], K[1, 1]] + [K[0, 2], K[1, 2]]
    return uv, z


def tray_corners(plate_pose) -> np.ndarray:
    """The 8 outer corners of the tray. ``plate_pose`` is the centre of its 2 mm floor slab."""
    h = TRAY_SIZE / 2
    z0 = -TRAY_WALL / 2
    local = np.array([[x, y, z] for z in (z0, z0 + TRAY_HEIGHT) for x, y in ((-h, -h), (h, -h), (h, h), (-h, h))])
    m = pose(plate_pose)
    return local @ m[:3, :3].T + m[:3, 3]


def tray_mask(rgb) -> np.ndarray:
    """Pixels of the orange tray, from its shaded side to its overexposed pale yellow floor."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return (hsv[..., 0] <= 30) & (hsv[..., 1] >= 60) & (hsv[..., 2] >= 25)


class Episodes:
    """The collected runs of one task index: traces, camera captures and dataset videos."""

    def __init__(self, collect: Path | None = None, task_index: int = 0):
        self.root = Path(collect or ws_path("openarm_agentbot") / "var/runs/packing/m4_collect/collect")
        self.task_index = task_index
        self.stems = sorted(p.stem for p in (self.root / "run/episodes").glob(f"{task_index}_*.json"))
        if not self.stems:
            raise FileNotFoundError(f"{self.root / 'run/episodes'}: no {task_index}_*.json")

    def meta(self, stem: str) -> dict:
        return json.loads((self.root / "run/episodes" / f"{stem}.json").read_text())

    def successes(self, n: int | None = None) -> list[str]:
        """Successful episodes; at most n of them, spread evenly over the collection."""
        stems = [s for s in self.stems if self.meta(s)["success"]]
        if n is not None and n < len(stems):
            stems = [stems[k] for k in np.linspace(0, len(stems) - 1, n).astype(int)]
        return stems

    def trace(self, stem: str) -> dict:
        with np.load(self.root / "run/episodes" / f"{stem}.npz") as z:
            if str(z["quat_order"]) != "xyzw":
                raise ValueError(f"{stem}.npz > quat_order: expected xyzw, got {z['quat_order']}")
            return {k: z[k] for k in z.files}

    def captures(self, stem: str) -> list[Path]:
        return sorted((self.root / "run/episodes" / f"{stem}_cam").glob("*.npz"))

    def video(self, meta: dict, stream: str) -> Path:
        d = meta["dataset"]
        i = d["episode_index"]
        return (self.root / "dataset" / d["dataset"] / f"videos/chunk-{i // 1000:03d}" /
                f"observation.images.{stream}/episode_{i:06d}.mp4")


def frames(path: Path, wanted) -> dict[int, np.ndarray]:
    """The wanted frames of a video, as RGB. Reads in order: seeking lands on the wrong frame in some codecs."""
    wanted = set(int(i) for i in wanted)
    video, out = cv2.VideoCapture(str(path)), {}
    if not video.isOpened():
        raise FileNotFoundError(path)
    for i in range(max(wanted, default=-1) + 1):
        if not video.grab():
            break
        if i in wanted:
            out[i] = cv2.cvtColor(video.retrieve()[1], cv2.COLOR_BGR2RGB)
    video.release()
    return out
