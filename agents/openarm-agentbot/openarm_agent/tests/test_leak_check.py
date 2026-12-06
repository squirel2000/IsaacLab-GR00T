import json

from openarm_agent.registry import cards, leak_check


def test_text_rules_and_stable_baseline(tmp_path):
    rules = json.loads(leak_check.RULES.read_text())
    text = "task_done\nscene_obs and 16 mm\ntask_done_elsewhere"
    findings = list(leak_check.text_findings("card.md", text, rules))
    assert {(f["match"], f["line"]) for f in findings} == {("task_done", 1), ("scene_obs", 2), ("16 mm", 2)}
    path = tmp_path / "baseline.json"
    leak_check.update_baseline(findings, [], path)
    entries = leak_check.load_baseline(path)
    new, errors, count = leak_check.compare(findings, entries)
    assert new == [] and len(errors) == count == 3
    for entry in entries:
        entry["reason"] = "Historical harness reference"
    shifted = [dict(finding, line=finding["line"] + 10) for finding in findings]
    assert leak_check.compare(shifted, entries) == ([], [], 3)


def test_deployed_graph_versions():
    findings = leak_check.scan()
    assert any(f["file"].endswith("graph_pour_water_v3.json") and f["rule"] == "pour_targets_gt" for f in findings)
    assert not any(f["file"].endswith("graph_pour_water_v4.json") for f in findings)
    assert leak_check.compare(findings, leak_check.load_baseline())[:2] == ([], [])


def test_graph_flags_and_harness_operation():
    rules = json.loads(leak_check.RULES.read_text())
    path = cards.ROOT / "registry/graph_pour_water_v0.json"
    graph = json.loads(path.read_text())
    graph["deployable"] = True
    graph["nodes"][0]["gt"] = True
    findings = list(leak_check.graph_findings(path.name, graph, json.dumps(graph, indent=1), rules))
    assert any(f["rule"] == "harness_task_done" for f in findings)
    assert any(f["rule"] == "gt_flag" and f["match"].startswith("node ") for f in findings)
    assert any(f["rule"] == "gt_flag" and f["match"].startswith("edge ") for f in findings)
