"""Synthetic CPU tests; never import hdmi_lab (Isaac starts at module scope)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hdmi_gates"))
import g2b_analyze as G


def tactile(value=0, permute=False):
    ref = np.array([(x * 10, y * 10) for y in range(7) for x in range(9)], float)
    current = ref + np.array([value, -value])
    marker = np.stack([ref, current])
    if permute:
        marker = marker[:, np.random.default_rng(3).permutation(63)]
    return {side: {"marker": marker.copy(), "press_depth_ds": np.full((30, 40), value)}
            for side in ("left", "right")}


def sample(state=0, group=0):
    rows = []
    for i in range(12):
        r = {"step": i, "time_s": i / 120, "phase": "rock" if i < 8 else "push",
             "gc": [i * 1e-6, 0, 0, 1, 0, 0, 0], "plug_min_z": -0.002 if state == 0 and i >= 8 else -i * 1e-5,
             "slot_top_z": 0, "prism": [0, 0, -0.002 if state == 0 and i >= 8 else 0, 1, 0, 0, 0]}
        for key in ("Fw", "Tw", "Ff", "Tf"):
            for side in ("left", "right"):
                r[f"{key}_{side}"] = [0, 0, state + 0.01 * i + (2 if state == 0 and i >= 2 else 0)]
        if i % 2 == 0:
            r["tactile"] = tactile(state + group * 0.01)
        rows.append(r)
    return {"schema": "g2b-v1", "valid_placement": True, "state": G.STATES[state],
            "trace": rows, "offset_mm": [1 if state == 2 else 3, 0], "tilt_deg": 12,
            "event_step": 8 if state == 0 else None, "dt": 1 / 120, "outcome": "done"}


@pytest.fixture
def dataset(tmp_path):
    for group in range(3):
        np.save(tmp_path / f"g2b_grasp{group}.npy", np.array([sample(s, group) for s in range(4)], dtype=object))
    return tmp_path


def test_loading_features_grouping(dataset):
    probes, raw = G.load(dataset)
    assert len(probes) == len(raw) == 12
    assert probes[0]["x"].shape == (12, G.FEATURE_DIM)
    assert len(set(p["group"] for p in probes)) == 3
    x = np.stack([G.fixed_sequence(p["x"], 8) for p in probes])
    assert x.shape == (12, 8, G.FEATURE_DIM)
    assert G.summary_features(x).shape == (12, 6 * G.FEATURE_DIM)
    assert np.allclose(probes[0]["x"][1:, -8], 0.12)  # mm/s, fresh per-step gc
    groups = np.array([p["group"] for p in probes])
    folds = G.logo_splits(groups)
    assert len(folds) == 3
    test_counts = np.zeros(len(probes), int)
    for tr, te in folds:
        assert set(groups[tr]).isdisjoint(groups[te])
        assert len(te) == 4
        test_counts[te] += 1
    assert (test_counts == 1).all()


def test_marker_permutation_and_no_geometry_leak():
    row = sample()["trace"][0]
    x = G.frame_features(row, tactile(1))
    assert np.allclose(x, G.frame_features(row, tactile(1, True)))
    row.update(prism=[900] * 7, plug_min_z=900, slot_top_z=900, phase="other", state="off_hole")
    assert np.array_equal(x, G.frame_features(row, tactile(1)))


def test_causal_hold_and_invalid_placement(tmp_path):
    s = sample()
    s["trace"][2]["tactile"] = tactile(100)
    np.save(tmp_path / "g2b_a.npy", np.array([s], dtype=object))
    probes, _ = G.load(tmp_path)
    assert probes[0]["x"][1, 0] == 0
    assert probes[0]["x"][2, 0] == 100
    s["valid_placement"] = False
    np.save(tmp_path / "g2b_a.npy", np.array([s], dtype=object))
    probes, raw = G.load(tmp_path)
    assert not probes and len(raw) == 1
    with pytest.raises(ValueError, match="at least two"):
        G.logo_splits(["one", "one"])


def test_events_match_onsets_and_false_positives():
    probes = [{"events": {"seat": 5}, "steps": np.arange(12), "dt": 1 / 120},
              {"events": {"seat": None}, "steps": np.arange(12), "dt": 1 / 120}]
    ids = np.repeat([0, 1], 12)
    indices = np.tile(np.arange(12), 2)
    label = np.zeros(24, int)
    label[5:8] = 1
    pred = label.copy()
    pred[18:20] = 1
    m = G.event_metrics(probes, label, pred, ids, indices, 2)
    assert m["recall"] == 1 and m["precision"] == 0.5
    assert m["false_onsets"] == 1 and m["timing_mae_ms"] == 0
    pred[:] = 0
    pred[2] = 1  # too early; cannot count as an entry
    m = G.event_metrics(probes, label, pred, ids, indices, 2)
    assert m["recall"] == 0
    probes[0]["events"]["seat"] = None
    assert G.event_metrics(probes, label, pred, ids, indices)["recall"] is None


def test_gates_and_force_audit():
    metrics = {"state3_accuracy": .85, "offset_mae_mm": .6, "event": {"recall": .9},
               "direction_median_deg": 31, "direction_8way_accuracy": .7}
    forces = {"rock": {"raw_max_N": 10}, "push": {"raw_max_N": 15}}
    assert G.evaluate_gates(metrics, forces)["all"]
    assert not G.evaluate_gates(metrics, forces, coverage=False)["all"]
    forces["rock"]["raw_max_N"] = G.GATES["probe_force_N"] + 0.01
    assert not G.evaluate_gates(metrics, forces)["probe_force"]
    assert not G.evaluate_gates({}, {})["all"]
    assert not G.evaluate_gates(dict(metrics, offset_mae_mm=.61), forces)["offset"]
    assert not G.evaluate_gates(dict(metrics, state3_accuracy=.84), forces)["state3"]
    assert not G.evaluate_gates(dict(metrics, event=None), forces)["event"]
    stats = G.force_stats([sample(3)])
    assert stats["rock"]["n_steps"] == 8 and stats["push"]["n_steps"] == 4
    assert stats["push"]["raw_max_N"] == pytest.approx(6.22)


@pytest.mark.parametrize("model", ["ridge", "gbm", "mlp", "cnn"])
def test_model_families_cpu(model):
    rng = np.random.default_rng(7)
    x = rng.normal(size=(12, 8, 6)).astype(np.float32)
    pred = G.fit_predict(model, x, np.arange(12) % 4, x[:3], True, epochs=2)
    assert pred.shape == (3,) and set(pred) <= set(range(4))
    pred = G.fit_predict(model, x, rng.normal(size=(12, 2)).astype(np.float32), x[:3], False, epochs=2)
    assert pred.shape == (3, 2) and np.isfinite(pred).all()
    assert np.array_equal(G.fit_predict(model, x, np.ones(12, int), x[:3], True), np.ones(3))


def test_end_to_end_logo(dataset):
    probes, raw = G.load(dataset)
    result = G.evaluate(probes, "ridge", length=4, event_stride=2, tolerance_steps=2)
    assert len(result["folds"]) == 3
    assert np.asarray(result["state_confusion"]).shape == (4, 4)
    assert result["event"]["true_events"] == 3
    assert result["direction_n"] == 6
    assert 0 <= result["state_accuracy"] <= 1
    assert np.asarray(result["state3_confusion"]).shape == (3, 3) and 0 <= result["state3_accuracy"] <= 1
    assert result["offset_mae_mm"] >= 0 and set(result["offset_estimate_median_mm"]) == {"partially_aligned", "off_hole"}
    fast = G.evaluate(probes, "ridge", length=4, events=False)
    assert fast["event"] is None and fast["state3_accuracy"] == result["state3_accuracy"]
    import json
    json.dumps(result, allow_nan=False)


def test_collector_force_interrupt_cpu_mock():
    """Run the actual nested controller with CPU doubles, without importing Isaac."""
    import ast
    from types import SimpleNamespace as NS
    import torch
    from scipy.spatial.transform import Rotation
    source = Path(__file__).resolve().parents[1] / "hdmi_gates/hdmi_lab.py"
    tree = ast.parse(source.read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_g2b")
    travel, line_deviation = (next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == name)
                              for name in ("travel", "line_deviation"))
    calls, steps = [], []
    pose = NS(p=np.zeros(3), R=np.eye(3))
    fake_robot = NS(
        _arm_ids=list(range(7)),
        robot=NS(data=NS(joint_pos=torch.zeros((1, 7)))),
        plan_arm=lambda goal: {"status": "Success", "position": torch.ones((2, 7)) * 0.01},
        get_ee_pose=lambda: pose, get_gripper_center_pose=lambda: pose,
        set_arm=lambda *a, **kw: calls.append(kw),
        planner=NS(motion_gen=NS(kinematics=NS(get_state=lambda qs: NS(
            ee_position=torch.tensor([[0., 0., 0.], [.00004, 0., 0.], [.00008, 0., 0.]]),
            ee_quaternion=torch.tensor([[1., 0., 0., 0.]] * 3))))))
    task = NS(plan_success=True, _update_render=lambda: None, _step=lambda _: steps.append(1),
              _tactile_manager=NS(tactiles={f"{s}_tactile": NS(get_attach_pose=lambda: NS(p=np.zeros(3)))
                                          for s in ("left", "right")}))
    env = {"np": np, "torch": torch, "task": task, "robot": fake_robot, "dt": 1 / 120,
           "speed": .001, "PATH_DEV_MAX": 0.0005, "path_fixes": [], "HOLD_RELIEF_MAX": 600, "HOLD_RELIEF": 8.0, "HOLD_DOWN": 0.75e-6, "force": lambda: (0., 8.1 if steps else 0.),
           "t3d": NS(quaternions=NS(quat2mat=lambda q: Rotation.from_quat(np.roll(q, -1)).as_matrix()))}
    exec(compile(ast.Module(body=[travel, line_deviation], type_ignores=[]), str(source), "exec"), env)
    assert env["travel"](pose, "rock", cap=8) == "cap"
    assert len(steps) == 1  # stop on the first solve crossing the conservative cap
    assert all(c["force"] is False for c in calls)
    steps.clear()
    calls.clear()
    env["force"] = lambda: (5.1, 5.1)
    assert env["travel"](pose, "approach", stop_normal=5, cap=8) == "contact"
    assert not steps and not calls


def test_seat_and_edge_events_split():
    rows = [{"step": i, "slot_top_z": 0.0, "plug_min_z": z}
            for i, z in enumerate([0.0, 0.0, -0.0005, -0.0005, -0.0005, -0.0012, -0.0012, -0.0012])]
    assert G.crossing_step(rows, G.EVENT_DEPTH_M["edge"]) == 2
    assert G.crossing_step(rows, G.EVENT_DEPTH_M["seat"]) == 5
    # seat = sink after contact: a corner already deep at contact does not count until the plug moves 1 mm
    F = [0, 0, 4, 4, 4, 4, 4, 4]
    Z = [0, 0, 0, -0.0005, -0.0005, -0.0011, -0.0011, -0.0011]
    rows = [{"step": i, "Fw_left": [0, 0, f], "Fw_right": [0, 0, 0], "prism": [0, 0, z, 1, 0, 0, 0]}
            for i, (f, z) in enumerate(zip(F, Z))]
    assert G.sink_step(rows) == 5
    assert G.sink_step([dict(r, Fw_left=[0, 0, 0]) for r in rows]) is None  # never touched


def test_cli_json_report(dataset):
    import json
    import subprocess
    out = dataset / "report.json"
    script = Path(G.__file__)
    result = subprocess.run([sys.executable, str(script), "--data", str(dataset), "--out", str(out),
                             "--models", "ridge", "--sequence-length", "4"],
                            capture_output=True, text=True, check=True)
    report = json.loads(out.read_text())
    assert report["n_grasps"] == 3
    assert report["n_entry_events"] == {"seat": 3, "edge": 3}
    assert "force_by_phase" in result.stdout
    assert report["cv"]["ridge"]["gate_pass"]["all"] is False
    assert len(report["cv"]["ridge"]["folds"]) == 3
    onset = dataset / "onset.json"
    onset.write_text(json.dumps({"results": {"seat": {"rule|proprio": {"tol12": {"recall": 1.0, "precision": 1.0}}}}}))
    subprocess.run([sys.executable, str(script), "--data", str(dataset), "--out", str(out), "--models", "ridge",
                    "--sequence-length", "4", "--onset", str(onset), "--no-window-events"],
                   capture_output=True, text=True, check=True)
    cv = json.loads(out.read_text())["cv"]["ridge"]
    assert cv["event"]["recall"] == 1.0 and cv["event_window"] is None and cv["gate_pass"]["event"]


def test_transfer_train_all_no_logo(dataset, tmp_path, monkeypatch):
    probes, _ = G.load(dataset)
    train = [p for p in probes if p["group"] == probes[0]["group"]]
    test = [p for p in probes if p["group"] != probes[0]["group"]]
    monkeypatch.setattr(G, "logo_splits", lambda _: pytest.fail("Transfer must not use LOGO"))
    m = G.evaluate(train, "ridge", length=4, event_stride=2, test_probes=test)
    assert m["folds"] == [{"held_out_grasp": None, "train_probes": 4, "test_probes": 8}]
    assert np.asarray(m["state3_confusion"]).sum() == 8
    assert m["event"]["true_events"] == 2
    assert m["direction_n"] == 4
    with pytest.raises(ValueError, match="overlap"):
        G.evaluate(train, "ridge", test_probes=train)
    import json
    import subprocess
    out = tmp_path / "transfer.json"
    training_dir = tmp_path.parent / (tmp_path.name + "_train")
    training_dir.mkdir()
    np.save(training_dir / "g2b_train.npy", np.array([sample(s) for s in range(4)], dtype=object))
    subprocess.run([sys.executable, str(Path(G.__file__)), "--data", str(training_dir), "--test-data", str(dataset),
                    "--out", str(out), "--models", "ridge", "--sequence-length", "4"], check=True, capture_output=True)
    report = json.loads(out.read_text())
    assert report["n_train_probes"] == 4 and report["n_probes"] == 12
    assert report["cv"]["ridge"]["event"]["true_events"] == 3
