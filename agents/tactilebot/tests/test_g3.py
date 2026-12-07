"""G3 CPU contracts and control logic; never import hdmi_lab."""
import copy
import json
import socket
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hdmi_gates"))
import g2b_analyze as G
import g3_policy as P
import g3_infer_server as S
import g3_analyze as A
from test_g2b_analyze import sample


@pytest.fixture
def probes(tmp_path):
    for group in range(2):
        np.save(tmp_path / f"g2b_{group}.npy", np.array([sample(s, group) for s in range(4)], dtype=object))
    return G.load(tmp_path)[0]


@pytest.mark.parametrize("features", ["tactile", "ft"])
def test_readout_socket_and_features(probes, features):
    model = S.Readout(probes, features, length=4)
    rows = sample(2)["trace"]
    x, used = G.trace_features(rows)
    np.testing.assert_array_equal(x, probes[2]["x"])
    request = P.message(rows, policy=features)
    assert not ({"prism", "plug_min_z", "slot_top_z", "step"} & request["rows"][0].keys())
    reply = model.predict(json.loads(P.encode(request)))
    assert reply["ok"] and reply["features"] == features
    assert sum(reply["class_probs"].values()) == pytest.approx(1.)
    assert reply["offset_mm"][0] >= 0 and reply["correction_direction"][0] <= 0
    assert reply["model_version"].startswith("g3-v1-")
    np.testing.assert_array_equal(model.summary(x[:8]), G.summary_features(
        G.fixed_sequence(x[:8, 276:] if features == "ft" else x[:8], 4)[None])[0])
    changed = copy.deepcopy(request)
    for r in changed["rows"]:
        r.update(prism=[900] * 7, plug_min_z=900, slot_top_z=900)
        if features == "ft" and "tactile" in r:
            for pad in r["tactile"].values():
                pad["marker"] = np.asarray(pad["marker"]) * 20
                pad["press_depth_ds"] = np.asarray(pad["press_depth_ds"]) + 30
    assert model.predict(changed) == reply
    with S.Server(0, model) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            received = P.query(rows, port, features)
            assert received == reply
            jam = P.query(rows, port, features, "jam_direction")
            assert jam["offset_mm"][0] >= 0 and jam["correction_direction"][0] < 0
            assert jam["direction_valid"]
            with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
                sock.sendall(b'{"kind":"bad"}\n')
                assert not json.loads(sock.makefile("rb").readline())["ok"]
            other = "ft" if features == "tactile" else "tactile"
            with pytest.raises(ValueError, match="mismatch"):
                P.query(rows, port, other)
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_request_drops_all_ground_truth_and_decisions():
    rows = sample()["trace"]
    encoded = P.encode(P.message(rows))
    assert encoded.endswith(b"\n")
    assert b'prism' not in encoded and b'plug_min_z' not in encoded
    for state, action in [("aligned", "push"), ("tilted", "upright"), ("offset", "translate"), ("jam", "unjam")]:
        assert P.decide(state, 0, 5) == action
    assert P.decide("offset", 5, 5) == "stop"
    assert P.decide("tilted", 0, 5, uprighted=True) == "translate"
    assert P.decide("tilted", 0, 5, uprighted=False) == "upright"
    assert P.decide("aligned", 5, 5) == "push"
    assert P.push_status(31, 10.5, 10) == "bottomed"
    assert P.push_status(25, 2, 10) == "jam"
    assert P.push_status(20, 2, 10) == "continue"
    assert P.push_status(40, 10.5, 10, 45) == "cap"
    with pytest.raises(ValueError):
        P.decide("unknown", 0, 5)


def episodes(policy, n, successes):
    return [{"policy": policy, "success": i < successes, "collection_complete": True,
             "corrections": i % 3, "outcome": "success" if i < successes else "jam",
             "max_force_by_phase_N": {"push": 40.}} for i in range(n)]


def test_success_gates_and_wilson():
    r = A.evaluate(episodes("tactile", 10, 9) + episodes("ft", 10, 7))
    assert r["gates_eval"]["all"]
    assert r["policies"]["tactile"]["wilson95"] == pytest.approx([.59584997, .98212379])
    assert r["policies"]["tactile"]["failures"] == {"jam": 1}
    assert r["policies"]["ft"]["force_max_by_phase_N"]["push"] == 40.
    assert not A.evaluate(episodes("tactile", 10, 8) + episodes("ft", 10, 5))["gates_eval"]["all"]
    assert not A.evaluate(episodes("tactile", 10, 9) + episodes("ft", 10, 8))["gates_eval"]["all"]
    assert not A.evaluate(episodes("tactile", 10, 10))["gates_eval"]["all"]
    assert not A.evaluate([])["gates_eval"]["all"]
    row = episodes("tactile", 1, 1)[0]
    row["collection_complete"] = False
    assert A.evaluate([row])["policies"]["tactile"]["success_rate"] == 0.
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("state,jam_first,maximum,cap,success,corrections", [
    ("aligned", False, 5, False, True, 0),
    ("offset", False, 5, False, True, 1),
    ("tilted", False, 5, False, True, 1),
    ("aligned", True, 5, False, True, 1),
    ("aligned", True, 0, False, False, 0),
    ("offset", False, 0, False, False, 0),
    ("aligned", False, 5, True, False, 0)])
def test_collector_episode_cpu(state, jam_first, maximum, cap, success, corrections):
    import ast
    import time
    from types import SimpleNamespace as NS
    source = Path(__file__).resolve().parents[1] / "hdmi_gates/hdmi_lab.py"
    tree = ast.parse(source.read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_g2b")
    episode = next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == "run_g3_episode")
    position, normal = np.array([0., 0., .1]), [0.]
    pushes, queries, tip_calls, moves = [], [], [], []
    rec = NS(rows=[])
    rec.start = lambda: rec.rows.clear()
    rec.stop = lambda: rec.rows
    last = {"signed": 0.}

    class Pose:
        def __init__(self, p, q=None):
            self.p = np.array(p)

        def add_bias(self, delta, coord="world"):
            return Pose(self.p + delta)

    def log(phase):
        rec.rows.append({"phase": phase, "Fw_left": [0, 0, normal[0]], "Fw_right": [0, 0, 0]})
        last["signed"] = normal[0]

    def shift(delta, phase, **kw):
        moves.append((np.asarray(delta), phase, kw))
        position[:] += delta
        if phase == "push":
            pushes.append(1)
            if jam_first and len(pushes) == 1:
                position[2], normal[0] = .0965, 25.
            else:
                position[2], normal[0] = .1 - .0015 - .01077, 50. if cap else 35.
            log(phase)
            if cap:
                return "cap"
            assert kw["v"] == .001 and kw["cap"] == 45.
            assert kw["until"]()
            return "clear"
        normal[0] = 4. if phase == "approach" else 0.
        log(phase)
        return "contact" if phase == "approach" else "done"

    def travel(goal, phase, **kw):
        log(phase)
        return "done"

    def query(rows, port, policy, kind="probe"):
        queries.append(kind)
        label = state if len(queries) == 1 else "aligned"
        return {"state": label, "offset_mm": [1., 0.], "correction_direction": [-1., 0.], "direction_valid": True}

    def tip():
        tip_calls.append(1)
        low = -.002 if jam_first and len(pushes) == 1 else -.0095 if pushes else 0.
        return np.array([0., 0., low]), low

    robot = NS(get_gripper_center_pose=lambda: Pose(position), get_ee_pose=lambda: Pose(position),
               gripper_center_to_ee=lambda p: p)
    env = {"np": np, "time": time, "task": NS(_update_render=lambda: None), "robot": robot, "rec": rec,
           "args": NS(g3_port=0, g3_policy="tactile", g3_max_corrections=maximum, g3_episodes=1),
           "G3": NS(query=query, decide=P.decide, push_status=P.push_status, entered=P.entered),
           "force": lambda: (normal[0], normal[0]), "last": last, "shift": shift, "travel": travel,
           "settle": lambda: True, "tip": tip, "Pose": Pose,
           "t3d": NS(quaternions=NS(mat2quat=lambda r: [1, 0, 0, 0])), "slot_R": np.eye(3),
           "CAP": 14., "HOLD": (3., 6.), "STALL_DITHER": 13.5, "FREE_SPEED": .01,
           "CLEAR": .0015, "hole_depth": .01, "top": 0., "seed": 17}
    exec(compile(ast.Module(body=[episode], type_ignores=[]), str(source), "exec"), env)
    result = env["run_g3_episode"]({}, np.eye(3), .1, True)
    assert result["success"] is success
    assert result["corrections"] == corrections
    assert len(tip_calls) == 1
    if state == "offset" and maximum:
        assert any(phase == "correction" and delta[0] == pytest.approx(-.0007) for delta, phase, _ in moves)
    if jam_first and maximum:
        assert "jam_direction" in queries
        assert any(phase == "correction" and delta[0] == pytest.approx(-.0003) for delta, phase, _ in moves)


def test_g3_args_cpu(monkeypatch):
    from test_g2c_analyze import collector_args
    args = collector_args(monkeypatch, ["g2b", "--out", "unused", "--g3", "--g3-policy", "ft"])
    assert args.eps_velocity == .003 and args.g3_port == 9734
    for extra in [["--g3-episodes", "0"], ["--g3-max-corrections", "-1"], ["--eps-velocity", ".001"],
                  ["--g3-port", "0"], ["--g2c"]]:
        with pytest.raises(SystemExit):
            collector_args(monkeypatch, ["g2b", "--out", "unused", "--g3", *extra])


def test_aborted_batch_stays_in_denominator():
    rows = P.fill_missing(episodes("tactile", 2, 2), 10, "tactile", 1, "runtime_error")
    report = A.evaluate(rows)
    assert len(rows) == 10
    assert report["policies"]["tactile"]["success_rate"] == .2
    assert report["policies"]["tactile"]["failures"] == {"incomplete": 8}
    assert not report["gates_eval"]["all"]


def test_analyzer_cli(tmp_path):
    import subprocess
    rows = episodes("tactile", 10, 9) + episodes("ft", 10, 7)
    for row in rows:
        row["schema"] = "g3-v1"
    np.save(tmp_path / "g3_synthetic.npy", np.array(rows, dtype=object))
    out = tmp_path / "analysis/report.json"
    run = subprocess.run([sys.executable, str(Path(A.__file__)), "--data", str(tmp_path), "--out", str(out)],
                         capture_output=True, text=True, check=True)
    report = json.loads(out.read_text())
    assert report["gates_eval"]["all"]
    assert "gates PASS" in run.stdout
    assert report["policies"]["ft"]["n"] == 10
