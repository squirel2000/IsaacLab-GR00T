import json

import pytest
import yaml

import overlays as O
import sweep as S


def fake_root(tmp_path):
    (tmp_path / "policy/ACT").mkdir(parents=True)
    (tmp_path / "policy/ACT/train_config.yml").write_text(yaml.safe_dump(
        {"policy_class": "ACT", "state_dim": 8, "chunk_size": 50, "num_steps": 4000,
         "camera_names": ["cam_high"], "tactile_names": ["tac_left", "tac_right"],
         "lr_tactile_backbone": 1e-5, "tactile_ckpt": None}))
    (tmp_path / "policy/task_settings.json").write_text(json.dumps({"lift_can": {"camera_type": "all"}}))
    return tmp_path


def exp_file(tmp_path, **extra):
    d = {"name": "t", "univtac_key": "univtac45", "conda_env": "e", "task_config": "demo", "ep_num": 3,
         "episodes": 2, "base_seed": 10, "data_in_place": True,
         "task_camera": {"ovt_weight_classify": "all"},
         "runs": [{"task": "ovt_weight_classify", "variant": "vision_only", "train": True}], **extra}
    p = tmp_path / "exp.yaml"
    p.write_text(yaml.safe_dump(d))
    return S.load_experiment(p)


def add_h5(root, n):
    d = root / "data/ovt_weight_classify/demo/hdf5"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (d / f"{i}.hdf5").write_bytes(b"x")


def test_cam_type_prefers_task_camera(tmp_path):
    r = fake_root(tmp_path)
    exp = exp_file(tmp_path)
    run = exp["runs"][0]
    assert S.cam_type_for(exp, run, r) == "all"
    exp["camera_override"] = "head"
    assert S.cam_type_for(exp, run, r) == "head"


def test_write_task_settings_merges_and_link_restores(tmp_path):
    """Review focus 2: ovt tasks must reach process_data as camera_type 'all'; A1 runs must still work after."""
    r = fake_root(tmp_path)
    O.link_task_settings(r)
    assert (r / "policy/ACT/task_settings.json").is_symlink()
    out = O.write_task_settings(r, {"ovt_weight_classify": "all"})
    assert not out.is_symlink()
    merged = json.loads(out.read_text())
    assert merged["ovt_weight_classify"]["camera_type"] == "all" and merged["lift_can"]["camera_type"] == "all"
    O.link_task_settings(r)
    assert (r / "policy/ACT/task_settings.json").is_symlink()
    assert "ovt_weight_classify" not in json.loads((r / "policy/task_settings.json").read_text())


def test_require_in_place_data(tmp_path):
    """Review focus 3: too few demos must fail before training starts."""
    r = fake_root(tmp_path)
    add_h5(r, 2)
    with pytest.raises(FileNotFoundError):
        O.require_in_place_data(r, "ovt_weight_classify", "demo", 3)
    add_h5(r, 3)
    assert O.require_in_place_data(r, "ovt_weight_classify", "demo", 3) == 3


def test_prepare_overlays_in_place(tmp_path):
    r = fake_root(tmp_path)
    exp = exp_file(tmp_path)
    run = exp["runs"][0]
    with pytest.raises(FileNotFoundError):
        S.prepare_overlays(exp, run, r)
    add_h5(r, 3)
    S.prepare_overlays(exp, run, r)
    raw = r / "data/ovt_weight_classify/demo"
    assert raw.is_dir() and not raw.is_symlink()               # collected data stays where it was written
    cfg = yaml.safe_load((r / "policy/ACT/tb_vision_only_all.yml").read_text())
    assert cfg["camera_names"] == ["cam_high", "cam_wrist"]
    assert json.loads((r / "policy/ACT/task_settings.json").read_text())["ovt_weight_classify"]["camera_type"] == "all"
