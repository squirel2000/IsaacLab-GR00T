"""Compose system prompts from byte-preserving, ordered modules."""

import json
import re
from pathlib import Path

ROLES = ("rules", "world", "api", "seeing", "acting", "checking")
PROMPTS = Path(__file__).with_name("prompts")


def compose(surface, variant=None, extra=()) -> str:
    directory = PROMPTS / surface
    manifest = directory / "manifest.json"
    order = json.loads(manifest.read_bytes())["order"] if manifest.exists() else ROLES
    if not set(order) <= set(ROLES) or len(order) != len(set(order)):
        raise ValueError(f"{surface}: invalid prompt module order")
    chunks = []
    for role in order:
        alternate = directory / f"{role}.{variant}.md" if variant is not None else None
        path = alternate if alternate and alternate.exists() else directory / f"{role}.md"
        if path.exists():
            chunks.append(path.read_bytes())
    return with_references(b"".join(chunks).decode("utf-8"), extra)


def with_references(prompt, extra):
    extra = tuple(extra)
    return prompt + "\n\n## Reference cards\n\n" + "\n\n".join(extra) if extra else prompt


def lint_api(surface, tools):
    tools = set(tools)
    mentioned = set()
    errors = []
    for path in sorted((PROMPTS / surface).glob("*.md")):
        names = set(re.findall(r"\bapi\.(\w+)\s*\(", path.read_text()))
        errors.extend(f"{path.name}: unknown tool api.{name}" for name in sorted(names - tools))
        mentioned.update(names)
    return errors, [f"{surface}: unmentioned tool api.{name}" for name in sorted(tools - mentioned)]
