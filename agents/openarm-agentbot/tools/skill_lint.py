"""Check registry, skill cards, deployable surfaces, and generated references."""
import argparse
import re

from openarm_agent.llm import prompt_modules
from openarm_agent.recovery.repair import REPAIR_API
from openarm_agent.registry import cards, leak_check, seeds
from openarm_agent.registry.skill_registry import Registry
from tools import build_api_doc


def _admission_files(registry, node):
    # Link pipeline and graph records by pipeline id or by their concrete BOM.
    def signature(record):
        return frozenset(record.get("components", []))

    graph_pipeline = node["id"].replace("graph.", "pipeline.", 1) if node["kind"] == "graph" else None
    pipelines = [n for n in registry.nodes.values() if n["kind"] == "pipeline" and
                 (n["id"] in (node["id"], graph_pipeline) or node["id"] in n.get("components", []) or
                  (node["kind"] == "graph" and signature(n) == signature(node)))]
    pipeline_ids = {p["id"] for p in pipelines}
    related_nodes = {node["id"], *pipeline_ids}
    files = set()
    for pipeline in pipelines:
        related_nodes.update(pipeline.get("components", []))
    for graph in registry.nodes.values():
        path = graph.get("artifact", {}).get("graph")
        if path and (graph["id"] == node["id"] or
                     graph["id"].replace("graph.", "pipeline.", 1) in pipeline_ids or
                     any(signature(p) == signature(graph) for p in pipelines)):
            files.add(path)
            related_nodes.add(graph["id"])
            related_nodes.update(graph.get("components", []))
    files.update(f"registry/cards/{registry.nodes[i]['slot']}.md" for i in related_nodes if i in registry.nodes)
    return pipeline_ids, files


def admission_errors(registry, node_id, findings):
    if node_id not in registry.nodes:
        return [f"{node_id}: unknown registry node"]
    node = registry.nodes[node_id]
    path = cards.CARD_DIR / f"{node['slot']}.md"
    errors = []
    if not path.exists():
        errors.append(f"{node_id}: slot card missing ({path.name})")
    else:
        text = path.read_text()
        hand = cards.sections(text)
        for section in ("Judging", "Flow", "Common failures and fixes"):
            if not hand.get(section) or "_TODO_" in hand[section]:
                errors.append(f"{node_id}: card section {section} requires completed hand text")
        if not re.search(r"(?m)^Review: reviewed \([^\n,]+, \d{4}-\d{2}-\d{2}\)\s*$", text):
            errors.append(f"{node_id}: card requires review (Review: draft or missing reviewed line)")
    if node_id not in seeds.passed_admission(registry):
        errors.append(f"{node_id}: no passed admission evidence on or pinning this node")
    pipelines, files = _admission_files(registry, node)
    for finding in findings:
        if finding["file"] in files or (finding["rule"] == "gt_component" and
                                               finding["match"].split(": ", 1)[0] in pipelines):
            errors.append(f"{node_id}: ground-truth leak in related pipeline/graph: {leak_check.describe(finding)}")
    return errors


def check(admit=None):
    registry = Registry(cards.REGISTRY)
    findings = leak_check.scan()
    new, baseline_errors, count = leak_check.compare(findings, leak_check.load_baseline())
    checks = {
        "registry": (registry.validate(), []),
        "build-cards": (cards.build(registry, check=True), []),
        "card citations": cards.lint(registry),
        "leak-check": ([leak_check.describe(f) for f in new] + baseline_errors, []),
        "seeds": seeds.seed_findings(registry),
        "build-api-doc": (build_api_doc.check(), []),
        "repair prompt API": prompt_modules.lint_api("repair", REPAIR_API),
    }
    if admit is not None:
        checks["admission"] = (admission_errors(registry, admit, findings), [])
    return checks, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admit", metavar="NODE_ID")
    checks, count = check(parser.parse_args().admit)
    print(f"Baselined findings: {count}")
    for name, (errors, warnings) in checks.items():
        for level, messages in (("ERROR", errors), ("WARN", warnings)):
            for message in messages:
                print(f"{level} {name}: {message}")
    print(cards._table(("Check", "Errors", "Warnings"),
                       ((name, len(errors), len(warnings)) for name, (errors, warnings) in checks.items())))
    return any(errors for errors, _ in checks.values())


if __name__ == "__main__":
    raise SystemExit(main())
