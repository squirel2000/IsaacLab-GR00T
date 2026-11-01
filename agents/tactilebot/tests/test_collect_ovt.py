from pathlib import Path

import collect_ovt as C
import sweep as S


def test_build_collect_cmd():
    cmd = C.build_collect_cmd("UniVTAC-isaac45", "ovt_weight_classify", "demo", 100, 400)
    assert cmd[:6] == ["conda", "run", "-n", "UniVTAC-isaac45", "--no-capture-output", "python"]
    assert cmd[6:] == ["scripts/collect_data.py", "ovt_weight_classify", "demo",
                       "--episode_num", "100", "--max_seed", "400"]


def test_label_counts_is_structure_agnostic():
    obj = {"a": [{"weight_label": "heavy"}, {"x": {"weight_label": "light"}}],
           "weight_label_cfg": "random", "b": {"weight_label": "heavy"}}
    assert C.label_counts(obj, "weight_label") == {"heavy": 2, "light": 1}


def test_minority_warning():
    assert C.minority_warning({"heavy": 50, "light": 50}) is None
    assert "light" in C.minority_warning({"heavy": 80, "light": 20})
    assert C.minority_warning({}) is not None


def test_weight_experiment_configs_load_and_seeds_do_not_overlap_collection():
    """Review focus 5: eval seeds must be far above collection seeds (collect max_seed is 400)."""
    cfg_dir = Path(__file__).resolve().parents[1] / "harness/configs"
    for name in ("ovt_weight.yaml", "ovt_weight_smoke.yaml"):
        exp = S.load_experiment(cfg_dir / name)
        assert exp["base_seed"] >= 5_000_000
        assert exp["data_in_place"] is True and exp["headless"] is False
        assert exp["task_camera"] == {"ovt_weight_classify": "all"}
        assert {r.variant for r in exp["runs"]} == {"vision_only", "tactile", "univtac"}
        assert all(r.task == "ovt_weight_classify" and r.train for r in exp["runs"])
    full = S.load_experiment(cfg_dir / "ovt_weight.yaml")
    assert (full["ep_num"], full["episodes"], full["smoke"]) == (100, 100, False)
    smoke = S.load_experiment(cfg_dir / "ovt_weight_smoke.yaml")
    assert (smoke["ep_num"], smoke["episodes"], smoke["smoke"]) == (5, 2, True)


def _mk_data(tmp_path, meta, kept):
    import json
    (tmp_path / "hdf5").mkdir()
    for s in kept:
        (tmp_path / "hdf5" / f"{s}.hdf5").write_bytes(b"")
    (tmp_path / "metadata.json").write_text(json.dumps(meta))
    return tmp_path


def test_demo_label_counts_only_kept_seeds(tmp_path):
    meta = {"0": {"weight_label": "heavy", "result": "success"},
            "1": {"weight_label": "light", "result": "fail"},
            "2": {"weight_label": "light", "result": "success"}}
    d = _mk_data(tmp_path, meta, [0, 2])
    assert C.demo_label_counts(d, "weight_label") == {"heavy": 1, "light": 1}


def test_demo_label_counts_missing_metadata(tmp_path):
    assert C.demo_label_counts(tmp_path, "weight_label") == {}


def test_minority_warning_expected_classes():
    w = C.minority_warning({"heavy": 100}, expected=("heavy", "light"))
    assert w is not None and "light" in w
    assert C.minority_warning({"heavy": 50, "light": 50}, expected=("heavy", "light")) is None
    assert C.EXPECTED_CLASSES["weight_label"] == ("heavy", "light")


def test_hardness_and_roughness_configs():
    cfg_dir = Path(__file__).resolve().parents[1] / "harness/configs"
    for name, task in (("ovt_hardness.yaml", "ovt_hardness_classify"),
                       ("ovt_roughness.yaml", "ovt_roughness_classify")):
        exp = S.load_experiment(cfg_dir / name)
        assert exp["task_camera"] == {task: "all"} and exp["data_in_place"] is True
        assert exp["base_seed"] >= 5_000_000 and exp["headless"] is False
        assert {r.task for r in exp["runs"]} == {task}
        assert {r.variant for r in exp["runs"]} == {"vision_only", "tactile", "univtac"}


def test_require_ovt_task_rejects_unprefixed_and_unknown():
    import pytest
    assert C.require_ovt_task("ovt_weight_classify") == "weight_classify"
    for bad in ("weight_classify", "ovt_nonsense"):
        with pytest.raises(SystemExit):
            C.require_ovt_task(bad)
