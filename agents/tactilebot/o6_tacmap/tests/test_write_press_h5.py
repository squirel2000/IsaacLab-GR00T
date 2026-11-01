import h5py
import numpy as np

from o6_tacmap import write_press_h5 as w


def _synthetic_npz(path, n=4, site="right_index_pad"):
    deltas = np.array([0.0, 0.001, 0.003, 0.006][:n])
    depth = np.zeros((n, 240, 240), np.float32)
    for i, d in enumerate(deltas):
        depth[i, 100:100 + 10 * (i + 1), 120:120 + 10 * (i + 1)] = d
    tacmap = np.clip(depth / 0.015 * 255, 0, 255).astype(np.uint8)
    mask = depth > 1e-4
    np.savez_compressed(path, deltas_m=deltas, depth_m=depth, tacmap=tacmap, contact_mask=mask,
                        site=site, robot_key="openarm_o6_tacmap", max_distance_m=0.015)


def test_written_file_has_the_official_tactile_layout(tmp_path):
    npz = tmp_path / "payloads_right_index.npz"
    _synthetic_npz(npz)
    out = w.write(npz, tmp_path / "out")
    with h5py.File(out, "r") as h:
        names = [n.decode() if isinstance(n, bytes) else str(n) for n in h["robot/tactile/meta/site_names"][:]]
        assert names == ["right_index_pad"]
        assert float(h["robot/tactile/meta/max_distance_m"][()]) == 0.015
        assert h["robot/tactile/tacmap/right_index_pad"].shape == (4, 240, 240)
        assert h["robot/tactile/tacmap/right_index_pad"].dtype == np.uint8          # the key path ACT-Tactile reads
        assert h["robot/tactile/distance_along_normal_m/right_index_pad"].shape == (4, 240, 240)
        assert h["robot/tactile/contact_mask/right_index_pad"].dtype == np.bool_
        assert h["time/sim_step"].shape == (4,)


def test_check_h5_reports_schema_and_values(tmp_path):
    npz = tmp_path / "payloads_right_index.npz"
    _synthetic_npz(npz)
    out = w.write(npz, tmp_path / "out")
    report = w.check_h5(out)
    assert report["sites"] == ["right_index_pad"] and report["frames"] == 4
    assert report["tacmap_dtype"] == "uint8" and report["tacmap_shape"] == [4, 240, 240]
    assert report["official_schema_ok"] is True
    assert report["peak_depth_m"] > 0.0059
