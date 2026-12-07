"""Analytic RGB-D renders of the CAD sections, without a simulator."""
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates.vision_rel_pose import Camera, Geometry, estimate, flat, pose, relative, transform


@pytest.fixture(scope="module")
def geometry():
    skill = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
    return Geometry.load(skill)


def look_at(position, target):
    forward = np.subtract(target, position, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    right /= np.linalg.norm(right)
    return pose(np.column_stack([right, np.cross(forward, right), forward]), position)


def polygon_planes(polygon):
    """Outward 2D normals and offsets for a convex polygon in either order."""
    edges = np.roll(polygon, -1, axis=0) - polygon
    normals = edges[:, [1, 0]] * [1, -1]
    if np.any(np.sum(normals * (polygon.mean(axis=0) - polygon), axis=1) > 1e-5):
        normals = -normals
    return normals, np.sum(normals * polygon, axis=1)


def extruded_polygon(rays, camera, object_pose, xy, bottom, top):
    """Optical depth of the first intersection with a convex CAD extrusion."""
    polygon_normals, offsets = polygon_planes(xy)
    normals = np.vstack([flat(polygon_normals), [0, 0, -1], [0, 0, 1]])
    offsets = np.r_[offsets, -bottom, top]
    object_from_camera = np.linalg.solve(object_pose, camera)
    origin = object_from_camera[:3, 3]
    direction = rays @ object_from_camera[:3, :3].T
    rates = direction @ normals.T
    with np.errstate(divide="ignore", invalid="ignore"):
        hit = (offsets - normals @ origin) / rates
    near = np.where(rates < 0, hit, -np.inf).max(axis=1)
    far = np.where(rates > 0, hit, np.inf).min(axis=1)
    return np.where((far >= near) & (near > 0), near, np.inf)


def render(camera_pose, geometry, opening, plug, occlusion):
    k = np.array([[346.4, 0, 240], [0, 346.4, 135], [0, 0, 1]])
    y, x = np.indices((270, 480))
    camera = Camera(None, None, k, camera_pose)
    rays = camera.rays(np.c_[x.ravel() + .5, y.ravel() + .5])
    world_vectors = rays @ camera_pose[:3, :3].T
    with np.errstate(divide="ignore", invalid="ignore"):
        ground = -camera_pose[2, 3] / world_vectors[:, 2]
    depth = np.where(ground > 0, ground, np.inf)
    rgb = np.full((len(rays), 3), [220, 170, 135], dtype=np.uint8)

    block = extruded_polygon(rays, camera_pose, opening, geometry.rim, -12.5, 0)
    has_block = np.isfinite(block)
    hit = camera.world(rays[has_block] * block[has_block, None])
    local = transform(np.linalg.inv(opening), hit)
    normals, offsets = polygon_planes(geometry.hole)
    inside = (local[:, :2] @ normals.T <= offsets + 1e-6).all(axis=1)
    has_block[has_block] = ~inside
    depth[has_block] = block[has_block]
    rgb[has_block] = [218, 149, 88]
    slot = np.isfinite(block) & ~has_block
    rgb[slot] = [58, 25, 9]

    nose = extruded_polygon(rays, camera_pose, plug, geometry.tip, 0, 10)
    housing = np.array([[-4.237, -8], [geometry.housing_x, -8],
                        [geometry.housing_x, 8], [-4.237, 8]])
    shell = extruded_polygon(rays, camera_pose, plug, housing, 10, 30)
    front = np.minimum(nose, shell)
    visible = front < depth
    depth[visible], rgb[visible] = front[visible], [31, 22, 18]
    if occlusion:
        finger_shape = np.array([[-2, -2], [2, -2], [2, 2], [-2, 2]])
        finger = opening @ pose(np.eye(3), [-3, 5.3, 4])
        hit = extruded_polygon(rays, camera_pose, finger, finger_shape, 0, 2)
        closer = hit < depth
        depth[closer], rgb[closer] = hit[closer], [160, 151, 147]
    camera.depth = depth.reshape(270, 480).astype(np.float32)
    camera.rgb = rgb.reshape(270, 480, 3)
    return camera


@pytest.mark.parametrize("yaw, tilt, occlusion", [(1.7, .8, False), (-2.4, -1.2, True)])
def test_cad_projection_recovers_relative_offsets(geometry, yaw, tilt, occlusion):
    opening = pose(Rotation.from_euler("z", yaw, degrees=True).as_matrix(), [3.2, -1.1, 14.5])
    plug = opening @ pose(Rotation.from_euler("yz", [tilt, 1.8], degrees=True).as_matrix(),
                          [-11.2, .8, 5.8])
    wrist_pose = look_at([34, -.6, 101], [19, -.6, 15])
    head_pose = look_at([196, 10, 66], [4, 0, 65])
    wrist = render(wrist_pose, geometry, opening, plug, occlusion)
    head = render(head_pose, geometry, opening, plug, False)
    seed = np.linalg.solve(wrist_pose, plug @ pose(
        Rotation.from_euler("xyz", [1.3, -1.8, -2.1], degrees=True).as_matrix(), [.4, -.6, .45]))
    fitted = estimate(wrist, head, geometry, seed)
    tip = plug @ pose(np.eye(3), geometry.tip_offset)
    error = fitted.relative - relative(opening, tip)
    assert np.all(np.abs(error) < [.3, .3, 1., .45]), error
    assert np.linalg.norm(fitted.head_opening[:3, 3] - opening[:3, 3]) < 1.
    assert np.linalg.norm(fitted.opening[:3, 3] - opening[:3, 3]) < .3


def test_relative_uses_opening_axes_and_signed_height():
    opening = pose(Rotation.from_euler("xyz", [2, -3, 32], degrees=True).as_matrix(), [30, 80, 100])
    tip = opening @ pose(Rotation.from_euler("z", -4, degrees=True).as_matrix(), [.25, -.7, -2.2])
    np.testing.assert_allclose(relative(opening, tip), [.25, -.7, -4, -2.2], atol=1e-12)
