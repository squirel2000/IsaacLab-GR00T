"""Pure CPU geometry and RGB-D serialization for S4 visibility measurement."""
import json
from pathlib import Path
import numpy as np


def parse_heights(text):
    heights=[float(s) for s in text.split(',')]
    if not heights or any(not np.isfinite(h) or h < 5 or h > 80 for h in heights):
        raise ValueError('audit heights must be finite, 5..80 mm above the face')
    if len(set(heights)) != len(heights):
        raise ValueError('audit heights must be unique')
    return sorted(heights, reverse=True)


def opening_projection(points_world, K, position_world, rotation_camera_to_world, opening_axes_world):
    """ROS optical frame, +Z forward. Local projection Jacobian includes foreshortening."""
    points=np.asarray(points_world);R=np.asarray(rotation_camera_to_world);K=np.asarray(K)
    camera=(points-np.asarray(position_world))@R
    front=camera[:,2]>0
    center=camera.mean(axis=0);x,y,z=center
    if z <= 0 or not front.any():
        return dict(px_per_mm_min=0.,px_per_mm_axes=[0.,0.],pixel_bbox=None,projected_points=0)
    uv=camera[front,:2]/camera[front,2,None]@K[:2,:2].T+K[:2,2]
    J=np.array([[K[0,0]/z,0,-K[0,0]*x/z**2],[0,K[1,1]/z,-K[1,1]*y/z**2]])
    A=J@R.T@np.asarray(opening_axes_world)[:,:2]/1000
    scales=np.linalg.norm(A,axis=0)
    return dict(px_per_mm_min=float(np.linalg.svd(A,compute_uv=False).min()),px_per_mm_axes=scales.tolist(),
        pixel_bbox=[uv.min(axis=0).tolist(),uv.max(axis=0).tolist()],projected_points=int(front.sum()))


def save_camera(directory, name, rgb, depth, K, position, R, points, axes):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    # Raw RGB retains the sensor dtype/channels; depth is optical-axis metres.
    np.savez_compressed(directory/f'{name}_rgbd.npz',rgb=rgb,depth_m=depth,intrinsics=K,
        camera_to_world=np.block([[R,np.asarray(position)[:,None]],[np.zeros((1,3)),np.ones((1,1))]]))
    from PIL import Image
    Image.fromarray(np.asarray(rgb)[...,:3].astype(np.uint8)).save(directory/f'{name}_rgb.png')
    metadata=dict(intrinsics=np.asarray(K).tolist(),position_world_m=np.asarray(position).tolist(),
        rotation_camera_to_world_ros=np.asarray(R).tolist(),depth_convention='optical Z metres; ROS +X right +Y down +Z forward',
        **opening_projection(points,K,position,R,axes))
    (directory/f'{name}_calibration.json').write_text(json.dumps(metadata,indent=2)+'\n')
    return metadata


def audit_poses(spec):
    """Hole-frame tip offsets (mm); side-only or legacy heights plus side."""
    tokens = spec.split(',')
    side = 'side' in tokens
    heights = [t for t in tokens if t != 'side']
    poses = [dict(name=f'hover_{h:g}mm', x_mm=0., y_mm=0., height_mm=h)
             for h in (parse_heights(','.join(heights)) if heights else [])]
    if side:
        for height in (5., 3.):
            for radius in (8., 10.):
                for axis, sign in [('x', 1), ('x', -1), ('y', 1), ('y', -1)]:
                    poses.append(dict(name=f'side_{axis}{sign*radius:+g}_h{height:g}mm',
                        x_mm=sign*radius if axis == 'x' else 0.,
                        y_mm=sign*radius if axis == 'y' else 0., height_mm=height))
    if not poses:
        raise ValueError('audit requires heights or side')
    return poses


def plane_clearance(vertices, fixture_vertices, normal):
    """Conservative Euclidean separation bound via a supporting fixture plane."""
    normal = np.asarray(normal) / np.linalg.norm(normal)
    gap = float(np.min(np.asarray(vertices) @ normal) - np.max(np.asarray(fixture_vertices) @ normal))
    if gap < .001:
        raise RuntimeError(f'audit fixture clearance {gap*1000:.3f} mm < 1 mm')
    return gap


def lowest_face_contour(vertices_body, samples=256):
    """Uniform arc-length sampling of the convex CAD lowest-face boundary."""
    from scipy.spatial import ConvexHull
    v = np.asarray(vertices_body)
    face = v[v[:, 2] <= v[:, 2].min() + 1e-6]
    xy = np.unique(face[:, :2], axis=0)
    polygon = xy[ConvexHull(xy).vertices]
    edges = np.roll(polygon, -1, axis=0) - polygon
    lengths = np.linalg.norm(edges, axis=1)
    cumulative = np.r_[0., np.cumsum(lengths)]
    distances = np.arange(samples) * cumulative[-1] / samples
    idx = np.searchsorted(cumulative[1:], distances, side='right')
    points = polygon[idx] + edges[idx] * ((distances-cumulative[idx])/lengths[idx])[:, None]
    return np.c_[points, np.full(samples, face[:, 2].min())]


def contour_visibility(points, depth, K, position, R, tol=.00025):
    """Depth-tested contour fraction; denominator includes off-image samples."""
    camera = (np.asarray(points)-position) @ R
    visible = in_view = 0
    height, width = depth.shape
    for x, y, z in camera:
        if z <= 0:
            continue
        u, v = K[0, 0]*x/z+K[0, 2], K[1, 1]*y/z+K[1, 2]
        if not (0 <= u < width and 0 <= v < height):
            continue
        in_view += 1
        d = depth[int(v), int(u)]
        visible += int(np.isfinite(d) and abs(d-z) < tol)
    return dict(n=len(camera), in_view=in_view, visible=visible,
        visible_frac=visible/max(1, len(camera)), in_view_frac=in_view/max(1, len(camera)),
        depth_tolerance_m=tol, definition='256 uniform arc-length samples of body-fixed CAD lowest-face convex contour')
