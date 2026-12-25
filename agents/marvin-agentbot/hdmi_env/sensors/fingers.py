"""Both GF220 fingers of one gripper around a body. Gripper base frame: x across the fingers, y closing direction, z to the tips. mm, N, N mm."""
from dataclasses import dataclass

import numpy as np
import torch

from hdmi_env.assets.connector import OVERMOLD, housing
from hdmi_env.sensors.gel import Skin
from hdmi_env.sensors.gf220 import Gf220
from hdmi_env.sensors.touch import Body, gel_frame

OUTWARD = (1, -1)  # finger 1 faces +y, finger 2 faces -y


@dataclass
class Touch:
    raw: torch.Tensor  # 480 x 640 x 3, what the finger camera sees
    straight: torch.Tensor  # 300 x 200 x 3, straightened as by the SDK
    skin: Skin  # truth: pressure and movement of the surface


class Fingers:
    def __init__(self, device="cpu", seed: int = 0):
        self.sensors = [Gf220(device, seed + i) for i in range(2)]
        c = self.sensors[0].c
        self.frames = [gel_frame(n, self.sensors[0], c["tip_edge"], c["mirrored"]) for n in OUTWARD]

    def frame(self, which: int, surface: float) -> np.ndarray:
        """Gel frame of finger 0 or 1 whose undeformed surface is at y = surface."""
        t = self.frames[which].copy()
        t[1, 3] = surface
        return t

    def read(self, body: Body, pose: np.ndarray, surfaces, forces, twists=(0.0, 0.0), noise: bool = True) -> list[Touch]:
        """pose = body in the gripper base frame; surfaces = y of both gels; forces = force of the body on each gel (x, y, z); twists = its moments about y."""
        out = []
        for i, sensor in enumerate(self.sensors):
            t = self.frame(i, surfaces[i])
            u, v, n = t[:3, :3].T
            f = np.asarray(forces[i], float)
            skin = sensor.press(body.gap(np.linalg.inv(t) @ pose, sensor), -f @ n, (f @ u, f @ v), twists[i] * np.cross(u, v)[1])
            raw = sensor.raw(skin, noise)
            out.append(Touch(raw, sensor.straight(raw), skin))
        return out


def grip_springs(plug_z: float, grip: float, device="cpu") -> tuple[dict, float]:
    """Gel stiffness under the gripped plug [N/mm, N mm/rad] and height of the middle of the contact in the gripper base frame [mm]."""
    f, body, pose = Fingers(device), Body(*housing(), device), np.eye(4)
    pose[2, 3] = plug_z
    sensor, t = f.sensors[0], f.frame(0, -OVERMOLD[1] / 2)
    gap = body.gap(np.linalg.inv(t) @ pose, sensor)
    p = sensor.gel.touch(gap, grip)
    middle = float((p * sensor.gel.u).sum() / p.sum())
    return sensor.gel.springs(p, gap), float((t @ (middle, sensor.c["size"][1] / 2, 0, 1))[2])
