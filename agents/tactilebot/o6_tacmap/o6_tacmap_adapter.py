"""Register the O6 hand in the official Bench2Dex TacMap registries at runtime (no official file is modified)."""
import dataclasses

from . import naming
from .official import ensure_b2d_on_path

_EXPECTED_HAND_FIELDS = {"dataset_key", "native_resolution", "correction_scale", "flip_normals", "site_names",
                         "npy_groups", "site_body_overrides"}
_EXPECTED_GROUP_FIELDS = {"name", "points_npy", "normals_npy", "site_names"}


def o6_site_names(cfg: dict, sides=None) -> tuple:
    sides = list(sides or cfg["sides"])
    return tuple(naming.site_name(side, finger) for side in sides for finger in cfg["fingers"])


def register_o6(cfg=None, sides=None) -> str:
    cfg = cfg or naming.load_config()
    sides = list(sides or cfg["sides"])
    ensure_b2d_on_path()
    from collector import tacmap_configs as tc
    from collector import tactile as tt

    hand_fields = {f.name for f in dataclasses.fields(tc.TacMapHandCfg)}
    group_fields = {f.name for f in dataclasses.fields(tc.TacMapNpyGroup)}
    if hand_fields != _EXPECTED_HAND_FIELDS:
        raise RuntimeError(f"official TacMapHandCfg changed: {sorted(hand_fields)} != {sorted(_EXPECTED_HAND_FIELDS)}")
    if group_fields != _EXPECTED_GROUP_FIELDS:
        raise RuntimeError(f"official TacMapNpyGroup changed: {sorted(group_fields)} != {sorted(_EXPECTED_GROUP_FIELDS)}")

    groups, overrides = [], {}
    for side in sides:
        for group in cfg["groups"]:
            stem = naming.group_stem(side, group)
            groups.append(tc.TacMapNpyGroup(
                name=stem.replace("tactileSensor_map_", ""),
                points_npy=f"{stem}_point.npy",
                normals_npy=f"{stem}_normal.npy",
                site_names=tuple(naming.sites_of_group(side, group, cfg))))
        for finger in cfg["fingers"]:
            overrides[naming.site_name(side, finger)] = naming.link_name(side, finger, cfg)

    sites = o6_site_names(cfg, sides)
    key = cfg["robot_key"]
    tc.ROBOT_KEY_TO_TACMAP_CFG[key] = tc.TacMapHandCfg(
        dataset_key="o6",
        native_resolution=int(cfg["native_resolution"]),
        correction_scale=float(cfg["correction_scale"]),
        flip_normals=bool(cfg["flip_normals"]),
        site_names=sites,
        npy_groups=tuple(groups),
        site_body_overrides=overrides)
    tt.ROBOT_KEY_TO_SITE_NAMES[key] = sites
    if key not in tt.SUPPORTED_TACTILE_ROBOT_KEYS:
        tt.SUPPORTED_TACTILE_ROBOT_KEYS.append(key)
    return key


def unregister_o6(robot_key=None) -> None:
    key = robot_key or naming.load_config()["robot_key"]
    ensure_b2d_on_path()
    from collector import tacmap_configs as tc
    from collector import tactile as tt
    tc.ROBOT_KEY_TO_TACMAP_CFG.pop(key, None)
    tt.ROBOT_KEY_TO_SITE_NAMES.pop(key, None)
    while key in tt.SUPPORTED_TACTILE_ROBOT_KEYS:
        tt.SUPPORTED_TACTILE_ROBOT_KEYS.remove(key)
