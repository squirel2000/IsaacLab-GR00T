"""Shape of a body above the gel, by casting rays from the back plate of the gel. mm.

Gel frame: origin at the corner of the undeformed surface, x = u (cable side to tip), y = v, z = out of the finger.
"""
import numpy as np
import torch
import warp as wp

from hdmi_env.sensors.gel import CELL

REACH = 10.0  # mm above the gel


@wp.kernel(enable_backward=False)
def _cast(mesh: wp.uint64, pose: wp.mat44, back: float, cell: float, gap: wp.array2d[wp.float32]):
    i, j = wp.tid()
    start = wp.vec3((wp.float32(i) + 0.5) * cell, (wp.float32(j) + 0.5) * cell, -back)
    hit = wp.mesh_query_ray(mesh, wp.transform_point(pose, start), wp.transform_vector(pose, wp.vec3(0.0, 0.0, 1.0)), back + wp.float32(REACH))
    gap[i, j] = wp.where(hit.result, hit.t - back, wp.inf)


class Body:
    """A closed surface that can touch the gel."""

    def __init__(self, vertices, faces, device="cpu"):
        self.device = wp.get_device(device)
        self.mesh = wp.Mesh(wp.array(np.asarray(vertices, np.float32), dtype=wp.vec3, device=self.device),
                            wp.array(np.asarray(faces, np.int32).ravel(), dtype=wp.int32, device=self.device))

    def gap(self, body_in_gel: np.ndarray, sensor) -> torch.Tensor:
        """Height of the body over every gel cell, inf where there is none. Negative = inside the undeformed gel."""
        out = wp.empty(sensor.gel.shape, dtype=wp.float32, device=self.device)
        pose = wp.mat44(*np.linalg.inv(body_in_gel).astype(np.float32).ravel())
        wp.launch(_cast, out.shape, [self.mesh.id, pose, sensor.c["thickness"], CELL], [out], device=self.device)
        wp.synchronize_device(self.device)  # PyTorch works on another stream
        return wp.to_torch(out)


def gel_frame(outward: int, sensor, tip_edge: float, mirrored: bool) -> np.ndarray:
    """Gel frame in the gripper base frame [mm]. outward = +1 for finger 1 (gel faces +y), -1 for finger 2; tip_edge = z of the gel edge at the tip."""
    length, width = sensor.c["size"]
    n, u = np.array([0, outward, 0.0]), np.array([0, 0, 1.0])
    v = np.cross(n, u) if mirrored else np.cross(u, n)
    t = np.eye(4)
    t[:3, :3], t[:3, 3] = np.stack((u, v, n), 1), u * (tip_edge - length) - v * width / 2
    return t
