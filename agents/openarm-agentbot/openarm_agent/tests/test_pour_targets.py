"""Offline coverage of graph-selected pour targets and capture replay."""
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_robo_api  # Installs the offline trajectory-constant settings.
from openarm_agent.graph import exec_graph
from openarm_agent.registry.skill_registry import Registry
from openarm_agent.runtime.robo_api import POUR_TABLE_POSE
from tools import pour_target_check

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def runner():
    path = ROOT / "openarm_agent/runtime/runner.py"
    names = {"needs_perceived_pour_targets", "pose_estimate_failure", "make_tools", "run_recovery"}
    funcs = [node for node in ast.parse(path.read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    ns = {"args_cli": SimpleNamespace(vla_segment_steps=50, place_mode="measure"),
          "without_approach_offsets": lambda offsets: offsets, "grasp_residual": lambda: None}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), "exec"), ns)
    return ns


@pytest.mark.parametrize("version,perceived", [(3, False), (4, True)])
def test_main_and_recovery_tools_use_graph_targets(version, perceived, runner, monkeypatch):
    from openarm_agent.recovery import repair

    graph = exec_graph.load(ROOT / f"registry/graph_pour_water_v{version}.json")
    flag = runner["needs_perceived_pour_targets"](graph)
    assert flag is perceived
    poses = {"mug": object(), "mat": object(), "bottle": object()}
    expected = {"mat": poses["mat"], "bottle": poses["bottle"], "cabinet": POUR_TABLE_POSE} if perceived else None
    received = []

    def capture(*args, **kwargs):
        received.append(kwargs.get("pour_poses"))
        return SimpleNamespace()

    monkeypatch.setattr(repair, "RepairTools", capture)
    runner["make_tools"](None, {}, None, poses, None, perceived_pour_targets=flag)
    # End the recovery path after construction, before classification or robot calls.
    def stop(*args, **kwargs):
        capture(*args, **kwargs)
        raise RuntimeError("recovery tools constructed")

    monkeypatch.setattr(repair, "RepairTools", stop)
    with pytest.raises(RuntimeError, match="recovery tools constructed"):
        runner["run_recovery"](None, None, {}, None, poses, "test", {}, ROOT, perceived_pour_targets=flag)
    assert received == [expected, expected]


def test_missing_bottle_rejects_only_the_perception_graph(runner):
    poses = {"mug": object(), "mat": object(), "bottle": None}
    for version, expected in ((3, None), (4, "pose_estimate_failed")):
        graph = exec_graph.load(ROOT / f"registry/graph_pour_water_v{version}.json")
        flag = runner["needs_perceived_pour_targets"](graph)
        assert runner["pose_estimate_failure"](poses, flag) == expected


def test_v4_graph_is_admitted_and_deployed():
    registry = Registry(ROOT / "registry/registry.json")
    graph = exec_graph.load(ROOT / "registry/graph_pour_water_v4.json")
    assert exec_graph.check_graph(graph, registry) == []
    deployed = json.loads((ROOT / "registry/DEPLOYED.json").read_text())["pour_water"]
    assert deployed["pipeline"] == "pipeline.pour_water.v4"
    assert deployed["graph_md5"] == hashlib.md5((ROOT / deployed["graph_file"]).read_bytes()).hexdigest()
    for entry in ("pipeline.pour_water.v4", "graph.pour_water.v4"):
        node = registry.nodes[entry]
        assert node["status"] == "admitted"
        assert set(node["components"]) == set(exec_graph.bom_of(graph))


@pytest.mark.parametrize("bottle_quat,est_x,expected", [([1., 0., 0., 0.], .304, True), ([0., 0., 0., 1.], .304, True),
                                                         ([1., 0., 0., 0.], .315, False)])
def test_capture_rows_compare_actual_waypoints(tmp_path, capsys, bottle_quat, est_x, expected):
    """Bottle yaw is not gated (cylinder): a 180 deg GT yaw still passes; 15 mm position error fails."""
    cal = json.loads((ROOT / "assets/cal_sim640.json").read_text())
    bx, by = cal["mug_mat"]["bias_xy_m"]
    rows = [
        {"seed": 1, "object": "mug", "est_xy": [.3, .2]},
        {"seed": 1, "object": "mug_mat", "est_xy": [.3 + bx, by], "z_top": .605,
         "_diag": {"gt_xy": [.3, 0.], "gt_z": .6, "gt_quat": [1., 0., 0., 0.]}},
        {"seed": 1, "object": "bottle", "est_xy": [est_x, -.18], "z_top": .758,
         "gt_pos": [.3, -.18, .68], "gt_quat": bottle_quat},
    ]
    (tmp_path / "perception_rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    # GT table frame as the simulator observes it (WorkTable x 0.36 + tabletop 0.6); POUR_TABLE_POSE must match it.
    episode = {"seed": 1, "objects": {"cabinet": {"pos": [.36, 0., .6], "quat": [1., 0., 0., 0.]}}}
    (tmp_path / "episodes.jsonl").write_text(json.dumps(episode) + "\n")
    assert bool(pour_target_check.check(tmp_path, cal)) is expected
    output = capsys.readouterr().out
    assert "right_bottle_pour: 0.000 mm  0.000 deg" in output
    assert "right_cabinet_bottle_place: 0.000 mm  0.000 deg" in output
    if expected:
        assert "right_bottle_pick: 5.000 mm  0.000 deg" in output
        assert "PASS (1 seeds)" in output
    else:
        assert "right_bottle_pick: 15.297 mm  0.000 deg" in output  # 15 mm xy + 3 mm z
        assert "FAIL (1 seeds)" in output


def test_capture_rows_without_gt_table_fail(tmp_path, capsys):
    """The GT side needs the simulator table pose; it must not fall back to POUR_TABLE_POSE (that hid a 361 mm bug)."""
    cal = json.loads((ROOT / "assets/cal_sim640.json").read_text())
    rows = [{"seed": 1, "object": "mug_mat", "est_xy": [.3, 0.], "z_top": .605,
             "_diag": {"gt_xy": [.3, 0.], "gt_z": .6, "gt_quat": [1., 0., 0., 0.]}},
            {"seed": 1, "object": "bottle", "est_xy": [.3, -.18], "z_top": .758,
             "gt_pos": [.3, -.18, .68], "gt_quat": [1., 0., 0., 0.]}]
    (tmp_path / "perception_rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert not pour_target_check.check(tmp_path, cal)
