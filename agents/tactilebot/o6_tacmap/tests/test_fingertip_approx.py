import numpy as np
import pytest
import trimesh

from o6_tacmap import fingertip_approx as fa
from o6_tacmap import naming, paths


def _finger_box():
    """Synthetic finger: 20 x 12 x 40 mm, pad on +x, joint at the link origin, tip toward +z."""
    box = trimesh.creation.box(extents=(0.02, 0.012, 0.04))
    box.apply_translation((0.0, 0.0, 0.02))            # spans z in [0, 0.04]
    for _ in range(3):
        box = box.subdivide()
    return box


def test_finger_axis_points_from_joint_to_tip():
    axis = fa.finger_axis(_finger_box(), np.array([1.0, 0.0, 0.0]))
    assert np.allclose(np.linalg.norm(axis), 1.0)
    assert axis @ np.array([0.0, 0.0, 1.0]) > 0.99


def test_crop_pad_keeps_only_pad_side_faces_in_the_distal_part():
    mesh = _finger_box()
    normal = np.array([1.0, 0.0, 0.0])
    cropped = fa.crop_pad(mesh, normal, keep_ratio=0.6, normal_dot_min=0.2)
    assert len(cropped.faces) >= 20
    assert np.all(cropped.face_normals @ normal >= 0.2 - 1e-9)
    assert cropped.triangles_center[:, 2].min() >= 0.04 - 0.6 * 0.04 - 1e-9     # distal 60% only
    assert cropped.vertices[:, 0].min() > 0.009                                  # nothing from the back face


def test_crop_pad_rejects_degenerate_selection():
    with pytest.raises(ValueError):
        fa.crop_pad(_finger_box(), np.array([1.0, 0.0, 0.0]), keep_ratio=1e-6)


O6_RIGHT = paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf"
O6_LEFT = paths.O6_URDF_DIR / "left/linkerhand_o6_left.urdf"


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_o6_pad_normals_follow_the_urdf_chain_and_mirror_left_right():
    cfg = naming.load_config()
    r_idx = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "index", cfg))
    l_idx = fa.pad_normal_from_urdf(O6_LEFT, naming.link_name("left", "index", cfg))
    r_th = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "thumb", cfg))
    l_th = fa.pad_normal_from_urdf(O6_LEFT, naming.link_name("left", "thumb", cfg))
    assert r_idx @ np.array([1.0, 0.0, 0.0]) > 0.98          # index pad faces +x (measured 0.99, 0, 0.142)
    assert l_idx @ np.array([1.0, 0.0, 0.0]) > 0.98
    assert r_th @ np.array([0.0, 1.0, 0.0]) > 0.98           # right thumb pad faces +y
    assert l_th @ np.array([0.0, -1.0, 0.0]) > 0.98          # left thumb mirrored


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_o6_four_finger_meshes_are_identical_and_crop_is_usable():
    cfg = naming.load_config()
    meshes = {f: trimesh.load(paths.O6_URDF_DIR / "right/meshes" / cfg["mesh_for"][f])
              for f in ("index", "middle", "ring", "little")}
    for f in ("middle", "ring", "little"):
        assert np.allclose(meshes["index"].vertices, meshes[f].vertices), f
        assert len(meshes["index"].faces) == len(meshes[f].faces)
    n = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "index", cfg))
    cropped = fa.crop_pad(meshes["index"], n, **cfg["crop"])
    assert len(cropped.faces) >= 500


def _fk_tip_shift_toward(urdf_path, link_name, normal_link):
    """Independent physical check: flexing the finger chain to mid-limit must move the tip toward the pad normal."""
    import xml.etree.ElementTree as ET

    root = ET.parse(str(urdf_path)).getroot()
    parent_of = {}
    for j in root.findall("joint"):
        parent_of[j.find("child").get("link")] = j

    def rot(rpy):
        r, p, y = rpy
        cx, sx, cy, sy, cz, sz = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
        return np.array([[cz*cy, cz*sy*sx - sz*cx, cz*sy*cx + sz*sx], [sz*cy, sz*sy*sx + cz*cx, sz*sy*cx - cz*sx],
                         [-sy, cy*sx, cy*cx]])

    def axis_rot(a, q):
        a = np.asarray(a, float) / np.linalg.norm(a)
        K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
        return np.eye(3) + np.sin(q) * K + (1 - np.cos(q)) * K @ K

    chain, cur = [], link_name
    while cur in parent_of:
        chain.append(parent_of[cur]); cur = parent_of[cur].get("link") if False else parent_of[cur].find("parent").get("link")
    chain.reverse()

    def tip(mid):
        T = np.eye(4)
        for j in chain:
            o = j.find("origin")
            xyz = np.fromstring(o.get("xyz", "0 0 0"), sep=" ") if o is not None else np.zeros(3)
            rpy = np.fromstring(o.get("rpy", "0 0 0"), sep=" ") if o is not None else np.zeros(3)
            M = np.eye(4); M[:3, :3] = rot(rpy); M[:3, 3] = xyz
            if mid and j.get("type") == "revolute":
                lim = j.find("limit"); q = 0.5 * (float(lim.get("lower")) + float(lim.get("upper")))
                R = np.eye(4); R[:3, :3] = axis_rot(np.fromstring(j.find("axis").get("xyz"), sep=" "), q); M = M @ R
            T = T @ M
        return T

    t0, t1 = tip(False), tip(True)
    shift_base = t1[:3, 3] - t0[:3, 3]
    n_base = t0[:3, :3] @ np.asarray(normal_link, float)        # pad normal expressed in the base frame at q = 0
    return float(shift_base @ n_base)


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_pad_side_is_the_flex_side_on_both_hands():
    cfg = naming.load_config()
    for side, urdf in (("right", O6_RIGHT), ("left", O6_LEFT)):
        for finger in ("thumb", "index"):
            link = naming.link_name(side, finger, cfg)
            n = fa.pad_normal_from_urdf(urdf, link)
            assert _fk_tip_shift_toward(urdf, link, n) > 0.0, (side, finger)
            assert _fk_tip_shift_toward(urdf, link, -n) < 0.0                        # the check can fail
