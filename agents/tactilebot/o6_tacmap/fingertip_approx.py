"""Approximate curved fingertip surface from an O6 distal link mesh."""
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from .official import load_gen_tacmap


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def pad_normal_from_urdf(urdf_path, link_name: str) -> np.ndarray:
    """Pad-facing normal in the link frame, from the URDF joint chain (official helper).

    `--sensor-normal auto` picks the finger back for the O6 index (measured), so the normal is always derived here.
    """
    root = ET.parse(str(urdf_path)).getroot()
    normal = load_gen_tacmap()._urdf_pad_normal(root, link_name)
    if normal is None:
        raise ValueError(f"cannot derive a pad normal for link {link_name!r} from {urdf_path}")
    return _unit(normal)


def finger_axis(mesh: trimesh.Trimesh, pad_normal) -> np.ndarray:
    """Unit vector along the finger, pointing from the joint (link origin) toward the tip."""
    n = _unit(pad_normal)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    centroid = verts.mean(axis=0)
    _, vecs = np.linalg.eigh(np.cov((verts - centroid).T))
    axis = vecs[:, -1]                                   # largest variance = finger length
    axis = axis - (axis @ n) * n                         # keep it perpendicular to the pad normal
    axis = _unit(axis)
    if axis @ centroid < 0.0:                            # the link origin is the joint; the mesh extends toward the tip
        axis = -axis
    return axis


def crop_pad(mesh: trimesh.Trimesh, pad_normal, keep_ratio: float = 0.6, normal_dot_min: float = 0.2,
             min_faces: int = 20) -> trimesh.Trimesh:
    """Keep the pad-side faces in the distal `keep_ratio` of the finger length."""
    n = _unit(pad_normal)
    axis = finger_axis(mesh, n)
    along = np.asarray(mesh.vertices) @ axis
    lo, hi = float(along.min()), float(along.max())
    threshold = hi - keep_ratio * (hi - lo)
    keep = (np.asarray(mesh.face_normals) @ n >= normal_dot_min) & (np.asarray(mesh.triangles_center) @ axis >= threshold)
    if int(keep.sum()) < min_faces:
        raise ValueError(f"pad crop kept only {int(keep.sum())} faces (< {min_faces}); check the pad normal / keep_ratio")
    return mesh.submesh([np.flatnonzero(keep)], append=True)
