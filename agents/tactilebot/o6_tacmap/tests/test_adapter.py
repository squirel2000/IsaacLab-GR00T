import dataclasses

import numpy as np
import pytest

from o6_tacmap import naming, official
from o6_tacmap import o6_tacmap_adapter as ad

official.ensure_b2d_on_path()
from collector import tacmap_configs as tc            # noqa: E402
from collector import tactile as tt                   # noqa: E402
from collector import tacmap_rig as rig               # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    snap = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    yield
    tc.ROBOT_KEY_TO_TACMAP_CFG.clear(); tc.ROBOT_KEY_TO_TACMAP_CFG.update(snap[0])
    tt.ROBOT_KEY_TO_SITE_NAMES.clear(); tt.ROBOT_KEY_TO_SITE_NAMES.update(snap[1])
    tt.SUPPORTED_TACTILE_ROBOT_KEYS[:] = snap[2]


def test_register_injects_all_three_registries_and_is_idempotent():
    cfg = naming.load_config()
    key = ad.register_o6(cfg)
    assert key == cfg["robot_key"]
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert hand.native_resolution == 240 and hand.correction_scale == 0.001 and hand.flip_normals is False
    assert len(hand.site_names) == 10                                  # 5 fingers x 2 sides
    assert tt.ROBOT_KEY_TO_SITE_NAMES[key] == hand.site_names
    assert tt.SUPPORTED_TACTILE_ROBOT_KEYS.count(key) == 1
    n_before = len(tc.ROBOT_KEY_TO_TACMAP_CFG)
    ad.register_o6(cfg)
    assert len(tc.ROBOT_KEY_TO_TACMAP_CFG) == n_before and tt.SUPPORTED_TACTILE_ROBOT_KEYS.count(key) == 1


def test_groups_cover_every_site_exactly_once_and_files_match_gen_assets_naming():
    cfg = naming.load_config()
    key = ad.register_o6(cfg)
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    seen = [s for g in hand.npy_groups for s in g.site_names]
    assert sorted(seen) == sorted(hand.site_names) and len(seen) == len(set(seen))
    names = {g.name: (g.points_npy, g.normals_npy) for g in hand.npy_groups}
    assert names["R4F"] == ("tactileSensor_map_R4F_point.npy", "tactileSensor_map_R4F_normal.npy")
    assert names["LTH"] == ("tactileSensor_map_LTH_point.npy", "tactileSensor_map_LTH_normal.npy")


def test_sites_resolve_to_o6_distal_links_for_both_sides():
    key = ad.register_o6()
    base = "/World/Objects/GlobalRobot"
    assert tc.resolve_tacmap_site_body_name(key, "right_index_pad", base) == "R_index_distal"
    assert tc.resolve_tacmap_site_body_name(key, "left_little_pad", base) == "L_pinky_distal"
    assert tc.resolve_tacmap_site_body_name(key, "right_thumb_pad", base) == "R_thumb_distal"


def test_right_only_registration():
    key = ad.register_o6(sides=["right"])
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert all(s.startswith("right_") for s in hand.site_names) and len(hand.site_names) == 5


def test_assets_check_uses_the_official_missing_file_logic(tmp_path):
    key = ad.register_o6()
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert len(rig._missing_asset_paths(hand, tmp_path)) == 8          # nothing generated there
    for g in hand.npy_groups:
        np.save(tmp_path / g.points_npy, np.zeros((2, 2, 3), np.float32))
        np.save(tmp_path / g.normals_npy, np.zeros((2, 2, 3), np.float32))
    assert rig._missing_asset_paths(hand, tmp_path) == []


def test_unregister_restores_the_registries():
    before = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    key = ad.register_o6()
    ad.unregister_o6(key)
    after = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    assert before == after


def test_a_changed_official_dataclass_fails_loudly(monkeypatch):
    @dataclasses.dataclass(frozen=True)
    class Changed:
        dataset_key: str
        something_new: int
    monkeypatch.setattr(tc, "TacMapHandCfg", Changed)
    with pytest.raises(RuntimeError, match="TacMapHandCfg"):
        ad.register_o6()
