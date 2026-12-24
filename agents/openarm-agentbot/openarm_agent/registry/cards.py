"""Build and read slot cards while leaving the hand-written text intact."""

import json
import re
from pathlib import Path

import yaml

from openarm_agent.registry.seeds import parse_seeds

ROOT = Path(__file__).resolve().parents[2]
CARD_DIR = ROOT / "registry/cards"
REGISTRY = ROOT / "registry/registry.json"
COMMONS = ROOT.parent / "shared" / "commons"
BLOCK = re.compile(r"(?m)^<!-- card:gen:(\w+) -->\r?\n.*?^<!-- /card:gen:\1 -->[^\S\r\n]*", re.S)
HAND_SECTIONS = ("Judging", "Flow", "Verified parameters", "Common failures and fixes", "Typical cost", "Contract")

# The card is the only skill document (decision D3, 2026-12-15). Its "## Contract" section holds one ```yaml block in
# the schema of agents/shared/skillkit/references/skill_contract.md; the runtime, skill-lint and the SKILL.md view read it.
CONTRACT_SCHEMA = "skillkit/contract@1"
APPLIES_SRC = {"demo_video", "demo_glove", "demo_tracker", "demo_depth", "robot_traj", "script", "spec",
               "measured", "prior", "suggested", "human"}
CONTRACT_KEYS = ("verb", "agent_stepped", "embodiment", "objects", "inputs", "outputs", "pre", "post", "outcomes",
                 "budget", "monitor", "requires", "binding", "couples", "coupled_with", "symptoms", "reports", "tests",
                 "safety")
CONTRACT = re.compile(r"(?ms)^## Contract[^\S\r\n]*\r?\n(?:(?!^## ).)*?^```yaml[^\S\r\n]*\r?\n(.*?)^```")


def _read(path):
    return path.read_bytes().decode("utf-8")


def _table(columns, rows):
    def row(values):
        return "| " + " | ".join(str(v).replace("|", r"\|").replace("\n", " ") for v in values) + " |"

    return "\n".join([row(columns), row(["---"] * len(columns)), *(row(values) for values in rows)])


def _value(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False) if value is not None else "—"


def _seed_union(evidence, split):
    seeds = sorted(set().union(*(parse_seeds(e.get("seeds")) or set() for e in evidence if e.get("split") == split)))
    ranges = []
    for seed in seeds:
        if ranges and seed == ranges[-1][1] + 1:
            ranges[-1][1] = seed
        else:
            ranges.append([seed, seed])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges) or "—"


def _block(name, body):
    return f"<!-- card:gen:{name} -->\n{body}\n<!-- /card:gen:{name} -->"


def generated(registry, slot):
    versions = registry.in_slot(slot)
    current = (registry.in_slot(slot, "admitted") or versions)[-1]
    ids = {node["id"] for node in versions}
    pipelines = sorted((n["id"], n["status"]) for n in registry.nodes.values()
                       if n["kind"] == "pipeline" and ids.intersection(n.get("components", [])))
    edges, failures = [], set()
    for edge in registry.edges:
        src, dst, kind = edge["src"], edge["dst"], edge["type"]
        if kind == "CAN_RECOVER":
            if src == slot:
                failures.add(dst.removeprefix("failure:"))
        else:
            if src == slot:
                edges.append(("out", kind, dst, _value(edge.get("via"))))
            if dst == slot:
                edges.append(("in", kind, src, _value(edge.get("via"))))
    failure_text = ", ".join(sorted(failures)) or "—"
    header = [
        f"Kind: {current['kind']}",
        _table(("Version", "Status", "Deployable", "dev seeds", "admission seeds"),
               ((n["id"], n["status"], n["deployable"], _seed_union(n.get("evidence", []), "dev"),
                 _seed_union(n.get("evidence", []), "admission")) for n in versions)),
        "**Pipelines**\n\n" + _table(("Pipeline", "Status"), pipelines),
        "**Edges**\n\n" + _table(("Direction", "Type", "Other slot", "Via"), sorted(edges)),
        "CAN_RECOVER: " + failure_text,
    ]
    params = [(section, key, _value(value)) for section in ("config", "artifact")
              for key, value in sorted(current.get(section, {}).items())]
    history = [(n["id"], n["status"], n.get("note") or "—") for n in versions
               if n["status"] in ("rejected", "retired")]
    evidence = []
    for node in versions:
        rows = [(e.get("run", "—"), e.get("split", "—"), _value(e.get("seeds")),
                 f"{_value(e.get('pass'))}/{_value(e.get('n'))}", e.get("passed", "—"),
                 e.get("gate", "—"), e.get("report") or "—")
                for e in sorted(node.get("evidence", []), key=lambda entry: entry.get("run", ""))]
        evidence.append(f"### {node['id']}\n\n" +
                        _table(("Run", "Split", "Seeds", "Pass/n", "Passed", "Gate", "Report"), rows))
    return {
        "header": _block("header", "\n\n".join(header)),
        "params": _block("params", f"Version: {current['id']}\n\n" + _table(("Section", "Key", "Value"), params)),
        "history": _block("history", _table(("Version", "Status", "Note"), history) +
                          "\n\nCAN_RECOVER: " + failure_text),
        "evidence": _block("evidence", "\n\n".join(evidence)),
    }


def _template(slot, blocks):
    return (
        f"# {slot}\n{blocks['header']}\n\nReview: draft\n\n"
        f"## Judging\n_TODO_\n\n## Flow\n_TODO_\n\n"
        f"## Verified parameters\n{blocks['params']}\n_TODO_\n\n"
        f"## Common failures and fixes\n{blocks['history']}\n_TODO_\n\n"
        f"## Typical cost\n_TODO_\n\n## Contract\n_TODO_\n\n## Evidence\n{blocks['evidence']}\n"
    )


def build(registry, *, slot=None, check=False, directory=CARD_DIR):
    """Create or refresh cards, returning missing, stale or malformed card messages."""
    slots = sorted({n["slot"] for n in registry.nodes.values()})
    if slot is not None:
        if slot not in slots:
            return [f"unknown slot {slot}"]
        slots = [slot]
    errors = []
    for name in slots:
        path = directory / f"{name}.md"
        blocks = generated(registry, name)
        if not path.exists():
            if check:
                errors.append(f"{path.name}: missing card")
            else:
                directory.mkdir(parents=True, exist_ok=True)
                path.write_bytes(_template(name, blocks).encode())
            continue
        original = _read(path)
        matches = list(BLOCK.finditer(original))
        if [match[1] for match in matches] != list(blocks):
            errors.append(f"{path.name}: missing, duplicated or misordered generated blocks")
            continue
        stale = [match[1] for match in matches if match[0] != blocks[match[1]]]
        if stale and check:
            errors.append(f"{path.name}: stale blocks {', '.join(stale)}")
        elif stale:
            path.write_bytes(BLOCK.sub(lambda match: blocks[match[1]], original).encode())
    return errors


def hand_text(text):
    return BLOCK.sub(lambda match: "\n" * match[0].count("\n"), text)


def sections(text):
    parts = re.split(r"(?m)^## ([^\r\n]+)\r?$", hand_text(text))
    return {title: body.strip() for title, body in zip(parts[1::2], parts[2::2]) if title in HAND_SECTIONS}


def contract(text):
    """The parsed ```yaml block of the card's Contract section, or None when the card has none."""
    match = CONTRACT.search(hand_text(text))
    return yaml.safe_load(match[1]) if match else None


def _taxonomy(commons):
    data = yaml.safe_load((commons / "recovery_taxonomy.yaml").read_text(encoding="utf-8"))
    return set(data["status"]), set(data["classes"])


def _failure_codes(commons, verb):
    path = commons / "failures" / f"{verb}.yaml"
    if not path.exists():
        return None
    return {row["code"]: row for row in yaml.safe_load(path.read_text(encoding="utf-8")).get("codes", [])}


def contract_errors(name, data, commons=COMMONS):
    """Schema, status, recovery-class and failure-code checks of one parsed contract."""
    if not isinstance(data, dict):
        return [f"{name}: contract is not a mapping"]
    errors = [f"{name}: contract schema {data.get('schema')!r} != {CONTRACT_SCHEMA}"] \
        if data.get("schema") != CONTRACT_SCHEMA else []
    errors += [f"{name}: contract misses {key}" for key in CONTRACT_KEYS if key not in data]
    if "applies_when" in data:
        conditions = data["applies_when"]
        if not isinstance(conditions, list):
            errors.append(f"{name}: applies_when must be a list")
        else:
            seen = set()
            for row in conditions:
                if not isinstance(row, dict):
                    errors.append(f"{name}: applies_when item must be a mapping")
                    continue
                for key in ("id", "cond", "check"):
                    if not isinstance(row.get(key), str) or not row[key].strip():
                        errors.append(f"{name}: applies_when missing {key}")
                ident = row.get("id")
                if isinstance(ident, str) and ident.strip():
                    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", ident):
                        errors.append(f"{name}: applies_when id {ident} must be snake_case")
                    if ident in seen:
                        errors.append(f"{name}: applies_when duplicate id {ident}")
                    seen.add(ident)
                if not isinstance(row.get("src"), str) or row["src"] not in APPLIES_SRC:
                    errors.append(f"{name}: applies_when unknown src {row.get('src')}")
    statuses, classes = _taxonomy(commons)
    for outcome, status in (data.get("outcomes") or {}).items():
        if status not in statuses:
            errors.append(f"{name}: outcome {outcome} maps to unknown status {status}")
    budget = data.get("budget") or {}
    if not isinstance(budget.get("steps"), int) or not budget.get("source"):
        errors.append(f"{name}: budget needs integer steps and a source")
    codes = _failure_codes(commons, data.get("verb"))
    for row in data.get("symptoms") or []:
        code = row.get("code")
        if codes is None:
            errors.append(f"{name}: no commons/failures/{data.get('verb')}.yaml for symptom {code}")
        elif code not in codes:
            errors.append(f"{name}: symptom code {code} not in commons/failures/{data.get('verb')}.yaml")
        else:
            status = row.get("status", codes[code].get("status"))
            recovery = row.get("recovery", codes[code].get("recovery"))
            if status not in statuses:
                errors.append(f"{name}: symptom {code} has unknown status {status}")
            if recovery not in classes:
                errors.append(f"{name}: symptom {code} has unknown recovery class {recovery}")
        if not row.get("detect") or not row.get("resume_when"):
            errors.append(f"{name}: symptom {code} needs detect and resume_when")
    return errors


def lint(registry, directory=CARD_DIR, commons=COMMONS):
    known = {e.get("run") for n in registry.nodes.values() for e in n.get("evidence", [])}
    errors = []
    todos = drafts = uncontracted = 0
    for slot in sorted({n["slot"] for n in registry.nodes.values()}):
        path = directory / f"{slot}.md"
        if not path.exists():
            continue
        text = _read(path)
        hand = hand_text(text)
        for line, value in enumerate(hand.splitlines(), 1):
            errors.extend(f"{path.name}:{line}: unknown evidence run {run}"
                          for run in re.findall(r"\[ev:([^\]]+)\]", value) if run not in known)
        todos += sum("_TODO_" in body for body in sections(text).values())
        drafts += bool(re.search(r"(?m)^Review: draft\s*$", hand))
        try:
            data = contract(text)
        except yaml.YAMLError as error:
            errors.append(f"{path.name}: contract yaml: {error}")
            continue
        if data is None:
            uncontracted += bool(registry.in_slot(slot, "admitted"))
        else:
            errors.extend(contract_errors(path.name, data, commons))
    warnings = ([f"{todos} _TODO_ sections"] if todos else []) + ([f"{drafts} Review: draft cards"] if drafts else []) \
        + ([f"{uncontracted} admitted cards without a contract"] if uncontracted else [])
    return errors, warnings


def _items(values):
    if isinstance(values, dict):
        values = [f"{k}: {v}" for k, v in values.items()]
    return "\n".join(f"- {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for v in values or []) or "- —"


def skill_view(slot, text, commons=COMMONS):
    """SKILL.md for an agent-stepped skill, generated from its card (never edited by hand). None for scripted nodes."""
    data = contract(text)
    if not data or not data.get("agent_stepped"):
        return None
    judging = sections(text).get("Judging", "").split("\n", 1)[0]
    description = re.sub(r"\s*\[ev:[^\]]+\]", "", judging).split(". ")[0].rstrip(".")
    codes = _failure_codes(commons, data.get("verb")) or {}
    rows = []
    for row in data.get("symptoms") or []:
        base = codes.get(row.get("code"), {})
        rows.append((row.get("code"), row.get("detect"), row.get("status", base.get("status")),
                     row.get("recovery", base.get("recovery")), row.get("resume_when")))
    budget = data.get("budget") or {}
    return "\n".join([
        "---", f"name: {slot}", f"description: {json.dumps(description, ensure_ascii=False)}", "---", "",
        f"# {slot}", "", f"Generated from registry/cards/{slot}.md by tools/build_cards.py --skill-views; do not edit.", "",
        "## Use when", _items(data.get("pre")), "",
        "## Inputs", _items(data.get("inputs")), "", "## Outputs", _items(data.get("outputs")), "",
        "## Done when", _items([data.get("post")] if isinstance(data.get("post"), str) else data.get("post")), "",
        "## Outcomes (domain label: status)", _items(data.get("outcomes")), "",
        "## Budget", f"- {budget.get('steps')} env steps, {budget.get('retries', 0)} retries", "",
        "## If it fails", _table(("Code", "Detect", "Status", "Recovery", "Resume when"), rows), "",
        "## Requires", _items(data.get("requires")), "",
        "## Report back", _items(data.get("reports")), "",
    ])


def _truncate(text, limit):
    marker = "\n[truncated]"
    return text if len(text) <= limit else text[:limit - len(marker)] + marker


def bom_slots(registry, bom):
    return sorted({registry.nodes[node]["slot"] for node in bom})


def proposal_cards(slots, directory=CARD_DIR):
    result = {}
    for slot in slots:
        path = directory / f"{slot}.md"
        if path.exists():
            text = _read(path)
            header = next((m[0] for m in BLOCK.finditer(text) if m[1] == "header"), "")
            hand = hand_text(text).split("\n## Evidence", 1)[0]
            title, separator, body = hand.partition("\n")
            result[slot] = _truncate(title + separator + header + "\n\n" + body.strip(), 2500)
    return result


def repair_cards(slots, directory=CARD_DIR, limit=6000):
    chunks = []
    for slot in slots:
        path = directory / f"{slot}.md"
        if path.exists():
            hand = sections(_read(path))
            chunks.append(f"### {slot}\nJudging\n{hand.get('Judging', '')}\n\n"
                          f"Common failures and fixes\n{hand.get('Common failures and fixes', '')}")
    combined = "\n\n".join(chunks)
    if not combined:
        return ()
    prefix = "\n\n## Reference cards\n\n"
    return (_truncate(combined, limit - len(prefix)),)
