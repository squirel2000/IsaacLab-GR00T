"""Offline RGB-D HDMI pose estimation. Poses and optical Z are in millimetres.

The camera pose maps ROS optical coordinates to world. Pixel centres are at
(column + 0.5, row + 0.5), as in the F2b depth-edge registration check.
"""
from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


HALF_TURN = np.diag([-1., -1., 1., 1.])
KEYED_COST_RATIO = 1.25


def _keyed_choice(nominal, flipped, name, diagnostics):
    # Compare the same observations in both hypotheses. A failed score is
    # missing evidence and cannot be used as a vote for the other hypothesis.
    costs = np.array([nominal, flipped])
    supported = np.isfinite(costs).all() and (costs >= 0).all() and costs.max() > 0
    if supported:
        low, high = np.sort(costs)
        margin = high / max(low, np.finfo(float).eps)
        ratio = flipped / max(nominal, np.finfo(float).eps)
    else:
        margin = ratio = np.nan
    chosen = int(flipped < nominal) if margin >= KEYED_COST_RATIO else None
    if diagnostics is not None:
        diagnostics.update({
            f"{name}_nominal_cost": float(nominal),
            f"{name}_flipped_cost": float(flipped),
            f"{name}_flip_cost_ratio": float(ratio),
            f"{name}_keyed_margin": float(margin),
            f"{name}_chosen_flip": np.nan if chosen is None else chosen,
        })
    if chosen is None:
        raise ValueError(f"keyed_orientation_ambiguous: {name}")
    return chosen


def _robust_cost(residual, scale):
    return float(np.mean(np.hypot(scale, residual) - scale) * scale)


@dataclass
class Camera:
    rgb: np.ndarray
    depth: np.ndarray
    intrinsics: np.ndarray
    world_from_camera: np.ndarray

    @classmethod
    def load(cls, path):
        with np.load(path) as data:
            world = data["camera_to_world"].copy()
            world[:3, 3] *= 1000
            return cls(data["rgb"], data["depth"] * 1000, data["intrinsics"], world)

    def rays(self, pixels):
        return np.c_[pixels, np.ones(len(pixels))] @ np.linalg.inv(self.intrinsics).T

    def project(self, optical):
        return (optical @ self.intrinsics.T)[:, :2] / optical[:, 2, None]

    def world(self, optical):
        return transform(self.world_from_camera, optical)


@dataclass
class Geometry:
    hole: np.ndarray
    rim: np.ndarray
    tip: np.ndarray
    tip_offset: np.ndarray
    housing_x: float
    block_height: float
    housing_back_x: float

    @classmethod
    def load(cls, directory):
        directory = Path(directory)
        evidence = json.loads((directory / "s1c_geometry_evidence.json").read_text())
        assets = json.loads((directory / "s1c_asset_geometry.json").read_text())
        block = np.concatenate([mesh["points"] for mesh in assets["HDMISlot"]]) * 1000
        lo, hi = block.min(axis=0), block.max(axis=0)
        rim = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
        plug = np.concatenate([mesh["points"] for mesh in assets["HDMI"]]) * 1000
        return cls(np.array(evidence["hole_polygon_mm"]), rim,
                   np.array(evidence["plug_polygon_mm"]),
                   np.r_[evidence["tip_centroid_local_mm"][:2], 0.0], plug[:, 0].max(),
                   hi[2] - lo[2], plug[:, 0].min())


def pose(rotation, position):
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = rotation, position
    return matrix


def transform(matrix, points):
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def flat(xy):
    return np.c_[xy, np.zeros(len(xy))]


def nominal_plug_in_camera(mount):
    """Use the fixed optical calibration and the geometric grasp command.

    In the stock Franka setup the grip centre is 131 mm along hand +Z.
    The nominal grasp is 12 mm above the plug base with plug +Z opposing hand +Z.
    """
    hand_from_plug = pose(np.diag([1., -1., -1.]), [0, 0, 143])
    return np.linalg.solve(mount, hand_from_plug)


def pixel_grid(shape):
    y, x = np.indices(shape)
    return np.stack([x + 0.5, y + 0.5], axis=-1)


def rim_plane(camera, block_height):
    """Find the dominant elevated plane among orange fixture pixels."""
    grid = pixel_grid(camera.depth.shape)
    rays = camera.rays(grid.reshape(-1, 2)).reshape(*grid.shape[:2], 3)
    valid = np.isfinite(camera.depth) & (camera.depth > 0)
    cloud = camera.world((rays * np.where(valid, camera.depth, 0)[..., None]).reshape(-1, 3))
    cloud = cloud.reshape(*grid.shape[:2], 3)
    r, g, b = camera.rgb.astype(float).transpose(2, 0, 1)
    orange = (r - g > 12) & (g - b > 10)
    height = cloud[:, :, 2]
    # The bench is near world Z=0. Leave a CAD-scaled margin against noisy
    # bench pixels, which can outnumber the pixels on the raised fixture.
    low, high = 0.6 * block_height, 3 * block_height
    usable = valid & orange & (height > low) & (height < high)
    counts, bins = np.histogram(height[usable], bins=np.arange(low, high + .25, .25))
    peak = bins[np.argmax(counts)] + 0.125
    inliers = usable & (abs(height - peak) < 1.6)
    if inliers.sum() < 100:
        raise ValueError("insufficient elevated socket-plane support")
    points = cloud[inliers][::3]
    centre = np.median(points, axis=0)
    x, y, z = (points - centre).T
    design = np.column_stack((x, y, np.ones(len(x))))
    # IRLS with a narrow robust kernel to downweight wall and mixed edge depths.
    coefficients = np.zeros(3)
    for _ in range(5):
        weights = 1 / np.sqrt(1 + ((design @ coefficients - z) / 0.45) ** 2)
        coefficients = np.linalg.lstsq(design * weights[:, None], z * weights, rcond=None)[0]
    a, b, c = coefficients
    normal = np.array([-a, -b, 1.])
    normal /= np.linalg.norm(normal)
    x_axis = np.array([1., 0., a])
    x_axis /= np.linalg.norm(x_axis)
    plane = pose(np.column_stack((x_axis, np.cross(normal, x_axis), normal)), centre + [0, 0, c])
    distance = (cloud - plane[:3, 3]) @ normal
    support = usable & (abs(distance) < 1.2)
    return plane, distance, support, grid, cloud


def edge_pairs(grid, first, second, gray, snap_rgb=False):
    """Pixel midpoints between distinct surfaces, with a measured RGB contrast."""
    pixels, contrast = [], []
    for a, b in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1, :], np.s_[1:, :])):
        mask = (first[a] & second[b]) | (second[a] & first[b])
        midpoint = (grid[a][mask] + grid[b][mask]) * 0.5
        direction = grid[b][mask] - grid[a][mask]
        strength = abs(gray[a] - gray[b])
        if snap_rgb:
            # Follow a clear color boundary within two pixels of the depth transition.
            y, x = np.nonzero(mask)
            shifts = np.arange(-2, 3)
            rows = np.clip(y[:, None] + direction[:, 1, None].astype(int) * shifts, 0, strength.shape[0] - 1)
            cols = np.clip(x[:, None] + direction[:, 0, None].astype(int) * shifts, 0, strength.shape[1] - 1)
            scores = strength[rows, cols]
            best = scores.argmax(axis=1)
            peak = scores[np.arange(len(x)), best]
            midpoint += direction * np.where(peak > 20, shifts[best], 0)[:, None]
        pixels.append(midpoint)
        contrast.append(strength[mask])
    return np.concatenate(pixels), np.concatenate(contrast)


def segment_vectors(points, starts, ends):
    """Point-minus-closest-point vectors for a polyline in the image."""
    direction = ends - starts
    offset = points[:, None, :] - starts
    fraction = np.clip(np.sum(offset * direction, axis=-1) / np.sum(direction**2, axis=-1), 0, 1)
    delta = offset - fraction[..., None] * direction
    return delta[np.arange(len(points)), np.argmin(np.sum(delta**2, axis=-1), axis=1)]


def _inside_polygon(samples, polygon):
    """Even/odd membership with half-open crossings at edges and vertices."""
    x, y = samples.T
    inside = np.zeros(len(samples), dtype=bool)
    for p, q in zip(polygon, np.roll(polygon, -1, axis=0)):
        if p[1] != q[1]:
            crossing = (p[1] > y) != (q[1] > y)
            at_x = p[0] + (y - p[1]) * (q[0] - p[0]) / (q[1] - p[1])
            inside ^= crossing & (x < at_x)
    return inside


def _aperture_costs(polygons, grid, dist, valid, available, *, concave_mask=False):
    corners = np.vstack(polygons)
    lo = np.maximum(np.floor(corners.min(axis=0)).astype(int), 0)
    hi = np.minimum(np.ceil(corners.max(axis=0)).astype(int), dist.shape[::-1])
    crop = np.s_[lo[1]:hi[1], lo[0]:hi[0]]
    samples = grid[crop].reshape(-1, 2)
    masks = []
    for polygon in polygons:
        if concave_mask:
            inside = _inside_polygon(samples, polygon)
        else:
            edges = np.roll(polygon, -1, axis=0) - polygon
            offsets = samples[:, None, :] - polygon
            cross = edges[:, 0] * offsets[..., 1] - edges[:, 1] * offsets[..., 0]
            inside = (cross >= 0).all(axis=1) | (cross <= 0).all(axis=1)
        masks.append(inside.reshape(dist[crop].shape))
    observed_top = valid[crop] & (abs(dist[crop]) < .8)
    observed_recess = valid[crop] & (dist[crop] < -1.2)
    evidence = (masks[0] != masks[1]) & available[crop] & (observed_top | observed_recess)
    if evidence.sum() < 12:
        return np.ones(2)
    return np.array([1 + np.count_nonzero((mask != observed_recess) & evidence) for mask in masks])


def fit_opening(camera, geometry, *, diagnostics=None, keyed="decide", concave_mask=False):
    """Fit an opening, deciding its keyed orientation or using the nominal prior."""
    if keyed not in ("decide", "prior"):
        raise ValueError(f"unknown keyed mode: {keyed!r}")
    return _fit_opening(camera, geometry, diagnostics, keyed=keyed, concave_mask=concave_mask)


def _fit_opening(camera, geometry, diagnostics, known_flip=None, *, keyed="decide", concave_mask=False):
    plane, dist, support, grid, cloud = rim_plane(camera, geometry.block_height)
    optical_from_plane = np.linalg.solve(camera.world_from_camera, plane)
    rays = camera.rays(grid[support])
    normal = optical_from_plane[:3, 2]
    z = (normal @ optical_from_plane[:3, 3]) / (rays @ normal)
    xy = transform(np.linalg.inv(optical_from_plane), rays * z[:, None])[:, :2]
    # Anchor the far boundary. The wrist image can crop the near side of the block.
    lo, hi = np.percentile(xy, [2, 98], axis=0)
    initial = np.r_[0.5 * (lo + hi), 0.]
    if abs(normal[2]) > 0.7:
        initial[0] = hi[0] - geometry.rim[:, 0].max()
    gray = cv2.cvtColor(camera.rgb, cv2.COLOR_RGB2GRAY).astype(float)
    # Suppress isolated depth spikes before finding plane-to-recess transitions.
    valid = np.isfinite(camera.depth) & (camera.depth > 0)
    filtered = cv2.medianBlur(np.where(valid, dist, -30).astype(np.float32), 3)
    top = valid & (abs(filtered) < 0.8)
    below = (filtered < -0.8) | ~valid
    # Pixels raised above the plane cannot vote for opening or block edges.
    available = cv2.dilate((filtered > 2.5).astype(np.uint8), np.ones((3, 3), np.uint8)) == 0
    grazing = abs(normal[2]) < 0.3
    pixels, contrast = edge_pairs(grid, top & available, below & available, gray, snap_rgb=grazing)
    if len(pixels) < 12:
        raise ValueError("insufficient socket boundary support")

    def in_plane(params):
        return pose(Rotation.from_euler("z", params[2]).as_matrix(), [*params[:2], 0])

    def perimeter(params, polygon):
        return camera.project(transform(optical_from_plane @ in_plane(params), flat(polygon)))

    def vectors(selected, polygon):
        return segment_vectors(selected, polygon, np.roll(polygon, -1, axis=0))

    def select(params, polygon, radius):
        distance = np.linalg.norm(vectors(pixels, perimeter(params, polygon)), axis=1)
        mask = distance < radius
        return pixels[mask], (0.6 + 0.4 * np.minimum(contrast[mask] / 25, 1))

    def outer_residual(params):
        return (vectors(outer, perimeter(params, geometry.rim)) * outer_weight[:, None]).ravel()

    outer, outer_weight = select(initial, geometry.rim, 22)
    if len(outer) < 12:
        raise ValueError("insufficient outer rim support")
    seed = least_squares(outer_residual, initial, loss="soft_l1", f_scale=1.2).x
    outer, outer_weight = select(seed, geometry.rim, 3.5)
    inner, inner_weight = select(seed, geometry.hole, 5)
    if len(outer) < 12:
        raise ValueError("socket perimeter fit diverged")

    # The grazing head view exposes the vertical +X face. Its depth localizes
    # along the short axis even when a top-plane pixel subtends >1 mm there.
    wall = np.empty((0, 3))
    rim_x = geometry.rim[:, 0].max()
    if grazing and optical_from_plane[:3, 0][2] < -0.7:
        wall_world = cloud[(dist < -2.5) & (dist > -10)]
        wall_plane = transform(np.linalg.inv(plane), wall_world)
        wall_local = transform(np.linalg.inv(in_plane(seed)), wall_plane)
        on_wall = (abs(wall_local[:, 0] - rim_x) < 5) & (abs(wall_local[:, 1]) < 19)
        wall = wall_plane[on_wall][::3]

    # Both fits use the same outer square and physical wall. Rotate only the
    # keyed aperture in this working frame and rotate the returned pose back.
    flipped_hole = -geometry.hole

    def fit(hole, edges, weights):
        def residual(params):
            wall_x = transform(np.linalg.inv(in_plane(params)), wall)[:, 0]
            inner_error = vectors(edges, perimeter(params, hole)) * weights[:, None]
            return np.r_[outer_residual(params), inner_error.ravel(), 3 * (wall_x - rim_x)]

        return least_squares(residual, seed, loss="soft_l1", f_scale=0.8).x

    if keyed == "decide" and known_flip is None:
        flipped_inner, flipped_weight = select(seed, flipped_hole, 5)
        nominal = fit(geometry.hole, inner, inner_weight)
        flipped = fit(flipped_hole, flipped_inner, flipped_weight)
        nominal_edges = np.linalg.norm(vectors(pixels, perimeter(nominal, geometry.hole)), axis=1)
        flipped_edges = np.linalg.norm(vectors(pixels, perimeter(flipped, flipped_hole)), axis=1)
        key_edges = (np.minimum(nominal_edges, flipped_edges) < 1.5) & (
            abs(nominal_edges - flipped_edges) > 1)
        costs = np.ones(2)
        if key_edges.sum() >= 12:
            costs += [np.minimum(distance[key_edges], 4).sum()
                      for distance in (nominal_edges, flipped_edges)]
        if not grazing:
            # At grazing incidence wall depth is not a reliable occupancy cue.
            # A common registration makes only the differing chamfers vote.
            registration = (nominal + flipped) / 2
            polygons = [perimeter(registration, hole) for hole in (geometry.hole, flipped_hole)]
            costs *= _aperture_costs(polygons, grid, dist, valid, available, concave_mask=concave_mask)
        chosen = _keyed_choice(*costs, "opening", diagnostics)
        fitted = (nominal, flipped)[chosen]
        if chosen:
            inner = flipped_inner
    else:
        # Use the nominal prior for coarse localization or the wrist's chosen
        # orientation for the paired head position check.
        chosen = 0 if keyed == "prior" else known_flip
        if chosen:
            inner, inner_weight = select(seed, flipped_hole, 5)
        fitted = fit(flipped_hole if chosen else geometry.hole, inner, inner_weight)
        if diagnostics is not None:
            if keyed == "prior":
                diagnostics["keyed_orientation"] = "prior_unverified"
            else:
                diagnostics["opening_chosen_flip"] = chosen
    hole = flipped_hole if chosen else geometry.hole

    if diagnostics is not None:
        diagnostics.update(
            plane_p90_mm=float(np.percentile(abs(dist[support]), 90)),
            outer_p90_px=float(np.percentile(np.linalg.norm(
                vectors(outer, perimeter(fitted, geometry.rim)), axis=1), 90)),
        )
        if not grazing:
            diagnostics["opening_p90_px"] = float(np.percentile(np.linalg.norm(
                vectors(inner, perimeter(fitted, hole)), axis=1), 90)) if len(inner) >= 12 else np.inf
    opening = plane @ in_plane(fitted)
    return opening @ HALF_TURN if chosen else opening


def tip_segments(contour):
    """Visible bottom edges and silhouette lines continuing up the end faces."""
    tips = flat(contour)
    ends = tips[[0, -1]] + [0, 0, 4]
    return np.vstack([tips[:-1], tips[[0, -1]]]), np.vstack([tips[1:], ends])


def fit_plug(camera, geometry, initial, *, diagnostics=None):
    """Fit the plug base in optical coordinates with silhouette and side-face depth."""
    grid = pixel_grid(camera.depth.shape)
    contour = geometry.tip[2:6]
    back_contour = -geometry.tip[:2]
    start, end = tip_segments(contour)
    back_start, back_end = tip_segments(back_contour)
    prior_start = camera.project(transform(initial, start))
    prior_end = camera.project(transform(initial, end))
    height, width = camera.depth.shape
    lower = np.maximum(np.floor(prior_start.min(axis=0) - 9).astype(int), 0)
    upper = np.minimum(np.ceil(np.maximum(prior_start.max(axis=0), prior_end.max(axis=0)) + [9, 22]).astype(int), [width, height])
    crop = np.s_[lower[1]:upper[1], lower[0]:upper[0]]
    grid = grid[crop]
    depth = camera.depth[crop]
    gray = cv2.cvtColor(camera.rgb[crop], cv2.COLOR_RGB2GRAY)
    cloud = camera.rays(grid.reshape(-1, 2)) * np.where(np.isfinite(depth), depth, 0).ravel()[:, None]
    local = transform(np.linalg.inv(initial), cloud).reshape(*depth.shape, 3)
    # Use proximity to the CAD nose as a proposal window. RGB rejects the bright fingers.
    foreground = ((gray < 145) & (depth > 0) & (local[..., 2] > -2.)
                  & (local[..., 2] < 7.) & (abs(local[..., 1]) < 8.5)
                  & (local[..., 0] > -2) & (local[..., 0] < 5.))
    # Require the other side of a silhouette edge to be farther (or strongly brighter).
    background = ~foreground & ((gray > 105) | (local[..., 2] < -2))
    all_pixels, contrast = edge_pairs(grid, foreground, background, gray.astype(float))
    near = np.linalg.norm(segment_vectors(all_pixels, prior_start, prior_end), axis=1) < 6
    back_near = np.linalg.norm(segment_vectors(all_pixels, camera.project(transform(initial, back_start)),
                                              camera.project(transform(initial, back_end))), axis=1) < 6
    all_weights = 0.65 + 0.35 * np.minimum(contrast / 100, 1)
    pixels, edge_weight = all_pixels[near], all_weights[near]
    if len(pixels) < 16:
        raise ValueError("insufficient plug silhouette support")
    interior = cv2.erode(foreground.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    interior &= (local[..., 2] > 1.0) & (local[..., 2] < 5.8)
    points = cloud[interior.ravel()]
    if len(points) < 20:
        raise ValueError("insufficient plug side-face support")
    housing = ((gray < 95) & (abs(local[..., 1]) < 4.3)
               & (local[..., 2] > 11.5) & (local[..., 2] < 16)
               & (abs(local[..., 0] - geometry.housing_x) < 2.5))
    housing_points = cloud[housing.ravel()]
    common = near | back_near

    def unpack(delta):
        rotation = initial[:3, :3] @ Rotation.from_rotvec(delta[3:] / 10).as_matrix()
        return pose(rotation, initial[:3, 3] + delta[:3])

    def model(contour, start, end, housing_x):
        sides = np.diff(contour, axis=0)
        normals = np.column_stack((sides[:, 1], -sides[:, 0]))
        normals /= np.linalg.norm(normals, axis=1)[:, None]

        def residual(delta, pixels, edge_weight):
            fitted = unpack(delta)
            edge = segment_vectors(pixels, camera.project(transform(fitted, start)),
                                   camera.project(transform(fitted, end)))
            inverse = np.linalg.inv(fitted)
            xy = transform(inverse, points)[:, :2]
            signed = ((xy[:, None, :] - contour[:-1]) * normals).sum(axis=-1).max(axis=1)
            # Convert surface mm to pixel scale for the densely sampled face pixels.
            weight = 6 * np.sqrt(len(pixels) / (len(points) + len(housing_points)))
            housing_error = transform(inverse, housing_points)[:, 0] - housing_x
            return np.r_[(edge * edge_weight[:, None]).ravel(), signed * weight, housing_error * weight]

        return residual

    nominal_model = model(contour, start, end, geometry.housing_x)
    flipped_model = model(back_contour, back_start, back_end, -geometry.housing_back_x)
    nominal = least_squares(nominal_model, np.zeros(6), args=(pixels, edge_weight),
                            loss="soft_l1", f_scale=0.65, max_nfev=75)
    common_args = all_pixels[common], all_weights[common]
    flipped = least_squares(flipped_model, np.zeros(6), args=common_args,
                            loss="soft_l1", f_scale=0.65, max_nfev=75)
    chosen = _keyed_choice(_robust_cost(nominal_model(nominal.x, *common_args), .65),
                           _robust_cost(flipped.fun, .65), "plug", diagnostics)
    fitted = flipped if chosen else nominal
    if chosen:
        pixels, edge_weight = common_args
    if diagnostics is not None:
        count = 2 * len(pixels)
        edges = fitted.fun[:count].reshape(-1, 2) / edge_weight[:, None]
        diagnostics["plug_p90_px"] = float(np.percentile(np.linalg.norm(edges, axis=1), 90))
    plug = unpack(fitted.x)
    return plug @ HALF_TURN if chosen else plug


def relative(opening, plug_tip):
    """Return [short mm, long mm, yaw deg, height mm] in the opening frame."""
    delta = np.linalg.solve(opening, plug_tip)
    yaw = np.degrees(np.arctan2(delta[1, 0], delta[0, 0]))
    return np.r_[delta[:2, 3], yaw, delta[2, 3]]


@dataclass
class Estimate:
    opening: np.ndarray
    plug_tip: np.ndarray
    head_opening: np.ndarray

    @property
    def relative(self):
        return relative(self.opening, self.plug_tip)


@dataclass
class AcceptedOpening:
    pose: np.ndarray
    flip: int
    source: str


class OpeningKeyTrack:
    """Registration state owned by one fixture pick and scoped to an attempt."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.attempt = None
        self.accepted = None

    def begin_attempt(self, attempt):
        if attempt != self.attempt:
            self.reset()
            self.attempt = attempt

    def accept(self, estimate, diagnostics, source):
        self.accepted = AcceptedOpening(estimate.opening.copy(),
                                        int(diagnostics["opening_chosen_flip"]), source)


def _tracked_opening(wrist, geometry, diagnostics, accepted, *, concave_mask=False):
    try:
        opening = fit_opening(wrist, geometry, diagnostics=diagnostics, concave_mask=concave_mask)
    except ValueError as error:
        if str(error) != "keyed_orientation_ambiguous: opening":
            raise
        opening = _fit_opening(wrist, geometry, diagnostics, known_flip=accepted.flip, concave_mask=concave_mask)
        diagnostics["opening_orientation_tracked"] = True
    if diagnostics["opening_chosen_flip"] != accepted.flip:
        raise ValueError("tracked opening key conflicts with fresh evidence")
    translation = float(np.linalg.norm(opening[:3, 3] - accepted.pose[:3, 3]))
    angle = float(np.degrees(Rotation.from_matrix(accepted.pose[:3, :3].T @ opening[:3, :3]).magnitude()))
    diagnostics.update(opening_continuity_mm=translation, opening_continuity_deg=angle)
    if translation > 2. or angle > 5.:
        raise ValueError("tracked opening continuity rejected")
    return opening


def estimate(wrist, head, geometry, initial_plug, *, diagnostics=None, accepted_opening=None, concave_mask=False):
    """Estimate world poses from the two RGB-D frames and a nominal camera-frame seed."""
    opening_diagnostics = {} if diagnostics is None else diagnostics
    if accepted_opening is None:
        opening = fit_opening(wrist, geometry, diagnostics=opening_diagnostics, concave_mask=concave_mask)
    else:
        opening = _tracked_opening(wrist, geometry, opening_diagnostics, accepted_opening, concave_mask=concave_mask)
    plug = wrist.world_from_camera @ fit_plug(wrist, geometry, initial_plug, diagnostics=diagnostics)
    plug[:3, 3] = transform(plug, geometry.tip_offset)
    head_diagnostics = None if diagnostics is None else {}
    head_opening = _fit_opening(head, geometry, head_diagnostics,
                               known_flip=opening_diagnostics["opening_chosen_flip"], concave_mask=concave_mask)
    if diagnostics is not None:
        diagnostics.update({f"head_{key}": value for key, value in head_diagnostics.items()})
    return Estimate(opening, plug, head_opening)
