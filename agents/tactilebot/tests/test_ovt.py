import importlib
import sys

import pytest

import ovt as V

ENV_SRC = '''
class TaskCfg:
    weight_label = "heavy"


class Task:
    def __init__(self, cfg):
        self.cfg = cfg


x = dict(asset_path="roughness_task/blue_square_plate.usd")
y = dict(asset_path="roughness_task/black_smooth_cuboid.usd")
'''


def fake_ovt(tmp_path):
    root = tmp_path / "ovt"
    (root / "envs").mkdir(parents=True)
    (root / "envs/weight_classify.py").write_text(ENV_SRC)
    for name in ("blue_square_plate.usd", "black_smooth_cuboid.usd"):
        (root / "assets/objects/roughness_task").mkdir(parents=True, exist_ok=True)
        (root / "assets/objects/roughness_task" / name).write_bytes(b"u")
    return root


def fake_univtac(tmp_path):
    u = tmp_path / "univtac"
    (u / "envs").mkdir(parents=True)
    (u / "envs/__init__.py").write_text("")
    (u / "assets/objects").mkdir(parents=True)
    return u


def test_asset_dirs_and_missing(tmp_path):
    root = fake_ovt(tmp_path)
    assert V.referenced_asset_dirs(root, "weight_classify") == ["roughness_task"]
    assert V.missing_assets(root, "weight_classify") == []
    (root / "assets/objects/roughness_task/blue_square_plate.usd").unlink()
    assert [p.name for p in V.missing_assets(root, "weight_classify")] == ["blue_square_plate.usd"]


def test_prepare_links_and_is_idempotent(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    assert V.prepare_task(u, root, "weight_classify") == "ovt_weight_classify"
    assert (u / "envs/weight_classify.py").is_symlink()
    assert (u / "assets/objects/roughness_task").is_symlink()
    assert (u / "envs/ovt_weight_classify.py").is_file()
    V.prepare_task(u, root, "weight_classify")   # second run must not raise


def test_prepare_refuses_missing_assets(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    (root / "assets/objects/roughness_task/black_smooth_cuboid.usd").unlink()
    with pytest.raises(FileNotFoundError):
        V.prepare_task(u, root, "weight_classify")


def test_wrapper_forces_random_label(tmp_path):
    """Review focus 1: without the wrapper every episode would be the default 'heavy' class."""
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    V.prepare_task(u, root, "weight_classify")
    sys.path.insert(0, str(tmp_path / "univtac"))
    try:
        mod = importlib.import_module("envs.ovt_weight_classify")
        assert mod.TaskCfg().weight_label == "random"
        base = importlib.import_module("envs.weight_classify")
        assert base.TaskCfg().weight_label == "heavy"
        assert mod.Task is base.Task
    finally:
        sys.path.remove(str(tmp_path / "univtac"))
        for name in [n for n in sys.modules if n == "envs" or n.startswith("envs.")]:
            del sys.modules[name]


def test_unknown_task_rejected(tmp_path):
    with pytest.raises(KeyError):
        V.wrapper_source("grasp_fragile_chip")


@pytest.mark.parametrize("base,field", sorted(V.OVT_TASKS.items()))
def test_wrapper_source_forces_random_for_every_base(base, field):
    src = V.wrapper_source(base)
    assert f'cfg.{field} = "random"' in src
    assert f"from .{base} import *" in src
