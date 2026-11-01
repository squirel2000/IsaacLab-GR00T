import numpy as np
import pytest
import trimesh

from o6_tacmap import gen_assets, naming, paths


def _pad_mesh():
    box = trimesh.creation.box(extents=(0.02, 0.012, 0.04))
    box.apply_translation((0.0, 0.0, 0.02))
    return box


def test_sample_maps_on_a_flat_pad_has_exact_geometry():
    points_mm, normals, hit_rate = gen_assets.sample_maps(_pad_mesh(), np.array([1.0, 0.0, 0.0]),
                                                          native_resolution=240, min_hit_rate=0.9)
    assert points_mm.shape == (240, 240, 3) and points_mm.dtype == np.float32
    assert normals.shape == (240, 240, 3) and normals.dtype == np.float32
    assert hit_rate > 0.99
    assert np.allclose(points_mm[..., 0], 10.0, atol=1e-3)               # +x face of the 20 mm box is at x = 10 mm
    assert np.allclose(normals.reshape(-1, 3).mean(axis=0), [-1.0, 0.0, 0.0], atol=1e-3)   # official normals face inward


def test_sample_maps_refuses_a_low_hit_rate():
    sheet = trimesh.Trimesh(vertices=[[0, -0.01, 0], [0, 0.01, 0], [0, 0, 0.02]], faces=[[0, 1, 2]])
    with pytest.raises(RuntimeError):
        gen_assets.sample_maps(sheet, np.array([1.0, 0.0, 0.0]), native_resolution=240, min_hit_rate=0.99)


O6_RIGHT = paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf"


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_build_group_on_the_real_o6_index_and_thumb(tmp_path):
    cfg = naming.load_config()
    for side in ("right", "left"):
        for group in ("four", "thumb"):
            entry = gen_assets.build_group(side, group, cfg, tmp_path)
            stem = naming.group_stem(side, group)
            assert entry["stem"] == stem and entry["hit_rate"] >= cfg["min_hit_rate"]
            pts = np.load(tmp_path / f"{stem}_point.npy")
            nrm = np.load(tmp_path / f"{stem}_normal.npy")
            assert pts.shape == (240, 240, 3) and nrm.shape == (240, 240, 3)
            pad_n = np.asarray(entry["pad_normal"])
            assert (pts.reshape(-1, 3) / 1000.0 @ pad_n).mean() > 0.0
            assert (nrm.reshape(-1, 3) @ pad_n).mean() < 0.0
            assert (tmp_path / "cropped" / f"{stem}.obj").is_file()
