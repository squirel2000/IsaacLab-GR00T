from o6_tacmap import naming, official, paths


def test_paths_exist():
    assert paths.B2D_ROOT.is_dir()
    assert (paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf").is_file()
    assert (paths.O6_URDF_DIR / "left/linkerhand_o6_left.urdf").is_file()


def test_official_generator_loads_with_expected_api():
    gen = official.load_gen_tacmap()
    for name in ("generate_maps", "_urdf_pad_normal", "_auto_sensor_normal"):
        assert callable(getattr(gen, name)), name
    assert official.load_gen_tacmap() is gen          # cached, not re-executed


def test_official_registries_importable_without_isaac():
    official.ensure_b2d_on_path()
    from collector import tacmap_configs, tactile
    assert isinstance(tacmap_configs.ROBOT_KEY_TO_TACMAP_CFG, dict)
    assert isinstance(tactile.ROBOT_KEY_TO_SITE_NAMES, dict)
    assert isinstance(tactile.SUPPORTED_TACTILE_ROBOT_KEYS, list)


def test_config_and_naming():
    cfg = naming.load_config()
    assert cfg["native_resolution"] == 240 and cfg["max_distance_m"] == 0.015
    assert naming.site_name("right", "index") == "right_index_pad"
    assert naming.link_name("left", "little", cfg) == "L_pinky_distal"
    assert naming.group_stem("right", "thumb") == "tactileSensor_map_RTH"
    assert naming.group_stem("left", "four") == "tactileSensor_map_L4F"
    assert naming.sites_of_group("right", "four", cfg) == [
        "right_index_pad", "right_middle_pad", "right_ring_pad", "right_little_pad"]
    every = {f for g in cfg["groups"].values() for f in g}
    assert every == set(cfg["fingers"])               # every finger belongs to exactly one group
