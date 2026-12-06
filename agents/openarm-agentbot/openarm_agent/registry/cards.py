"""Build and read slot cards while leaving the hand-written text intact."""

import json
import re
from pathlib import Path

from openarm_agent.registry.seeds import parse_seeds

ROOT = Path(__file__).resolve().parents[2]
CARD_DIR = ROOT / "registry/cards"
REGISTRY = ROOT / "registry/registry.json"
BLOCK = re.compile(r"(?m)^<!-- card:gen:(\w+) -->\r?\n.*?^<!-- /card:gen:\1 -->[^\S\r\n]*", re.S)
HAND_SECTIONS = ("Judging", "Flow", "Verified parameters", "Common failures and fixes", "Typical cost")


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
        f"## Typical cost\n_TODO_\n\n## Evidence\n{blocks['evidence']}\n"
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


def lint(registry, directory=CARD_DIR):
    known = {e.get("run") for n in registry.nodes.values() for e in n.get("evidence", [])}
    errors = []
    todos = drafts = 0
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
    warnings = ([f"{todos} _TODO_ sections"] if todos else []) + ([f"{drafts} Review: draft cards"] if drafts else [])
    return errors, warnings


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
