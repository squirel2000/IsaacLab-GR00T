"""Check evidence provenance across owners and pinned versions."""

import re
from pathlib import Path


def parse_seeds(value) -> set[int] | None:
    if isinstance(value, list) and all(type(seed) is int for seed in value):
        return set(value)
    if not isinstance(value, str) or value.isdigit():  # a lone number is as likely a count as a seed
        return None
    out = set()  # "9100-9149" or "3420,3480,9500-9549"
    for part in value.split(","):
        match = re.fullmatch(r"(-?\d+)(?:-(-?\d+))?", part)
        if not match:
            return None
        start, stop = int(match[1]), int(match[2] if match[2] is not None else match[1])
        if start > stop:
            return None
        out.update(range(start, stop + 1))
    return out


def evidence_scope(node_id, entry):
    pins = entry.get("pins", [])
    if not isinstance(pins, list):
        return {node_id}
    return {node_id, *(pin for pin in pins if isinstance(pin, str))}


def passed_admission(registry):
    covered = set()
    for node_id, node in registry.nodes.items():
        for entry in node.get("evidence", []):
            if entry.get("split") == "admission" and entry.get("passed"):
                covered.update(evidence_scope(node_id, entry))
    return covered


def seed_findings(registry):
    """Return (errors, warnings) with one error per overlapping pair of entries."""
    admission, development = [], []
    for node_id, node in sorted(registry.nodes.items()):
        for entry in node.get("evidence", []):
            seeds = parse_seeds(entry.get("seeds"))
            if not seeds:
                continue
            item = (f"{node_id}/{entry.get('run', '?')}", evidence_scope(node_id, entry), seeds)
            if entry.get("split") == "admission":
                admission.append(item)
            elif entry.get("split") in ("dev", "calibration"):
                development.append(item)
    errors = []
    for name, scope, seeds in admission:
        for other, other_scope, other_seeds in development:
            shared, overlap = scope & other_scope, seeds & other_seeds
            if shared and overlap:
                errors.append(f"{name} overlaps {other} on {', '.join(sorted(shared))}: {sorted(overlap)}")
    covered = passed_admission(registry)
    warnings = [f"{node_id}: no passed admission evidence"
                for node_id, node in sorted(registry.nodes.items())
                if node["status"] == "admitted" and node["kind"] not in ("pipeline", "graph")
                and node_id not in covered]
    return errors, warnings


def ledger(registry, arms_files=()):
    """Seed ranges already used: one row per (range, split) with the runs that used it, plus ranges reserved by arms
    files (`NAME SEEDS ...` lines; split "reserved"). Rows are sorted by start seed."""
    rows = {}
    for node in registry.nodes.values():
        for entry in node.get("evidence", []):
            seeds = parse_seeds(entry.get("seeds"))
            if seeds:
                key = (min(seeds), max(seeds), entry.get("split"))
                rows.setdefault(key, set()).add(entry.get("run", "?"))
    for path in arms_files:
        for line in open(path):
            parts = line.split()
            if len(parts) >= 2 and not parts[0].startswith("#") and (seeds := parse_seeds(parts[1])):
                rows.setdefault((min(seeds), max(seeds), "reserved"), set()).add(f"{Path(path).name}:{parts[0]}")
    return [(lo, hi, split, sorted(runs)) for (lo, hi, split), runs in sorted(rows.items(), key=lambda kv: kv[0][:2])]


def next_free(rows, floor=4000, ceiling=7000, block=50):
    """First block-aligned start >= floor after every used or reserved seed in [floor, ceiling)."""
    used_end = max((hi for lo, hi, _, _ in rows if floor <= hi < ceiling), default=floor - 1)
    start = -(-(used_end + 1) // block) * block
    return start if start + block <= ceiling else None
