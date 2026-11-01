import json

import yaml
import overlays as O

BASE = {"policy_class": "ACT", "state_dim": 8, "chunk_size": 50, "num_steps": 4000, "camera_names": ["cam_high"],
        "tactile_names": ["tac_left", "tac_right"], "lr_tactile_backbone": 1e-5,
        "tactile_ckpt": "encoder/checkpoints/resnet18/20251128-125750/best.pth"}


def fake_root(tmp_path):
    (tmp_path / "policy/ACT").mkdir(parents=True)
    (tmp_path / "policy/ACT/train_config.yml").write_text(yaml.safe_dump(BASE))
    (tmp_path / "policy/task_settings.json").write_text(json.dumps({"lift_can": {"camera_type": "all"}}))
    return tmp_path


def test_camera_type(tmp_path):
    r = fake_root(tmp_path)
    assert O.camera_type(r, "lift_can") == "all" and O.camera_type(r, "insert_hole") == "head"


def test_write_variants(tmp_path):
    r = fake_root(tmp_path)
    vis = yaml.safe_load(O.write_act_config(r, "vision_only", "all").read_text())
    assert vis["tactile_names"] == [] and vis["lr_tactile_backbone"] == 0.0
    assert vis["camera_names"] == ["cam_high", "cam_wrist"]
    tac = yaml.safe_load(O.write_act_config(r, "tactile", "head").read_text())
    assert tac["tactile_ckpt"] is None and tac["chunk_size"] == 50
    enc = r / O.ENCODER_REL
    enc.parent.mkdir(parents=True)
    enc.write_bytes(b"w")
    uni = yaml.safe_load(O.write_act_config(r, "univtac", "head", smoke=True).read_text())
    assert uni["tactile_ckpt"] == str(enc.resolve()) and uni["num_steps"] == 50
    assert (r / "policy/ACT/tb_univtac_head_smoke.yml").is_file()


def test_released_names():
    assert O.released_train_config("univtac", "all") == "train_config_all"
    assert O.released_train_config("vision_only", "head") == "train_config_vision"


def test_install_released_ckpt(tmp_path):
    r = fake_root(tmp_path)
    src = tmp_path / "src"
    src.mkdir()
    (src / "policy_last.ckpt").write_bytes(b"x")
    (src / "dataset_stats.pkl").write_bytes(b"y")
    dst = O.install_released_ckpt(r, src, "insert_hole", "vision_only")
    assert dst == r / "policy/ACT/act_ckpt/act-insert_hole/demo-50/train_config_vision"
    assert (dst / "policy_last.ckpt").resolve() == (src / "policy_last.ckpt").resolve()


def test_links_are_idempotent(tmp_path):
    r = fake_root(tmp_path)
    h = tmp_path / "h5"
    h.mkdir()
    a = O.link_raw_data(r, "insert_hole", "clean51", h)
    b = O.link_raw_data(r, "insert_hole", "clean51", h)
    assert a == b == r / "data/insert_hole/clean51" and a.resolve() == h.resolve()
    p = O.link_plugin(r)
    assert p == r / "policy/TactileBot" and (p / "__init__.py").is_file()


def test_univtac_config_requires_encoder(tmp_path):
    import pytest
    r = fake_root(tmp_path)
    with pytest.raises(FileNotFoundError, match="encoder"):
        O.write_act_config(r, "univtac", "head")


def test_released_train_config_read_from_log(tmp_path):
    log = tmp_path / "log.log"
    log.write_text('[t] Eval Config: {\n    "task_config": "demo",\n    "train_config": "train_config_vision_all"\n}\n')
    assert O.released_train_config_from_log(log) == "train_config_vision_all"


def test_generated_config_has_keys_that_skip_detr_cli_parsing(tmp_path):
    # detr/main.py only skips argparse when all of these keys are present in the merged args;
    # imitate_episodes.py adds ckpt_dir/task_name/seed from the CLI, the yml must supply the rest.
    r = fake_root(tmp_path)
    enc = r / O.ENCODER_REL
    enc.parent.mkdir(parents=True)
    enc.write_bytes(b"w")
    for variant in ("vision_only", "tactile", "univtac"):
        cfg = yaml.safe_load(O.write_act_config(r, variant, "head").read_text())
        assert cfg["policy_class"] == "ACT" and cfg["state_dim"] == 8 and "num_epochs" in cfg


def test_link_task_settings_makes_process_data_see_camera_type(tmp_path):
    # ACT/process_data.py reads policy/ACT/task_settings.json, which upstream does not ship;
    # without it every task is preprocessed with the head camera only.
    r = fake_root(tmp_path)
    link = O.link_task_settings(r)
    assert link == r / "policy/ACT/task_settings.json"
    assert json.loads(link.read_text())["lift_can"]["camera_type"] == "all"
    assert O.link_task_settings(r) == link   # idempotent


def test_link_ckpt_alias_lets_eval_use_a_different_task_config(tmp_path):
    # deploy_policy resolves act_ckpt/act-<task>/<task_config>-<ep>/...; evaluating a model trained
    # as clean51 under task_config demo needs that directory to exist under the other name.
    r = fake_root(tmp_path)
    src = r / "policy/ACT/act_ckpt/act-lift_can/clean51-50/tb_vision_only_all"
    src.mkdir(parents=True)
    (src / "policy_last.ckpt").write_bytes(b"w")
    alias = O.link_ckpt_alias(r, "lift_can", "clean51", "demo", 50)
    assert alias == r / "policy/ACT/act_ckpt/act-lift_can/demo-50"
    assert (alias / "tb_vision_only_all/policy_last.ckpt").read_bytes() == b"w"
    assert O.link_ckpt_alias(r, "lift_can", "clean51", "demo", 50) == alias   # idempotent
