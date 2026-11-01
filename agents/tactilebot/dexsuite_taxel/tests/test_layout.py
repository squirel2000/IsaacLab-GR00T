import json

import numpy as np
import pytest

from dexsuite_taxel import layout
from dexsuite_taxel.paths import CONFIG
import yaml


def _shape(**kw):
    base = dict(radius=0.009, straight_length=0.02, axis=[0, 0, 1.0], pad_dir=[1.0, 0, 0], base=[0, 0, 0])
    base.update(kw)
    return layout.FingertipShape(**base)


def test_keep_mask_has_52_cells_and_cuts_four_symmetric_corners():
    m = layout.keep_mask(8, 8, 2)
    assert m.shape == (8, 8) and int(m.sum()) == 52
    assert not m[0, 0] and not m[0, 1] and not m[1, 0]                    # corner cut, 3 cells
    assert m[0, 2] and m[2, 0] and m[3, 3]
    assert np.array_equal(m, m[::-1]) and np.array_equal(m, m[:, ::-1])


def test_tip_surface_lies_on_the_capsule_and_normals_point_outward():
    s = _shape()
    pts, nrm = layout.tip_surface(s, 8, 8, theta_span_deg=60.0, s_start_frac=0.2)
    assert pts.shape == (8, 8, 3) and nrm.shape == (8, 8, 3)
    axis = np.array([0, 0, 1.0])
    for i in range(8):
        for j in range(8):
            p, n = pts[i, j], nrm[i, j]
            assert abs(np.linalg.norm(n) - 1.0) < 1e-9
            if p @ axis <= s.straight_length + 1e-12:                    # cylinder part
                assert abs(np.linalg.norm(p - (p @ axis) * axis) - s.radius) < 1e-9
            else:                                                         # hemisphere part
                c = axis * s.straight_length
                assert abs(np.linalg.norm(p - c) - s.radius) < 1e-9
            assert n @ (p - (p @ axis) * axis if p @ axis <= s.straight_length else p - axis * s.straight_length) > 0


def test_pad_direction_is_the_centre_column_and_columns_are_symmetric():
    s = _shape(pad_dir=[0, 1.0, 0])
    pts, nrm = layout.tip_surface(s, 8, 8, 60.0, 0.2)
    centre = nrm[:, 3:5, :].mean(axis=1)
    assert np.all(centre[:4] @ np.array([0, 1.0, 0]) > 0.95)             # cylinder rows face the pad direction
    lat = np.cross([0, 0, 1.0], [0, 1.0, 0])
    assert np.allclose(pts[:, 0, :] @ lat, -(pts[:, 7, :] @ lat))        # symmetric about the pad plane


def test_official_npy_layout_roundtrips_the_taxel_grid_in_mm_with_inward_normals():
    s = _shape()
    pts, nrm = layout.tip_surface(s, 8, 8, 60.0, 0.2)
    p_mm, n_in = layout.to_official_npy(pts, nrm, native=72, step=9)
    assert p_mm.shape == (72, 72, 3) and p_mm.dtype == np.float32 and n_in.shape == (72, 72, 3)
    assert np.allclose(p_mm[::9, ::9], pts * 1000.0, atol=1e-4)
    assert np.allclose(n_in[::9, ::9], -nrm, atol=1e-6)


def test_to_official_npy_rejects_a_step_that_does_not_divide_native():
    pts, nrm = layout.tip_surface(_shape(), 8, 8, 60.0, 0.2)
    with pytest.raises(ValueError):
        layout.to_official_npy(pts, nrm, native=72, step=10)


def test_write_assets_produces_all_four_fingers_in_config_order(tmp_path):
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    info = layout.write_assets(cfg, tmp_path)
    assert [g["finger"] for g in info["fingers"]] == cfg["fingers"]
    for f in cfg["fingers"]:
        assert (tmp_path / f"taxel_{f}_point.npy").is_file() and (tmp_path / f"taxel_{f}_normal.npy").is_file()
    z = np.load(tmp_path / "taxel_layout.npz")
    assert z["mask"].shape == (8, 8) and int(z["mask"].sum()) == 52
    for f in cfg["fingers"]:
        assert z[f"{f}_points"].shape == (8, 8, 3) and z[f"{f}_normals_out"].shape == (8, 8, 3)
    assert json.loads((tmp_path / "manifest.json").read_text())["taxels_per_finger"] == 52


def test_pad_coords_separate_the_rows_along_the_finger_and_the_columns_around_it():
    s = _shape()
    pts, _ = layout.tip_surface(s, 8, 8, 157.5, 0.0)
    xy = layout.pad_coords(pts, s)
    assert xy.shape == (8, 8, 2)
    assert np.all(np.diff(xy[:, 0, 0]) > 0)                          # x grows along the finger from row 0 to row 7
    assert np.allclose(xy[3, :, 0], xy[3, 0, 0])                     # a row has one along-finger coordinate
    assert np.all(np.diff(xy[3, :, 1]) > 0)                          # y grows with the angle around the finger
    assert len({tuple(np.round(v, 6)) for v in xy.reshape(-1, 2)}) == 64   # every taxel has a distinct coordinate
