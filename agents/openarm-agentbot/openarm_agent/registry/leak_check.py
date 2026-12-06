"""Static ground-truth reference checks for deployed skill surfaces."""

import json
import re
from pathlib import Path

from openarm_agent.registry import cards
from openarm_agent.registry.skill_registry import Registry

RULES = cards.ROOT / "registry/leak_rules.json"
BASELINE = cards.ROOT / "registry/leak_baseline.json"


def _file(path, root):
    return path.relative_to(root).as_posix()


def _finding(file, rule, match, line, reason):
    return dict(file=file, rule=rule, match=match, line=line, reason=reason)


def text_findings(file, text, rules):
    for rule in rules["text"]:
        for match in re.finditer(rule["regex"], text):
            yield _finding(file, rule["id"], match[0], text.count("\n", 0, match.start()) + 1, rule["reason"])


def _value_lines(text, key, value):
    pattern = rf'{json.dumps(key)}\s*:\s*{re.escape(json.dumps(value))}(?=\s*[,}}])'
    return [text.count("\n", 0, m.start()) + 1 for m in re.finditer(pattern, text)]


def graph_findings(file, graph, text, rules):
    if graph.get("deployable") is not True:
        return
    reasons = rules["graph"]
    gt_lines = iter(_value_lines(text, "gt", True))
    for node in graph["nodes"]:
        node_id = node["id"]
        op = node["op"]
        line = next(iter(_value_lines(text, "id", node_id)), 1)
        if op == "pour_gate" and node.get("args", {}).get("pour_targets") != "perception":
            targets = node.get("args", {}).get("pour_targets")
            yield _finding(file, "pour_targets_gt", f"{node_id}: pour_targets={targets!r}",
                           line, reasons["pour_targets_gt"])
        if op == "harness_task_done":
            yield _finding(file, op, node_id, line, reasons[op])
        if node.get("gt") is True:
            yield _finding(file, "gt_flag", f"node {node_id}", next(gt_lines, line), reasons["gt_flag"])
    for edge in graph["edges"]:
        if edge.get("gt") is True:
            match = f"edge {edge['src']} / {edge['on']} -> {edge['dst']}"
            yield _finding(file, "gt_flag", match, next(gt_lines, 1), reasons["gt_flag"])


def scan(root=cards.ROOT):
    root = Path(root)
    rules = json.loads((root / "registry/leak_rules.json").read_bytes())
    path = root / "registry/registry.json"
    registry_text = path.read_text()
    registry = Registry(path, data=json.loads(registry_text))
    gt_slots = set(rules["gt_slots"])
    slots = set()
    findings = []
    for node in registry.nodes.values():
        if node["kind"] != "pipeline" or node.get("deployable") is not True:
            continue
        slots.add(node["slot"])
        for component in node.get("components", []):
            item = registry.nodes.get(component, {})
            slot = item.get("slot")
            # Registry GT and deploy versions can share a card slot.
            if slot in gt_slots or component.rsplit(".", 1)[0] in gt_slots:
                match = f"{node['id']}: {component}"
                lines = _value_lines(registry_text, "id", node["id"])
                findings.append(_finding(_file(path, root), "gt_component", match, next(iter(lines), 1),
                                         rules["pipeline"]["gt_component"]))
            elif slot is not None:
                slots.add(slot)
    for slot in sorted(slots - gt_slots):
        path = root / "registry/cards" / f"{slot}.md"
        if path.exists():
            findings.extend(text_findings(_file(path, root), cards.hand_text(path.read_text()), rules))
    for path in sorted((root / "openarm_agent/llm/prompts").rglob("*.md")):
        findings.extend(text_findings(_file(path, root), path.read_text(), rules))
    graph_paths = set((root / "registry").glob("graph*.json"))
    graph_paths.update(root / n["artifact"]["graph"] for n in registry.nodes.values()
                       if n["kind"] == "graph" and n.get("artifact", {}).get("graph"))
    for path in sorted(graph_paths):
        if path.is_file():
            text = path.read_text()
            findings.extend(graph_findings(_file(path, root), json.loads(text), text, rules))
    return sorted(findings, key=lambda f: (f["file"], f["line"], f["rule"], f["match"]))


def key(finding):
    return tuple(finding[name] for name in ("file", "rule", "match"))


def compare(findings, baseline):
    """Return (new findings, baseline errors, baselined finding count)."""
    keys = set()
    errors = []
    for entry in baseline:
        reason = (entry.get("reason") or "").strip()
        if not reason or reason.casefold().startswith("todo"):
            errors.append(f"{entry['file']}: {entry['rule']} {entry['match']}: baseline reason required")
        keys.add(key(entry))
    new = [finding for finding in findings if key(finding) not in keys]
    return new, errors, len(findings) - len(new)


def load_baseline(path=BASELINE):
    return json.loads(path.read_bytes()) if path.exists() else []


def update_baseline(findings, baseline, path=BASELINE):
    entries = {key(entry): entry for entry in baseline}
    for finding in findings:
        file, rule, match = key(finding)
        entries.setdefault((file, rule, match), dict(file=file, rule=rule, match=match, reason="TODO"))
    path.write_text(json.dumps(list(entries.values()), indent=1, ensure_ascii=False) + "\n")


def describe(finding):
    return "{file}:{line}: {rule} [{match}] {reason}".format(**finding)
