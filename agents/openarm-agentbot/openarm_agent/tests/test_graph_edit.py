"""M5 closed graph edits and static verification planning, entirely offline."""
import copy
import importlib
import importlib.util
import json
from pathlib import Path

import pytest

importlib.import_module("test_robo_api")  # installs stubs before other agent imports
from openarm_agent.graph.edit.digest import digest
from openarm_agent.graph.edit.ops import apply
from openarm_agent.graph.edit.gate import evaluate, write_proposal
from openarm_agent.graph.edit.propose import propose, propose_loop
from openarm_agent.registry.skill_registry import Registry

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("m5_offline_check", ROOT / "tools/offline_check.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)
G1 = json.loads((FIX / "graph_pour_water_v1.json").read_text())
REPLY = json.loads((FIX / "graph_edit_reply_m4.json").read_text())
REG = Registry(FIX / "registry_m2.json")


def test_reproduce_logged_failures_and_pre_pick_topology():
    records = CHECK.reproduce()
    assert records[0]["trace"][0] == ["approach_pick", "done"]
    assert records[1]["trace"] is None


def test_clear_reproduces_exact_v2_and_m4_impact():
    result = CHECK.clear()
    assert result["bom"][0] == "pipeline.pour_water.v2"
    assert not result["structural_issues"]
    assert result["episodes"] == sum({j["run"]: j["n"] for r in result["impact"]
                                      for j in r["jobs"] if j["run"]}.values())


def test_gate_refuses_gt_duplicate_edges_and_orphans():
    assert len(CHECK.reject()) == 7


def test_gate_rejects_shadowing_stub():
    stub = copy.deepcopy(REG.nodes["motion.skills.v1"])
    stub.update(status="candidate", evidence=[])
    result = evaluate(G1, [], REG, [stub])
    assert "stub motion.skills.v1 shadows an existing registry node" in result["structural_issues"]


@pytest.mark.parametrize("field,value", [
    ("evidence", [{"passed": True, "pins": ["motion.skills.v1"], "run": "fabricated"}]),
    ("legacy_evidence", ["fabricated"]),
    ("evidence", None),
])
def test_gate_rejects_stub_evidence(field, value):
    stub = copy.deepcopy(REPLY["new_components"][0])
    stub[field] = value
    result = evaluate(G1, REPLY["ops"], REG, [stub])
    assert f"stub {stub['id']} carries evidence" in result["structural_issues"]


def test_gate_rejects_uncoupled_stub_slot():
    stub = copy.deepcopy(REPLY["new_components"][0])
    stub["slot"] = "motion.unregistered"
    result = evaluate(G1, REPLY["ops"], REG, [stub])
    assert (f"stub {stub['id']}: slot motion.unregistered has no registry couplings; "
            "a human must register them before this edit can be costed") in result["structural_issues"]


def test_gate_rejects_unknown_inserted_node_op():
    graph, _, reply, reg = CHECK.inputs()
    ops = copy.deepcopy(reply["ops"])
    next(op["node"] for op in ops if op["op"] == "insert_node")["op"] = "invented_handler"
    result = evaluate(graph, ops, reg, reply["new_components"])
    assert "node approach_pick_direct: unknown op invented_handler" in result["structural_issues"]


@pytest.mark.parametrize("node", ["approach_pick", "end"])
def test_gate_rejects_unread_arg_keys(node):
    result = evaluate(G1, [{"op": "set_arg", "node": node, "key": "typo", "value": 1}], REG)
    assert any(f"node {node}:" in i and "unknown arg keys ['typo']" in i
               for i in result["structural_issues"])


def test_handler_contract_accepts_the_m3_m4_graphs_with_only_the_listed_doc_arg():
    from openarm_agent.graph.edit.gate import ARG_KEYS, DOC_ONLY_ARGS, KNOWN_OPS
    assert DOC_ONLY_ARGS == {"run_skills": {"skills"}}  # retract {"skills": "rest"}: no handler reads it
    assert ARG_KEYS["run_skills"] == {"skills"}
    assert ARG_KEYS["skill_approach"] == {"skill", "continuation", "clear_m", "from_idle"}
    assert ARG_KEYS["recover"] == {"reason"}
    assert ARG_KEYS["end"] == {"result", "reason"}
    for path in (FIX / "graph_pour_water_v1.json", FIX / "graph_pour_water_v2.json",
                 ROOT / "registry/graph_bench_approach_clear.json"):
        graph = json.loads(path.read_text())
        unread = []
        for node in graph["nodes"]:
            assert node["op"] in KNOWN_OPS, (path, node)
            extra = node["args"].keys() - ARG_KEYS[node["op"]]
            if extra:
                unread.append((node["id"], node["op"], sorted(extra)))
        assert unread == []
        result = evaluate(graph, [], REG)
        assert [i for i in result["structural_issues"] if "unknown arg keys" in i or "unknown op" in i] == []


def test_recorded_proposer_is_accepted_without_a_live_call():
    assert CHECK.recorded_proposer()["verdict"] == "runnable"


def test_apply_is_deeply_pure_in_both_directions():
    graph, ops = copy.deepcopy(G1), copy.deepcopy(REPLY["ops"])
    before_graph, before_ops = copy.deepcopy(graph), copy.deepcopy(ops)
    new = apply(graph, ops)
    assert graph == before_graph and ops == before_ops
    new["nodes"][1]["args"]["clear_m"] = 123
    new["nodes"][0]["component"].append("changed")
    assert graph == before_graph and ops == before_ops
    assert apply(graph, []) == graph and apply(graph, []) is not graph


@pytest.mark.parametrize("op", [
    {"op": "arbitrary", "node": "approach_pick"},
    {"op": "set_arg", "node": "unknown", "key": "x", "value": 1},
    {"op": "set_arg", "node": "approach_pick", "key": "x", "value": 1, "extra": 2},
    {"op": "add_component", "node": "unknown", "id": "x"},
    {"op": "add_outcome", "node": "unknown", "label": "x"},
    {"op": "insert_node", "node": G1["nodes"][0], "index": 1},
    {"op": "insert_node", "node": dict(G1["nodes"][0], id="new"), "index": -1},
    {"op": "insert_node", "node": dict(G1["nodes"][0], id="new"), "index": 999},
    {"op": "insert_node", "node": dict(G1["nodes"][0], id="new"), "index": True},
    {"op": "insert_node", "node": {"id": "new"}, "index": 1},
    {"op": "add_edge", "src": "unknown", "on": "done", "dst": "vla_pick"},
    {"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "unknown"},
    {"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "vla_pick", "index": -1},
    {"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "vla_pick", "index": 999},
    {"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "vla_pick", "gt": True},
    {"op": "redirect", "src": "approach_pick", "on": "missing", "dst": "vla_pick"},
    {"op": "set_id", "new_id": 1},
])
def test_ops_fail_with_index_and_preserve_input(op):
    graph = copy.deepcopy(G1)
    with pytest.raises(ValueError, match="op 1:"):
        apply(graph, [{"op": "set_id", "new_id": "temporary"}, op])
    assert graph == G1


def test_redirect_and_append_edge_defaults():
    graph = apply(G1, [{"op": "redirect", "src": "approach_pick", "on": "done", "dst": "end"}])
    assert graph["edges"][0]["dst"] == "end"
    graph = apply(G1, [{"op": "add_outcome", "node": "approach_pick", "label": "fallback"},
                       {"op": "add_edge", "src": "approach_pick", "on": "fallback", "dst": "end"}])
    assert graph["edges"][-1] == {"src": "approach_pick", "on": "fallback", "dst": "end",
                                    "verifier": None, "gt": False}
    with pytest.raises(ValueError, match="op 1: redirect needs exactly one edge"):
        apply(G1, [{"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "vla_pick"},
                   {"op": "redirect", "src": "approach_pick", "on": "done", "dst": "end"}])


def test_gate_does_not_allow_unsupplied_candidates_or_uncovered_pairs():
    reg = copy.deepcopy(REG)
    node = reg.nodes["motion.skills.v1"]
    node["status"] = "candidate"
    result = evaluate(G1, [], reg)
    assert result["verdict"] == "rejected"
    assert "motion.skills.v1: status candidate" in result["structural_issues"]
    reg = copy.deepcopy(REG)
    reg.nodes["motion.skills.v1"]["evidence"] = []
    reg.nodes["perception.sam3.v2"]["evidence"] = []
    reg.edges.append({"type": "COUPLED_WITH", "src": "motion.skills", "dst": "perception.sam3", "via": "test"})
    # An unrelated stub must not excuse this uncovered pair.
    stub = copy.deepcopy(REPLY["new_components"][0])
    stub["slot"] = "motion.skills"  # registered, but the stub is outside this graph's BOM
    result = evaluate(G1, [], reg, [stub])
    assert result["verdict"] == "rejected"
    assert any(i.startswith("uncovered COUPLED_WITH motion.skills.v1") for i in result["structural_issues"])


def test_gate_stubs_and_registry_are_not_mutated_and_jobs_are_only_data(tmp_path):
    g1, _, reply, reg = CHECK.inputs()
    before = copy.deepcopy((g1, reply, reg.nodes, reg.edges))
    result = evaluate(g1, reply["ops"], reg, reply["new_components"])
    assert (g1, reply, reg.nodes, reg.edges) == before
    write_proposal(tmp_path, result, reply)
    saved = json.loads((tmp_path / "proposal.json").read_text())
    assert saved["proposal"] == reply and saved["graph"] == result["graph"]
    assert saved["verdict"] == "runnable" and "episodes" in saved
    assert evaluate(g1, [{"op": "bad"}], reg)["verdict"] == "rejected"
    stub = copy.deepcopy(reply["new_components"][0])
    stub["status"] = "admitted"
    assert evaluate(g1, reply["ops"], reg, [stub])["verdict"] == "rejected"


def test_digest_selection_missing_trace_truth_and_size(tmp_path):
    def episode(seed, success, tilt):
        return {"seed": seed, "success": success, "reason": "x", "checks": {
            "segments": [{"vla": "place", "diag_gt": {"mug_tilt_deg": 100}},
                         {"vla": "pick", "event": "lifted", "diag_gt": {"mug_tilt_deg": tilt}}]}}
    rows = [episode(1, True, 30), episode(2, True, 31), episode(3, False, None),
            {"seed": 4, "success": False}, episode(5, False, 0)]
    rows[-1]["checks"]["graph"] = {"trace": [{"node": "x" * 2000, "outcome": "done"}]}
    path = tmp_path / "episodes.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    records = digest(path, G1)
    assert [r["seed"] for r in records] == [2, 3, 4, 5]
    assert records[0]["flags"] == ["tilted_before_vla_pick_stop"]
    assert all(r["trace"] is None for r in records)
    assert records[1]["handoff_tilt_deg"] is None and records[1]["flags"] == []
    assert records[-1]["flags"] == ["trace_omitted_size_limit"]
    assert all(len(json.dumps(r).encode()) < 1000 for r in records)


@pytest.mark.parametrize("reply", [
    "```json\n{}\n```", "[]", "{}", "{\"diagnosis\": 1, \"diagnosis\": 2}",
    json.dumps(dict(REPLY, extra="no")), json.dumps(dict(REPLY, diagnosis=[])),
    json.dumps(dict(REPLY, ops=[{"op": "execute_code", "code": "no"}])),
    json.dumps(dict(REPLY, new_components=[{"id": "partial", "status": "candidate"}])),
    json.dumps(dict(REPLY, new_components=[dict(REPLY["new_components"][0], status="admitted")])),
    json.dumps(dict(REPLY, new_components=REPLY["new_components"] * 2)),
    json.dumps(dict(REPLY, ops=[{"op": "set_arg", "node": "approach_pick", "key": "x", "value": float("nan")}])),
])
def test_proposer_strictly_refuses_bad_replies(reply):
    with pytest.raises(ValueError):
        propose([], G1, REG, llm=lambda prompt: reply)


def test_proposer_enforces_reply_budget_and_single_injected_call():
    calls = []
    def llm(prompt):
        calls.append(prompt)
        return json.dumps(REPLY)
    with pytest.raises(ValueError, match="oversized"):
        propose([], G1, REG, llm=llm, max_tokens=1)
    assert len(calls) == 1
    with pytest.raises(ValueError, match="positive integer"):
        propose([], G1, REG, llm=llm, max_tokens=0)


def test_digest_onset_sources_threshold_selection_and_yaw(tmp_path):
    import math

    def episode(seed, tilt=None, handoff=None):
        segments = [{"vla": "pick", "diag_gt": {"mug_tilt_deg": tilt}}]
        if handoff is not None:
            segments += [{"skill_approach": "first", "diag_gt": {"mug_tilt_deg": handoff}},
                         {"skill_approach": "later", "diag_gt": {"mug_tilt_deg": 99}}]
        return {"seed": seed, "success": True, "checks": {"segments": segments},
                "objects": {"mug": {"quat": [math.cos(math.pi / 8), 0, 0, -math.sin(math.pi / 8)]}}}

    episodes = tmp_path / "episodes.jsonl"
    signals = tmp_path / "signals.jsonl"
    episodes.write_text("\n".join(json.dumps(r) for r in
                                  [episode(1), episode(2), episode(3, handoff=31),
                                   episode(4, handoff=30), episode(5, tilt=80),
                                   episode(6, handoff=80)]))
    signals.write_text("\n".join(json.dumps(r) for r in [
        {"seed": 1, "segment": "place", "step": 0, "gt_mug_tilt": 99},
        {"seed": 1, "segment": "pick", "step": 1, "gt_mug_tilt": 99},
        {"seed": 1, "segment": "pick", "step": 0, "gt_mug_tilt": 31},
        {"seed": 2, "segment": "pick", "step": 0, "gt_mug_tilt": 30},
        {"seed": 6, "segment": "pick", "step": 0, "gt_mug_tilt": 1},
    ]))
    rows = digest(episodes, signals_path=signals)
    assert [r["seed"] for r in rows] == [1, 3, 5, 6]
    assert [r["onset_evidence"] for r in rows] == ["vla_step0", "approach_handoff", "none", "vla_step0"]
    assert rows[0]["tilt_at_handoff_deg"] is None
    assert rows[1]["tilt_at_vla_start_deg"] is None
    assert rows[1]["tilt_at_handoff_deg"] == 31
    assert rows[2]["flags"] == ["tilted_before_vla_pick_stop"]
    assert rows[3]["flags"] == ["tilted_before_vla_start"]  # either source suffices
    for row in rows:
        assert row["mug_yaw_deg"] == pytest.approx(-45)
        assert {"mug_yaw_deg", "tilt_at_handoff_deg", "tilt_at_vla_start_deg", "onset_evidence"} <= set(row["gt_fields"])
        assert len(json.dumps(row).encode()) < 1000


def test_digest_real_step_zero_and_missing_m3_onset():
    records = CHECK.reproduce()
    assert records[0]["onset_evidence"] == "none"
    assert records[0]["tilt_at_vla_start_deg"] is records[0]["tilt_at_handoff_deg"] is None
    assert records[1]["mug_yaw_deg"] == pytest.approx(44.2, abs=0.1)
    assert records[1]["tilt_at_vla_start_deg"] == pytest.approx(89.9, abs=0.1)


def test_recorded_gate_retry_corrects_unreachable_branch():
    assert CHECK.recorded_retry()["final"] == 1


@pytest.mark.parametrize("budget,verdict,expected,final", [
    (0, "rejected", 0, None), (1, "rejected", 1, None),
    (2, "rejected", 2, None), (9, "rejected", 2, None),
    (2, "runnable", 1, 0), (2, "other", 1, None),
])
def test_propose_loop_call_bounds_and_verbatim_feedback(budget, verdict, expected, final):
    prompts, gated = [], []
    issue = 'node "orphan": unreachable; keep this exact text\nwith newline'

    def llm(prompt):
        prompts.append(prompt)
        return json.dumps(REPLY)

    def gate(proposal):
        gated.append(proposal)
        return {"verdict": verdict, "structural_issues": [issue], "graph": {"large": "omitted"}}

    result = propose_loop([], G1, REG, gate, llm=llm, max_calls=budget)
    assert len(prompts) == len(gated) == len(result["attempts"]) == expected
    assert result["final"] == final
    assert all("graph" not in attempt["gate"] for attempt in result["attempts"])
    if expected == 2:
        assert prompts[1].startswith(prompts[0])
        assert json.dumps(REPLY) in prompts[1] and issue in prompts[1]
    if prompts:
        assert all(text in prompts[0] for text in
                   ("registered couplings", "registry_edges", "cannot add registry edges", "evidence only"))


@pytest.mark.parametrize("budget", [-1, True, 1.5])
def test_propose_loop_rejects_invalid_budget_before_call(budget):
    def unexpected(*args):
        pytest.fail("unexpected call")
    with pytest.raises(ValueError, match="max_calls"):
        propose_loop([], G1, REG, unexpected, llm=unexpected, max_calls=budget)


def test_propose_loop_retries_parse_errors_once():
    calls = []
    def llm(prompt):
        calls.append(prompt)
        return "invalid JSON"
    result = propose_loop([], G1, REG, lambda p: pytest.fail("must not gate invalid data"), llm=llm)
    assert len(calls) == 2
    assert result["final"] is None
    assert all(a["proposal"] is None for a in result["attempts"])
    assert "invalid JSON" in calls[1]


def test_replay_redacts_m4_edge_labels_without_dropping_couplings():
    original = Registry(ROOT / "registry/registry.json")
    _, _, _, replay = CHECK.inputs()
    assert len(original.edges) == len(replay.edges)
    for before, after in zip(original.edges, replay.edges):
        expected = copy.deepcopy(before)
        if (expected.get("via") or "").startswith("M4:"):
            expected["via"] = expected["via"][3:].lstrip()
        assert after == expected


def test_live_propose_harness_with_fake_cli_only(tmp_path, monkeypatch):
    from types import SimpleNamespace

    spec = importlib.util.spec_from_file_location("m5_live_harness", ROOT / "tools/live_propose.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.OUT.name == "live3"
    prompts = []
    replies = iter([json.loads((FIX / "graph_edit_reply_bad.json").read_text()), REPLY])

    def fake_cli(prompt):
        prompts.append(prompt)
        return SimpleNamespace(text=json.dumps(next(replies)), input_tokens=123, output_tokens=45,
                               cache_read_tokens=67, wall_s=0.5)

    monkeypatch.setattr(module, "CodexCli", lambda *args, **kwargs: fake_cli)
    monkeypatch.setattr(module, "OUT", tmp_path)
    line = module.main()
    assert line == "verdict=runnable attempts=2 ops_equal_m4=True"
    saved = json.loads((tmp_path / "proposal.json").read_text())
    assert saved["final"] == 1
    assert saved["usage"] == [{"input_tokens": 123, "output_tokens": 45,
                               "cache_read_tokens": 67, "wall_s": 0.5}] * 2
    for index in range(2):
        assert (tmp_path / f"prompt_{index}.txt").read_text() == prompts[index]
        assert json.loads((tmp_path / f"reply_{index}.txt").read_text()) == saved["attempts"][index]["proposal"]
    assert '"tilt_at_vla_start_deg": 89.' in prompts[0]


def test_prompt_has_complete_candidate_schema_example_and_handler_contract():
    from openarm_agent.graph.edit.gate import ARG_KEYS
    prompts = []
    propose([], G1, REG, llm=lambda p: prompts.append(p) or json.dumps(REPLY))
    prompt = prompts[0]
    payload = json.loads(prompt.split("\n")[-1])
    example = payload["candidate_stub_example"]
    assert set(example) == set(payload["candidate_stub_schema"])
    assert example["status"] == "candidate" and example["evidence"] == []
    assert example["config"] == example["artifact"] == {}
    assert type(example["version"]) is int and example["version"] >= 1
    assert type(example["deployable"]) is bool
    assert {op: set(keys) for op, keys in payload["handler_arg_keys"].items()} == ARG_KEYS
    for op, keys in ARG_KEYS.items():
        assert f"{op}:" in prompt
        for key in keys:
            assert f"{key}:" in prompt
    assert "version: integer >= 1" in prompt
    assert "Component ids are labels for the registry and do not change behaviour" in prompt
    assert "behaviour changes need op/arg/edge changes" in prompt
    assert "documentation only" in prompt and "clear_path" in prompt


@pytest.mark.parametrize("ops", [[], [{"op": "set_id", "new_id": "renamed"}],
    [{"op": "set_arg", "node": "approach_pick", "key": "skill", "value": "pick"}]])
def test_gate_rejects_empty_id_only_and_same_value_edits(ops):
    result = evaluate(G1, ops, REG)
    assert "edit changes no behaviour: only component labels or the graph id differ" in result["structural_issues"]


def test_live_reply_label_only_rejected_and_invalid_reply_retried():
    assert CHECK.live_reply_retry()["final"] == 1


@pytest.mark.parametrize("error", [ValueError("LLM failed"), RuntimeError("CLI failed")])
def test_propose_loop_call_exceptions_propagate(error):
    calls = []
    def llm(prompt):
        calls.append(prompt)
        raise error
    with pytest.raises(type(error), match=str(error)):
        propose_loop([], G1, REG, lambda p: pytest.fail("unexpected gate"), llm=llm)
    assert len(calls) == 1


@pytest.mark.parametrize("raw", ["invalid JSON", "x" * 5000,
    json.dumps(dict(REPLY, new_components=[{"id": "partial"}]))])
def test_invalid_reply_feedback_is_bounded_and_retried(raw):
    prompts, gated = [], []
    replies = iter([raw, json.dumps(REPLY)])
    def llm(prompt):
        prompts.append(prompt)
        return next(replies)
    def gate(p):
        gated.append(p)
        return {"verdict": "runnable", "structural_issues": []}
    result = propose_loop([], G1, REG, gate, llm=llm)
    assert result["final"] == 1 and len(gated) == 1
    first = result["attempts"][0]
    assert first["proposal"] is None and first["raw_reply"] == raw[:4000]
    assert first["gate"]["verdict"] == "rejected"
    assert first["gate"]["structural_issues"][0].startswith("reply invalid: ")
    assert raw[:4000] in prompts[1]
