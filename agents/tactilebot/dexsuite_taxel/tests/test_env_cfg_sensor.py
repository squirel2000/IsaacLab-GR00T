import numpy as np
import pytest
import yaml

from dexsuite_taxel import layout
from dexsuite_taxel.paths import CONFIG


def test_assets_match_the_sensor_contract(tmp_path):
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    layout.write_assets(cfg, tmp_path)
    step = cfg["resolution_step"]
    for f in cfg["fingers"]:
        p = np.load(tmp_path / f"taxel_{f}_point.npy")
        n = np.load(tmp_path / f"taxel_{f}_normal.npy")
        assert p.shape == (cfg["native_resolution"],) * 2 + (3,) and n.shape == p.shape
        assert p[::step, ::step].reshape(-1, 3).shape == (64, 3)                 # what the official sensor will read
        assert np.allclose(np.linalg.norm(n[::step, ::step].reshape(-1, 3), axis=1), 1.0, atol=1e-5)
        assert cfg["correction_scale"] == 1e-3 and cfg["skin_h"] > 0.0           # npy in mm, positive skin thickness


def test_sensor_cfg_uses_a_negative_point_offset_and_non_flipped_normals():
    try:
        from dexsuite_taxel import env_cfg as ec
        cfg = ec.load_cfg()
        s = ec.taxel_sensor_cfg("index", cfg)
    except Exception as exc:                                       # Isaac Lab modules need a running app; run this in env_dexsuite
        pytest.skip(f"needs the Isaac app context: {type(exc).__name__}")
    assert s.pts_offsets == -cfg["skin_h"] and s.flip_normals is False
    assert s.native_resolution == 72 and s.resolution_step == 9
