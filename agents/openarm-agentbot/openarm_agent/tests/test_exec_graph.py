"""M3 execution graph: static checks, the walker, and call-for-call equivalence of the graph handlers with
run_hybrid_deploy + main's recovery call (functions extracted from runner, which would launch Isaac Sim)."""
import ast
import copy
import importlib
import json
from pathlib import Path

import pytest

importlib.import_module("test_robo_api")  # installs the stubs
EG = importlib.import_module("openarm_agent.graph.exec_graph")
SR = importlib.import_module("openarm_agent.registry.skill_registry")
vla_stops = importlib.import_module("openarm_agent.vla.stops")

FIX = Path(__file__).parent / "fixtures"
G0 = json.loads((FIX / "graph_pour_water_v0.json").read_text())
G1 = json.loads((FIX / "graph_pour_water_v1.json").read_text())
REG = SR.Registry(FIX / "registry_m2.json")
SUBTASKS = {"PICK_AND_PLACE_MUG": ["pick", "place", "retract"], "POUR_BOTTLE": ["pour"]}
STOPS = {"pick": {}, "place": {}}


def test_both_graphs_pass_the_static_and_registry_checks():
    assert EG.check_graph(G0, REG) == []
    assert EG.check_graph(G1, REG) == []


def test_graph_components_are_the_m15_deploy_bom():
    assert set(EG.bom_of(G1)) == set(REG.nodes["pipeline.pour_water.v1"]["components"]) == set(EG.bom_of(G0))


def test_the_m15_graph_is_not_deployable_because_of_its_gt_edges():
    g = dict(G0, deployable=True)
    issues = EG.check_graph(g, REG)
    assert "deployable graph has a GT edge harness_check -done-> end" in issues
    assert "deployable graph has a GT edge harness_check -not_done-> recover_pour" in issues


def test_check_graph_finds_structural_problems():
    g = copy.deepcopy(G1)
    g["edges"] = [e for e in g["edges"] if not (e["src"] == "pour_gate" and e["on"] == "refused")]
    g["nodes"].append({"id": "orphan", "op": "open_hand", "component": [], "args": {}, "outcomes": ["done"]})
    g["edges"].append({"src": "orphan", "on": "done", "dst": "orphan", "verifier": "verifier.placed_g5.v2", "gt": False})
    g["edges"].append({"src": "retract", "on": "oops", "dst": "end", "verifier": None, "gt": False})
    issues = EG.check_graph(g, REG)
    assert "pour_gate outcome 'refused' has 0 edges" in issues
    assert "orphan is unreachable" in issues and "orphan never reaches an end node" in issues
    assert "edge retract -oops->: 'oops' is not an outcome of retract" in issues
    assert any("verifier verifier.placed_g5.v2 not in the graph's components" in i for i in issues)


def test_check_graph_reports_an_uncovered_component():
    g = copy.deepcopy(G1)
    for n in g["nodes"]:
        n["component"] = ["place.mat_open.v1" if c == "place.mat_measure.v1" else c for c in n["component"]]
    assert any(i.startswith("uncovered COUPLED_WITH place.mat_open.v1") for i in EG.check_graph(g, REG))


def scripted(outcomes):
    calls = []

    def handler(node, ctx):
        calls.append(node["id"])
        return outcomes.get(node["id"], "done")
    return calls, {op: handler for op in {n["op"] for n in G0["nodes"]} if op != "end"}


@pytest.mark.parametrize("outcomes, path", [
    ({"vla_pick": "lifted", "vla_place": "released", "pour_gate": "poured"},
     ["approach_pick", "vla_pick", "grasp_carry", "approach_place", "vla_place", "open_hand", "retract", "pour_gate"]),
    ({"vla_pick": "released", "pour_gate": "refused"},
     ["approach_pick", "vla_pick", "open_hand", "retract", "pour_gate", "recover_place"]),
    ({"vla_pick": "none"}, ["approach_pick", "vla_pick", "recover_pick"]),
])
def test_the_walker_follows_outcomes(outcomes, path):
    calls, handlers = scripted(outcomes)
    out = EG.run(G1, handlers, {})
    assert calls == path and out["end"] == "end" and out["result"] == "harness"
    assert [t["node"] for t in out["trace"]] == path + ["end"]


def test_the_walker_marks_gt_edges_in_the_trace():
    calls, handlers = scripted({"vla_pick": "released", "pour_gate": "poured", "harness_check": "not_done"})
    out = EG.run(G0, handlers, {})
    assert calls[-2:] == ["harness_check", "recover_pour"]
    assert next(t for t in out["trace"] if t["node"] == "harness_check")["gt"] is True


def test_the_walker_refuses_an_unknown_outcome_and_loops():
    _, handlers = scripted({"vla_pick": "dropped"})
    with pytest.raises(RuntimeError, match="vla_pick: outcome 'dropped'"):
        EG.run(G1, handlers, {})
    loop = {"id": "g", "start": "a", "nodes": [{"id": "a", "op": "x", "outcomes": ["done"]}],
            "edges": [{"src": "a", "on": "done", "dst": "a"}]}
    with pytest.raises(RuntimeError, match="exceeded 5 steps"):
        EG.run(loop, {"x": lambda n, c: "done"}, {}, max_steps=5)


# --- equivalence with run_hybrid_deploy ------------------------------------------------------------------------
class Scenario:
    """Records every robot call; the stop rules, pour gate and harness answer from a script."""

    def __init__(self, pick, place, pour_ok, task_done):
        self.pick, self.place, self.pour_ok, self.task_done = pick, place, pour_ok, task_done
        self.calls = []

    def __getattr__(self, name):  # api.<method>(...) -> recorded, returns a dict
        def call(*args, **kwargs):
            if name == "vla_act":
                kwargs["until"](None)
                self.calls.append((name, args))
                return {"steps": 1}
            self.calls.append((name, args, tuple(sorted((k, repr(v)) for k, v in kwargs.items()))))
            if name in ("check", "check_quiet"):
                return {"task_done": self.task_done, "subtask": {"mug_placed": self.task_done}}
            if name == "_obs_data":
                return {"mug_pos": [0.3, 0.2, 0.6]}
            return {}
        return call

    def make_tools(self):
        scenario = self

        class Tools:
            def pour(self):
                scenario.calls.append(("pour",))
                if not scenario.pour_ok:
                    raise RuntimeError("pour: mug is not placed yet (perceived)")

            def check(self):
                return {"mug_placed_est": scenario.pour_ok}
        return Tools()

    def recover(self, reason, results):
        self.calls.append(("recover", reason))
        return True, f"{reason}+recovered", True, {"stop": "skill_done"}


def stop_class(scenario, segment):
    class Stop:
        def __init__(self, **kw):
            self.event, self.z_close = None, 0.8

        def __call__(self, backend):
            self.event = scenario.pick if segment == "pick" else scenario.place
            return True
    return Stop


@pytest.fixture
def p0(monkeypatch):
    source = ast.parse((Path(EG.__file__).resolve().parents[1] / "runtime" / "runner.py").read_text())
    names = ("run_hybrid_deploy", "graph_handlers", "run_graph_episode", "left_hand_bodies")
    funcs = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in names]
    namespace = {"without_approach_offsets": lambda offsets: offsets, "np": __import__("numpy")}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "runtime/runner.py", "exec"), namespace)
    return namespace


SCENARIOS = [("lifted", "released", True, True), ("lifted", None, True, True), ("lifted", "released", False, False),
             ("released", None, True, True), ("released", None, True, False), (None, None, True, False)]


def old_flow(p0, s):
    """main(): run_hybrid_deploy, then run_recovery when the hybrid did not pass."""
    passed, reason, results = p0["run_hybrid_deploy"](s, SUBTASKS, None, 400, None, s.make_tools, STOPS)
    if not passed:
        passed, reason, _, _ = s.recover(reason, results)
    return passed, reason


@pytest.mark.parametrize("script", SCENARIOS)
def test_graph_v0_makes_the_same_calls_as_run_hybrid_deploy(p0, monkeypatch, script):
    old, new = Scenario(*script), Scenario(*script)
    for s, run in ((old, lambda: old_flow(p0, old)), (new, None)):
        monkeypatch.setattr(vla_stops, "PickStop", stop_class(s, "pick"))
        monkeypatch.setattr(vla_stops, "ReleaseStop", stop_class(s, "place"))
        if run:
            want = run()
        else:
            handlers, ctx = p0["graph_handlers"](s, SUBTASKS, None, 400, None, s.make_tools, STOPS, s.recover)
            passed, reason, _, results, _ = p0["run_graph_episode"](G0, handlers, ctx, s)
    assert new.calls == old.calls
    assert (passed, reason) == want


def test_graph_v1_ends_after_the_pour_without_the_gt_recovery(p0, monkeypatch):
    s = Scenario("lifted", "released", True, False)  # 4109: G5 accepted, harness says not done
    monkeypatch.setattr(vla_stops, "PickStop", stop_class(s, "pick"))
    monkeypatch.setattr(vla_stops, "ReleaseStop", stop_class(s, "place"))
    handlers, ctx = p0["graph_handlers"](s, SUBTASKS, None, 400, None, s.make_tools, STOPS, s.recover)
    passed, reason, _, results, _ = p0["run_graph_episode"](G1, handlers, ctx, s)
    assert (passed, reason) == (False, "POUR_BOTTLE_failed")
    assert not any(c[0] == "recover" for c in s.calls)
    assert results["graph"]["end"] == "end"


# --- M4: graph v2 (pick approach from above) ---------------------------------------------------------------------
G2 = json.loads((FIX / "graph_pour_water_v2.json").read_text())


def test_graph_v2_is_v1_plus_the_clear_approach_and_its_fallback():
    assert G2["deployable"] and EG.check_graph(G2) == []
    v1, v2 = copy.deepcopy(G1), copy.deepcopy(G2)
    pick = next(n for n in v2["nodes"] if n["id"] == "approach_pick")
    assert pick["args"].pop("clear_m") == 0.03 and pick["component"].pop() == "motion.approach_clear.v1"
    assert pick["outcomes"] == ["done", "missed"]
    pick["outcomes"] = ["done"]
    direct = [n for n in v2["nodes"] if n["id"] == "approach_pick_direct"]
    assert direct and direct[0]["args"]["from_idle"] and direct[0]["args"]["clear_m"] is None
    v2["nodes"].remove(direct[0])
    extra = [e for e in v2["edges"] if "approach_pick_direct" in (e["src"], e["dst"])]
    assert [(e["src"], e["on"], e["dst"]) for e in extra] == [("approach_pick", "missed", "approach_pick_direct"),
                                                             ("approach_pick_direct", "done", "vla_pick")]
    v2["edges"] = [e for e in v2["edges"] if e not in extra]
    for g in (v1, v2):
        g.pop("id")
    assert v1 == v2


@pytest.mark.parametrize("script", SCENARIOS)
def test_graph_v2_makes_v1_calls_except_the_pick_approach_path(p0, monkeypatch, script):
    calls = []
    for graph in (G1, G2):
        s = Scenario(*script)
        monkeypatch.setattr(vla_stops, "PickStop", stop_class(s, "pick"))
        monkeypatch.setattr(vla_stops, "ReleaseStop", stop_class(s, "place"))
        handlers, ctx = p0["graph_handlers"](s, SUBTASKS, None, 400, None, s.make_tools, STOPS, s.recover)
        passed, reason, _, results, _ = p0["run_graph_episode"](graph, handlers, ctx, s)
        calls.append(s.calls)
    first = calls[1][0]
    assert first[0] == "run_skill_to_approach" and ("clear_m", "0.03") in first[2]
    assert [c[0] for c in calls[1][1:3]] == ["check_quiet", "_obs_data"]  # v2's handoff diagnostics
    stripped = [(first[0], first[1], tuple(kv for kv in first[2] if kv[0] != "clear_m"))] + calls[1][3:]
    assert stripped == calls[0]
    assert "diag_gt" in results["segments"][0] and results["graph"]["trace"][0]["outcome"] == "done"


class Missed(Scenario):
    """The clear approach misses once (proprio), then the fallback reaches."""

    def __getattr__(self, name):
        call = super().__getattr__(name)
        if name != "run_skill_to_approach":
            return call

        def approach(*args, **kwargs):
            call(*args, **kwargs)
            return {"reached": "clear_m" not in kwargs}
        return approach


def test_graph_v2_falls_back_to_the_v1_approach_from_idle_on_a_proprio_miss(p0, monkeypatch):
    s = Missed("lifted", "released", True, True)
    s.look_idle_pose = {"pos": [0.1, 0.3, 0.8], "quat": [1, 0, 0, 0]}
    monkeypatch.setattr(vla_stops, "PickStop", stop_class(s, "pick"))
    monkeypatch.setattr(vla_stops, "ReleaseStop", stop_class(s, "place"))
    handlers, ctx = p0["graph_handlers"](s, SUBTASKS, None, 400, None, s.make_tools, STOPS, s.recover)
    passed, reason, _, results, _ = p0["run_graph_episode"](G2, handlers, ctx, s)
    trace = [(t["node"], t.get("outcome")) for t in results["graph"]["trace"][:3]]
    assert trace == [("approach_pick", "missed"), ("approach_pick_direct", "done"), ("vla_pick", "lifted")]
    names = [c[0] for c in s.calls]
    i = names.index("move_hand")
    assert names[i + 1] == "run_skill_to_approach" and ("clear_m", "None") not in s.calls[i + 1][2]
    assert s.calls[i][1] == ("left", s.look_idle_pose)
