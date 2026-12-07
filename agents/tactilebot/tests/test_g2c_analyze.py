"""Synthetic CPU tests; no Isaac imports."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hdmi_gates"))
import g2c_analyze as G
from test_g2b_analyze import tactile


def sample(end=9.5, squeeze=20, slip=0.):
    rows = []
    for i in range(10):
        phase = "approach" if i == 0 else "lift_tail" if i == 9 else "push"
        z = -i * .001
        row = {"step": i, "time_s": i / 120, "phase": phase,
               "gc": [0, 0, z, 1, 0, 0, 0], "prism": [0, 0, z - .002 + slip / 1000 * min(i / 8, 1), 1, 0, 0, 0],
               "slot_top_z": 0., "plug_min_z": -end / 1000 * min(i / 8, 1)}
        for key in ("Fw", "Tw", "Ff", "Tf"):
            for side in ("left", "right"):
                row[f"{key}_{side}"] = [0, 0, float(i >= 3) * i]
        if i % 2 == 0:
            row["tactile"] = tactile(i * .1)
        rows.append(row)
    return {"schema": "g2c-v1", "valid_placement": True, "state": "aligned", "trace": rows,
            "hole_depth_mm": 10., "grip": {"target_N": squeeze, "opened_um": 400}}


@pytest.mark.parametrize("depth,cls", [(9.2, 0), (9.199, 1), (3., 1), (2.999, 2)])
def test_class_thresholds(depth, cls):
    assert G.probe(sample(depth), "a")["cls"] == cls


def test_slip_sign():
    s = sample()
    assert G.probe(s, "a")["slip"] == pytest.approx(0)
    s["trace"][-1]["prism"][2] -= .0002
    p = G.probe(s, "a")
    assert p["slip"] == pytest.approx(-.2)
    assert G.evaluate([p])["slip"]["n_slip"] == 1
    s["trace"][-1]["prism"][2] += .0004
    assert G.evaluate([G.probe(s, "a")])["slip"]["n_slip"] == 0


def test_feature_causality_and_ground_truth_independence():
    s = sample()
    p = G.probe(s, "a")
    changed = copy.deepcopy(s)
    for r in changed["trace"]:
        r.update(prism=[20, 30, 40, 1, 0, 0, 0], plug_min_z=100, slot_top_z=200)
    q = G.probe(changed, "a")
    for key in ("P", "X"):
        np.testing.assert_array_equal(p[key], q[key])
    assert not np.array_equal(p["depth"], q["depth"])
    assert not np.array_equal(p["slip_mm"], q["slip_mm"])
    changed = copy.deepcopy(s)
    for r in changed["trace"][5:]:
        r["tactile"] = tactile(900)
        r["gc"][2] = -100
        r["Fw_left"][2] = 100
    q = G.probe(changed, "a")
    np.testing.assert_array_equal(p["X"][:3], q["X"][:3])
    assert len(p["X"]) == 7  # no future tactile fill at the first push frame
    assert p["X"][0, 6] == pytest.approx(.2)
    assert p["X"][1, 6] == pytest.approx(.2)  # causal hold
    # travel from the probe start (approach frame, gc z = 0) minus the 1.5 mm clearance, contact-independent
    np.testing.assert_allclose(p["P"][:3, 0], [0.5, 1.5, 2.5])


def test_no_future_contact_leak():
    s = sample()
    for r in s["trace"]:
        r["Fw_left"] = r["Fw_right"] = [0, 0, 0]
    p = G.probe(s, "a")
    s["trace"][7]["Fw_left"] = [0, 0, 10]
    q = G.probe(s, "a")
    np.testing.assert_array_equal(p["X"][:5], q["X"][:5])


def results(pm=1., tm=.5, ps=.6, ts=.3):
    out = {"ridge|proprio": {"end_depth_mae_mm": pm, "end_slip_mae_mm": ps},
           "ridge|tactile": {"end_depth_mae_mm": tm, "end_slip_mae_mm": ts}}
    for v in out.values():
        v["low_squeeze"] = v.copy()
    return out


def test_gate_pass_and_coverage():
    r = results()
    assert G.evaluate_gates(r, True)["all"]
    assert not G.evaluate_gates(r, False)["all"]
    assert not G.evaluate_gates({}, True)["all"]
    probes = [G.probe(sample(slip=-.5), g) for g in ("a", "b", "c", "d")]
    assert G.coverage(probes)["pass"]  # all bottomed; no binary-class requirement
    probes.append(G.probe(sample(squeeze=40, slip=-1.), "e"))
    assert not G.coverage(probes)["pass"]
    assert G.coverage(probes)["grasps_per_squeeze"] == {"20": 4, "40": 1}
    assert not G.coverage(probes[:1])["pass"]
    assert not G.coverage([])["pass"]


@pytest.mark.parametrize("kwargs,flag", [({"tm": .501}, "end_depth"),
    ({"ts": .301}, "end_slip"), ({"pm": .6}, "clearly_better"),
    ({"ps": .4}, "clearly_better"), ({"ps": None}, "clearly_better"),
    ({"ts": None}, "end_slip")])
def test_gate_failures(kwargs, flag):
    gates = G.evaluate_gates(results(**kwargs), True)
    assert not gates[flag] and not gates["all"]


def test_clearly_better_and_model_selection():
    assert G.evaluate_gates(results(pm=1, tm=.7, ps=1, ts=.7), True)["clearly_better"]
    assert not G.evaluate_gates(results(pm=1, tm=.701), True)["clearly_better"]
    assert not G.evaluate_gates(results(ps=1, ts=.701), True)["clearly_better"]
    r = results()
    r["rule|proprio_travel"] = {"end_depth_mae_mm": .6, "end_slip_mae_mm": .4}
    r["gbm|tactile"] = {"end_depth_mae_mm": .8, "end_slip_mae_mm": .1}
    for v in r.values():
        v["low_squeeze"] = {k: value for k, value in v.items() if k != "low_squeeze"}
        v["bottom_vs_false_accuracy"] = 0.  # reference only
    gates = G.evaluate_gates(r, True)
    assert gates["best_models"] == {"proprio": "rule|proprio_travel", "tactile": "ridge|tactile"}
    assert gates["best_slip_models"] == {"proprio": "rule|proprio_travel", "tactile": "gbm|tactile"}
    assert gates["proprio_end_depth_mae_mm"] == .6
    assert gates["tactile_end_slip_mae_mm"] == .1
    assert not gates["clearly_better"]
    assert gates["end_depth"] and gates["end_slip"]
    assert "bottom_vs_false" not in gates
    assert "class_gain" not in gates


def test_clip_depth():
    np.testing.assert_array_equal(G.clip_depth([-1000, -1, 5, 11, 1000], 10), [-1, -1, 5, 11, 11])


def test_loading_and_sparse_data(tmp_path):
    np.save(tmp_path / "g2b_a.npy", np.array([sample(), dict(sample(), valid_placement=False),
                                              dict(sample(), schema="g2b-v1")], dtype=object))
    probes = G.load([tmp_path])
    assert len(probes) == 1
    assert not G.evaluate(probes)["gates_eval"]["all"]
    assert not G.evaluate([])["gates_eval"]["all"]
    s = sample()
    for r in s["trace"]:
        r.pop("tactile", None)
    assert G.probe(s, "a") is None
    s["trace"] = []
    assert G.probe(s, "a") is None


def test_logo_missing_classes_and_squeeze_metrics():
    probes = [G.probe(sample(d, s), g) for d, s, g in [(2., 20, "a"), (6., 40, "b"), (9.5, 20, "c")]]
    report = G.evaluate(probes)
    assert len(report["results"]) == 5
    for v in report["results"].values():
        assert 0 <= v["bottom_vs_false_accuracy"] <= 1
        assert v["end_depth_by_squeeze"]["20"]["n_probes"] == 2
        assert v["end_depth_by_squeeze"]["40"]["n_probes"] == 1
        assert np.asarray(v["confusion"]).sum() == 3
    json.dumps(report, allow_nan=False)
    probes = [G.probe(sample(2.), g) for g in ("a", "b")]
    report = G.evaluate(probes)
    for name, v in report["results"].items():
        assert v["bottom_vs_false_accuracy"] is None
        if not name.startswith("rule|"):
            assert v["end_class_accuracy"] == 1
    assert not report["gates_eval"]["all"]
    json.dumps(report, allow_nan=False)


def test_entry_jams_excluded_from_binary_metric():
    probes = [G.probe(sample(d), "a") for d in (9.5, 6., 2.)]
    m = G.metrics(probes, [0., 0., 0.], [0, 1, 0])
    assert m["bottom_vs_false_accuracy"] == 1
    assert m["end_class_accuracy"] == pytest.approx(2 / 3)
    m = G.metrics(probes, [0., 0., 0.], [2, 1, 2])
    assert m["bottom_vs_false_accuracy"] == .5


@pytest.mark.parametrize("slips,groups", [([-.5] * 3, ["a", "b", "c"]),
    ([-.499] * 4, ["a", "b", "c", "d"]), ([-1.] * 4, ["a", "a", "b", "b"])])
def test_slip_coverage_failures(slips, groups):
    probes = [G.probe(sample(slip=s), g) for s, g in zip(slips, groups)]
    assert not G.coverage(probes)["pass"]


def test_gate_c_uses_separate_low_squeeze_models():
    r = results(pm=.8, tm=.4, ps=.6, ts=.3)
    r["ridge|proprio"]["low_squeeze"] = {"end_depth_mae_mm": 1., "end_slip_mae_mm": 1.}
    r["ridge|tactile"]["low_squeeze"] = {"end_depth_mae_mm": .9, "end_slip_mae_mm": .9}
    assert not G.evaluate_gates(r, True)["clearly_better"]
    r["gbm|tactile"] = {"end_depth_mae_mm": .7, "end_slip_mae_mm": .4,
                         "low_squeeze": {"end_depth_mae_mm": .5, "end_slip_mae_mm": .5}}
    gates = G.evaluate_gates(r, True)
    assert gates["all"]
    assert gates["best_models"]["tactile"] == "ridge|tactile"
    assert gates["best_slip_models"]["tactile"] == "ridge|tactile"
    assert gates["low_squeeze"]["best_models"]["tactile"] == "gbm|tactile"
    assert gates["low_squeeze"]["best_slip_models"]["tactile"] == "gbm|tactile"
    r["rule|proprio_travel"] = {"end_depth_mae_mm": 2., "end_slip_mae_mm": 2.,
                                "low_squeeze": {"end_depth_mae_mm": .6, "end_slip_mae_mm": .6}}
    gates = G.evaluate_gates(r, True)
    assert gates["low_squeeze"]["best_models"]["proprio"] == "rule|proprio_travel"
    assert gates["low_squeeze"]["best_slip_models"]["proprio"] == "rule|proprio_travel"
    assert not gates["clearly_better"]


def test_low_squeeze_metrics_and_majority_baseline():
    probes = [G.probe(sample(d, s), "a") for d, s in [(9.5, 20), (6., 40), (6., 40), (2., 20), (9.5, 60)]]
    m = G.metrics(probes, [1., 2., 3., 4., 100.], [0, 1, 0, 0, 0], slip_err=[.1, .2, .3, .4, 10.])
    assert m["low_squeeze"]["n_probes"] == 4
    assert m["low_squeeze"]["end_depth_mae_mm"] == 2.5
    assert m["low_squeeze"]["end_slip_mae_mm"] == pytest.approx(.25)
    assert m["end_slip_by_squeeze"]["40"]["mae_mm"] == pytest.approx(.25)
    assert m["low_squeeze"]["bottom_vs_false_accuracy"] == pytest.approx(2 / 3)
    assert m["low_squeeze"]["bottom_vs_false_majority_accuracy"] == pytest.approx(2 / 3)
    assert m["bottom_vs_false_majority_accuracy"] == .5
    m = G.metrics(probes[-1:], [1.], [0])
    assert m["low_squeeze"]["n_probes"] == 0
    assert m["low_squeeze"]["end_depth_mae_mm"] is None
    assert m["low_squeeze"]["bottom_vs_false_accuracy"] is None
    r = results()
    for v in r.values():
        v["low_squeeze"] = m["low_squeeze"]
    gates = G.evaluate_gates(r, True)
    assert not gates["clearly_better"]
    assert gates["end_depth"] and gates["end_slip"]
    json.dumps(gates, allow_nan=False)


def collector_tree():
    import ast
    source = Path(__file__).resolve().parents[1] / "hdmi_gates/hdmi_lab.py"
    return source, ast.parse(source.read_text())


def collector_args(monkeypatch, argv):
    import argparse
    import ast
    import math
    from types import SimpleNamespace as NS
    source, tree = collector_tree()
    start = next(i for i, n in enumerate(tree.body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "parser" for t in n.targets))
    end = next(i for i, n in enumerate(tree.body) if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Attribute) and t.attr == "out" for t in n.targets))
    seeds = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "parse_seeds")
    env = {"argparse": argparse, "math": math, "Path": Path, "__doc__": "CPU parser test",
           "AppLauncher": NS(add_app_launcher_args=lambda parser: None)}
    monkeypatch.setattr(sys, "argv", [str(source), *argv])
    exec(compile(ast.Module(body=[seeds, *tree.body[start:end]], type_ignores=[]), str(source), "exec"), env)
    return env["args"]


@pytest.mark.parametrize("value", ["0.02", "0.1", "1.0"])
def test_collector_alignment_args(monkeypatch, value):
    args = collector_args(monkeypatch, ["g2b", "--out", "unused", "--g2c", "--g2c-states", "aligned",
                                       "--g2c-align-tol-deg", value])
    assert args.g2c_align_tol_deg == float(value)
    assert args.g2c_states == ["aligned"]
    args = collector_args(monkeypatch, ["g2b", "--out", "unused"])
    assert args.g2c_align_tol_deg is None
    assert args.g2c_states == ["aligned", "tilted"]


@pytest.mark.parametrize("extra", [["--g2c-align-tol-deg", "0.1"],
    ["--g2c", "--g2c-align-tol-deg", "0.019"], ["--g2c", "--g2c-align-tol-deg", "1.01"],
    ["--g2c", "--g2c-align-tol-deg", "nan"], ["--g2c", "--g2c-align-tol-deg", "inf"],
    ["--g2c", "--g2c-states", "off_hole"], ["--g2c", "--g2c-states"]])
def test_collector_invalid_alignment_args(monkeypatch, extra):
    with pytest.raises(SystemExit) as exc:
        collector_args(monkeypatch, ["g2b", "--out", "unused", *extra])
    assert exc.value.code == 2


@pytest.mark.parametrize("tilts,status,quiet,n_moves,error", [
    ([.3, .18, .08], "done", True, 2, None),
    ([.08], "done", True, 0, None),
    ([.3] * 5, "done", True, 4, None),
    ([.3], "cap", True, 1, "alignment_cap"),
    ([.3], "done", False, 1, "alignment_settle_timeout")])
def test_alignment_correction_cpu(tilts, status, quiet, n_moves, error):
    import ast
    from types import SimpleNamespace as NS
    source, tree = collector_tree()
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_g2b")
    align = next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == "align_placement")

    class Pose:
        def __init__(self, p, q=None):
            self.p = np.asarray(p)
            self.R = np.eye(3)

        def to_transformation_matrix(self):
            mat = np.eye(4)
            mat[:3, 3] = self.p
            return mat

        def inv(self):
            return Pose(-self.p)

        @classmethod
        def from_matrix(cls, mat):
            return cls(mat[:3, 3])

    moves, inhands, corrections = [], [], []
    plug = Pose([.1, .2, .3])
    vertices = np.array([[-.001, -.002, -.01], [.001, .002, -.01], [0, 0, .01]]) + plug.p
    task = NS(_update_render=lambda: None, hole_pose=Pose([0, 0, 0]),
              prism=NS(vertices=vertices, get_pose=lambda: plug))

    def inhand(prism):
        assert prism is task.prism
        inhands.append(Pose([len(inhands) * .001, 0, 0]))
        return inhands[-1]

    def travel(goal, phase, **kw):
        moves.append((goal, phase, kw))
        return status

    sequence = iter(tilts)
    env = {"np": np, "Pose": Pose, "task": task, "robot": NS(get_inhand_pose=inhand, gripper_center_to_ee=lambda p: p),
           "placement_tilt": lambda: next(sequence), "args": NS(g2c_align_tol_deg=.1),
           "t3d": NS(quaternions=NS(mat2quat=lambda r: [1, 0, 0, 0])),
           "travel": travel, "correct_xy": lambda xy: corrections.append(xy) or quiet,
           "settle": lambda: quiet, "top": .5, "CLEAR": .0015, "FREE_SPEED": .01}
    exec(compile(ast.Module(body=[align], type_ignores=[]), str(source), "exec"), env)
    logged, failure = env["align_placement"](np.array([.02, .03]))
    assert failure == error
    assert len(moves) == len(inhands) == n_moves
    assert logged == tilts if error is None else logged == tilts[:1]
    for i, (goal, phase, kw) in enumerate(moves):
        assert phase == "placement"
        assert kw == {"cap": 17., "v": .01, "straight": True}
        np.testing.assert_allclose(goal.p, [.02 - i * .001, .03, .5115])
    assert len(corrections) == (0 if status == "cap" else n_moves)


def test_collector_states_and_output_tag():
    import ast
    from types import SimpleNamespace as NS
    source, tree = collector_tree()
    assignments = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            for target in n.targets:
                if isinstance(target, ast.Name) and target.id in ("configurations", "tag"):
                    assignments.setdefault(target.id, n)
    args = NS(g3=False, g2c=True, g2c_states=["aligned"], exp="g2b", g2c_squeeze_n=20., g2c_align_tol_deg=.1)
    env = {"args": args, "phis": [0., 1.], "rot": 0., "dx": 0., "noise": None, "seed": 1, "depth": .05}
    code = compile(ast.Module(body=[assignments["configurations"], assignments["tag"]], type_ignores=[]), str(source), "exec")
    exec(code, env)
    assert [state for state, _, _ in env["configurations"]] == ["aligned", "aligned"]
    assert env["tag"].endswith("_q20_a0.1")
    args.g2c_states = ["tilted"]
    exec(code, env)
    assert all(state == "tilted" for state, _, _ in env["configurations"])
    args.g2c = False
    args.g2c_align_tol_deg = None
    exec(code, env)
    assert len(env["configurations"]) == 8
    assert env["tag"].endswith("_q20")


def test_straight_travel_cpu_cap():
    import ast
    import torch
    from types import SimpleNamespace as NS
    from scipy.spatial.transform import Rotation
    source, tree = collector_tree()
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_g2b")
    funcs = [n for n in run.body if isinstance(n, ast.FunctionDef) and n.name in ("travel", "line_deviation")]
    steps, commands, paths = [], [], []
    pose = NS(p=np.zeros(3), R=np.eye(3))

    def straight_qs(q0, p1, R1):
        paths.append((p1, R1))
        return torch.stack([q0, torch.tensor([.00008, 0., 0.])])

    def fk(qs):
        return NS(ee_position=qs, ee_quaternion=torch.tensor([[1., 0., 0., 0.]] * len(qs)))

    robot = NS(_arm_ids=[0, 1, 2], robot=NS(data=NS(joint_pos=torch.zeros((1, 3)))),
               get_ee_pose=lambda: pose, get_gripper_center_pose=lambda: pose,
               set_arm=lambda q, dq, **kw: commands.append(kw),
               planner=NS(motion_gen=NS(kinematics=NS(get_state=fk))))
    task = NS(plan_success=True, _update_render=lambda: None, _step=lambda _: steps.append(1),
              _tactile_manager=NS(tactiles={f"{side}_tactile": NS(get_attach_pose=lambda: pose)
                                          for side in ("left", "right")}))
    env = {"np": np, "torch": torch, "task": task, "robot": robot, "dt": 1 / 120,
           "speed": .001, "PATH_DEV_MAX": .0005, "path_fixes": [], "straight_qs": straight_qs,
           "HOLD_RELIEF_MAX": 600, "force": lambda: (0., 18. if steps else 0.),
           "t3d": NS(quaternions=NS(quat2mat=lambda q: Rotation.from_quat(np.roll(q, -1)).as_matrix()))}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(source), "exec"), env)
    goal = NS(p=np.array([.00008, 0., 0.]), R=np.eye(3))
    assert env["travel"](goal, "placement", cap=17., v=.01, straight=True) == "cap"
    assert len(paths) == len(steps) == 1
    np.testing.assert_allclose(paths[0][0], goal.p)
    assert all(command["force"] is False for command in commands)



def test_per_frame_slip_labels_and_rotation():
    s = sample(slip=-1.6)
    p = G.probe(s, "a")
    np.testing.assert_allclose(p["slip_mm"], -1.6 * np.arange(2, 9) / 8)
    assert p["end_slip"] == pytest.approx(-1.6)
    assert len(p["slip_mm"]) == len(p["depth"]) == len(p["X"])
    changed = copy.deepcopy(s)
    changed["trace"][-1]["prism"][2] += .01
    q = G.probe(changed, "a")
    np.testing.assert_array_equal(p["slip_mm"], q["slip_mm"])
    assert p["slip"] != q["slip"]  # unloaded residual is a separate label
    for r in s["trace"]:
        r["gc"][3:] = [0., 1., 0., 0.]  # gc z points down in world
    assert G.probe(s, "a")["end_slip"] == pytest.approx(1.6)


def test_slip_clip_and_nominal_floor_rule():
    np.testing.assert_array_equal(G.clip_slip([-100, -5, 0, 2, 100]), [-5, -5, 0, 2, 2])
    np.testing.assert_array_equal(G.rule_slip([8., 10., 12.], 10.), [0., 0., -2.])
    p = G.probe(sample(slip=-2.), "a")
    p["P"][-1, 2] = 13.
    report = G.evaluate([p])
    assert report["learning_skipped"]
    assert set(report["results"]) == {"rule|proprio_travel"}
    assert report["results"]["rule|proprio_travel"]["end_slip_mae_mm"] == pytest.approx(1.)
    assert not report["gates_eval"]["all"]
    json.dumps(report, allow_nan=False)


def test_slip_regression_metrics_and_missing_baseline():
    probes = [G.probe(sample(slip=s), g) for s, g in [(-1., "a"), (-2., "b"), (-.5, "c")]]
    report = G.evaluate(probes)
    assert not report["learning_skipped"]
    for m in report["results"].values():
        assert m["end_slip_mae_mm"] is not None
        assert m["n_slip_probes"] == 3
        assert m["low_squeeze"]["end_slip_mae_mm"] == m["end_slip_mae_mm"]
        assert m["end_slip_by_squeeze"]["20"]["mae_mm"] == m["end_slip_mae_mm"]
    json.dumps(report, allow_nan=False)
    s = sample()
    s["trace"] = s["trace"][1:]
    p = G.probe(s, "a")
    assert p["end_slip"] is None and np.isnan(p["slip_mm"]).all()
    report = G.evaluate([p, G.probe(s, "b")])
    for m in report["results"].values():
        assert m["end_slip_mae_mm"] is None
    assert not report["gates_eval"]["end_slip"]
    json.dumps(report, allow_nan=False)


def test_ridge_fold_isolation_and_prediction_clips(monkeypatch):
    from sklearn.base import BaseEstimator, RegressorMixin
    trained = []

    class ForcedRegressor(RegressorMixin, BaseEstimator):
        def fit(self, x, y):
            np.testing.assert_allclose(x.mean(0), 0., atol=1e-6)
            trained.append(y.copy())
            self.output_ = -1000. if y.min() < 0 else 1000.
            return self

        def predict(self, x):
            return np.full(len(x), self.output_)

    monkeypatch.setattr(G, "RidgeCV", lambda alphas: ForcedRegressor())
    probes = [G.probe(sample(d, slip=s), g) for d, s, g in [(9.5, -1., "a"), (6., -2., "b")]]
    report = G.evaluate(probes)
    assert len(trained) == 8
    labels = [p[k] for p in probes for k in ("depth", "slip_mm")]
    assert all(any(np.array_equal(y, label) for label in labels) for y in trained)
    for fs in ("proprio", "tactile"):
        m = report["results"][f"ridge|{fs}"]
        assert m["end_depth_mae_mm"] == pytest.approx(3.25)
        assert m["end_slip_mae_mm"] == pytest.approx(3.5)
