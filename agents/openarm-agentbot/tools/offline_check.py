"""CPU-only M5 acceptance check. No simulator, subprocess, or live proposer."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openarm_agent.graph.exec_graph import check_graph  # noqa: E402
from openarm_agent.registry.skill_registry import Registry  # noqa: E402
from openarm_agent.graph.edit.digest import digest  # noqa: E402
from openarm_agent.graph.edit.ops import apply  # noqa: E402
from openarm_agent.graph.edit.gate import evaluate  # noqa: E402
from openarm_agent.graph.edit.propose import propose, propose_loop  # noqa: E402

FIX = ROOT / "openarm_agent/tests/fixtures"
REPLAY = FIX / "replay"  # recorded M1-5 / M3 / M4 runs and the M5 live2 reply (copied from var/runs)
EXPECTED_JOBS = {"policy.vla_n17_150k.v1", "stop.vla_proprio.v1", "pipeline.pour_water.v2"}


def inputs():
    g1 = json.loads((FIX / "graph_pour_water_v1.json").read_text())
    g2 = json.loads((FIX / "graph_pour_water_v2.json").read_text())
    reply = json.loads((FIX / "graph_edit_reply_m4.json").read_text())
    reg = Registry(ROOT / "registry/registry.json")
    # Reconstruct the pre-proposal snapshot in memory. Saved M4 candidates and
    # candidate containers referencing them cannot be overlaid onto themselves.
    removed = {n["id"] for n in reply["new_components"]}
    while True:
        dependent = {i for i, n in reg.nodes.items() if removed.intersection(n.get("components", []))}
        if dependent <= removed:
            break
        removed |= dependent
    for node_id in removed:  # historical replay: drop them whatever their later status/evidence (M4 admission)
        reg.nodes.pop(node_id)
    # This replay is not a clean pre-M4 world: the handler contract and these
    # edges exist because of M4. The live test checks whether the proposer can
    # pick the right existing capability from evidence, without the M4 label.
    for edge in reg.edges:
        if (edge.get("via") or "").startswith("M4:"):
            edge["via"] = edge["via"][3:].lstrip()
    return g1, g2, reply, reg


def reproduce():
    records = []
    for path, seed in (("m3/data/m3_fresh_g5v1.episodes.jsonl", 4180),
                       ("m1_5/data/m15_fresh.episodes.jsonl", 4111)):
        signals = REPLAY / "m1_5/data/m15_fresh.signals.jsonl" if path.startswith("m1_5/") else None
        rows = digest(REPLAY / path, signals_path=signals)
        if signals is not None:
            early = next(r for r in rows if r["seed"] == 4111)
            late = next(r for r in rows if r["seed"] == 4142)
            assert "tilted_before_vla_start" in early["flags"]
            assert abs(early["tilt_at_vla_start_deg"] - 89.9) < 0.1
            assert "tilted_before_vla_start" not in late["flags"]
            assert abs(late["tilt_at_vla_start_deg"] - 1.3) < 0.1
            assert early["onset_evidence"] == late["onset_evidence"] == "vla_step0"
        selected = next(r for r in rows if r["seed"] == seed)
        assert "tilted_before_vla_pick_stop" in selected["flags"]
        assert selected["handoff_tilt_deg"] > 30
        assert "handoff_tilt_deg" in selected["gt_fields"]
        assert all(len(json.dumps(r).encode()) < 1000 for r in rows)
        records.append(selected)
    g1, _, _, _ = inputs()
    # Traverse every branch before first reaching vla_pick (rather than node order).
    seen, todo = set(), [g1["start"]]
    while todo:
        node = todo.pop()
        if node == "vla_pick" or node in seen:
            continue
        seen.add(node)
        todo.extend(e["dst"] for e in g1["edges"] if e["src"] == node)
    assert seen == {"approach_pick"}
    assert [r["seed"] for r in records] == [4180, 4111]
    return records


def clear():
    g1, g2, reply, reg = inputs()
    assert json.dumps(apply(g1, reply["ops"]), sort_keys=True) == json.dumps(g2, sort_keys=True)
    stubs = deepcopy(reply["new_components"])
    initial = evaluate(g1, reply["ops"], reg, stubs)
    assert initial["verdict"] == "runnable", initial["structural_issues"]
    pipeline = deepcopy(Registry(ROOT / "registry/registry.json").nodes["pipeline.pour_water.v2"])
    pipeline.update(status="candidate", evidence=[])  # as proposed, before its M4 admission evidence existed
    stubs.append(pipeline)
    graph = dict(g1, pipeline_id=pipeline["id"])
    result = evaluate(graph, reply["ops"], reg, stubs)
    assert result["verdict"] == "runnable", result["issues"]
    assert {j["node"] for report in result["impact"] for j in report["jobs"]} == EXPECTED_JOBS
    return result


def reject():
    g1, _, reply, reg = inputs()
    gt = deepcopy(g1)
    gt["edges"][0]["gt"] = True
    bad = [(gt, [], "GT edge"),
           (g1, [{"op": "add_edge", "src": "approach_pick", "on": "done", "dst": "vla_pick"}], "has 2 edges"),
           (g1, [{"op": "insert_node", "index": 1,
                  "node": {"id": "orphan", "op": "end", "component": [], "outcomes": [],
                           "args": {"result": "failure"}}}], "unreachable")]
    for graph, ops, issue in bad:
        result = evaluate(graph, ops, reg)
        assert result["verdict"] == "rejected"
        assert any(issue in i for i in result["structural_issues"]), result
    labels = [label for _, _, label in bad]
    shadow = deepcopy(reg.nodes["motion.skills.v1"])
    shadow.update(status="candidate", evidence=[])
    evidence = deepcopy(reply["new_components"][0])
    evidence["evidence"] = [{"passed": True, "pins": ["motion.skills.v1"], "run": "fabricated"}]
    uncoupled = deepcopy(reply["new_components"][0])
    uncoupled["slot"] = "motion.unregistered"
    unknown_ops = deepcopy(reply["ops"])
    next(op["node"] for op in unknown_ops if op["op"] == "insert_node")["op"] = "invented_handler"
    for ops, stubs, issue in (
        ([], [shadow], "stub motion.skills.v1 shadows an existing registry node"),
        (reply["ops"], [evidence], f"stub {evidence['id']} carries evidence"),
        (reply["ops"], [uncoupled], f"stub {uncoupled['id']}: slot motion.unregistered has no registry couplings"),
        (unknown_ops, reply["new_components"], "node approach_pick_direct: unknown op invented_handler"),
    ):
        result = evaluate(g1, ops, reg, stubs)
        assert result["verdict"] == "rejected"
        assert any(issue in i for i in result["structural_issues"]), result
        labels.append(issue)
    return labels


def recorded_proposer():
    g1, _, reply, reg = inputs()
    prompts = []

    def recorded(prompt):
        prompts.append(prompt)
        return json.dumps(reply)

    proposal = propose(reproduce(), g1, reg, llm=recorded)
    assert len(prompts) == 1
    assert all(key in prompts[0] for key in ("digest", "graph", "registry_nodes", "op_schema"))
    result = evaluate(g1, proposal["ops"], reg, proposal["new_components"])
    assert result["verdict"] == "runnable", result["issues"]
    return result


def recorded_retry():
    g1, _, reply, reg = inputs()
    bad = json.loads((FIX / "graph_edit_reply_bad.json").read_text())
    replies, prompts = iter((bad, reply)), []

    def recorded(prompt):
        prompts.append(prompt)
        return json.dumps(next(replies))

    result = propose_loop(reproduce(), g1, reg,
                          lambda p: evaluate(g1, p["ops"], reg, stubs=p["new_components"]),
                          llm=recorded)
    assert len(prompts) == len(result["attempts"]) == 2
    first, second = result["attempts"]
    assert first["gate"]["verdict"] == "rejected"
    assert any("unreachable" in issue for issue in first["gate"]["structural_issues"])
    assert all(issue in prompts[1] for issue in first["gate"]["structural_issues"])
    assert second["gate"]["verdict"] == "runnable"
    assert result["final"] == 1
    return result


def live_reply_retry():
    g1, _, reply, reg = inputs()
    labels = (FIX / "graph_edit_reply_label_only.json").read_text()
    parsed = propose([], g1, reg, llm=lambda p: labels)
    result = evaluate(g1, parsed["ops"], reg, parsed["new_components"])
    issue = "edit changes no behaviour: only component labels or the graph id differ"
    assert result["verdict"] == "rejected" and issue in result["structural_issues"]
    raw = (REPLAY / "m5_asl/live2/reply_0.txt").read_text()
    original = json.loads(raw)
    assert parsed["ops"] == original["ops"]
    for key, value in original["new_components"][0].items():
        assert parsed["new_components"][0][key] == value
    replies, prompts = iter([raw, json.dumps(reply)]), []
    def recorded(prompt):
        prompts.append(prompt)
        return next(replies)
    result = propose_loop([], g1, reg,
                          lambda p: evaluate(g1, p["ops"], reg, p["new_components"]), llm=recorded)
    assert len(prompts) == len(result["attempts"]) == 2 and result["final"] == 1
    first = result["attempts"][0]
    assert first == {"proposal": None, "raw_reply": raw[:4000], "gate": {
        "verdict": "rejected", "structural_issues": ["reply invalid: invalid candidate registry node"]}}
    assert raw[:4000] in prompts[1]
    assert result["attempts"][1]["gate"]["verdict"] == "runnable"
    return result


def main():
    lines, failures = [], 0
    for label, fn in (("(a) REPRODUCE", reproduce), ("(b) CLEAR", clear),
                      ("(c) REJECT", reject), ("(d) RECORDED PROPOSER", recorded_proposer),
                      ("(e) GATE FEEDBACK RETRY", recorded_retry),
                      ("(f) LIVE REPLY REGRESSIONS", live_reply_retry)):
        try:
            result = fn()
            detail = ""
            if label.startswith("(a)"):
                detail = "; " + ", ".join(f"{r['seed']}={r['handoff_tilt_deg']:.6f} deg" for r in result)
                detail += "; 4111 step0≈89.9 flagged; 4142 step0≈1.3 not flagged"
            elif label.startswith("(f)"):
                detail = "; label-only rejected; invalid live2 reply -> runnable M4; final=1"
            elif label.startswith("(e)"):
                detail = "; rejected (unreachable) -> runnable; final=1; verbatim gate feedback"
            elif label.startswith("(b)"):
                detail = f"; canonical v2 match; jobs={sorted(EXPECTED_JOBS)}; episodes={result['episodes']}"
            elif label.startswith("(c)"):
                detail = "; GT edge, duplicate outcome edge, unreachable node, shadowing stub, evidence stub, uncoupled slot, unknown op refused"
            lines.append(f"{label}: PASS{detail}")
        except Exception as exc:
            failures += 1
            lines.append(f"{label}: FAIL {type(exc).__name__}: {exc}")
    lines.append("OFFLINE CHECK: " + ("FAIL" if failures else "PASS"))
    output = "\n".join(lines) + "\n"
    print(output, end="")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
