"""Resolve admitted registry nodes and check the sources used by the entry point."""
from pathlib import Path

from .common import ACT, B4, DR, FROZEN, SKILL, digest, read

POLICY = "policy.hdmi_act_transport.v1"
PIPELINE = "pipeline.hdmi_act_transport_skill_insert.v2"
NATIVE = "skill.hdmi_insert.v5.1"


def require_pin(path, expected):
    if not path.is_file() or digest(path) != expected:
        # Pin manifests can contain private evidence directory names.
        raise ValueError("registry sha256 mismatch: " + path.name)


def registry():
    return ({node["id"]: node for node in read(SKILL / "registry/registry.json")["nodes"]},
            read(SKILL / "registry/DEPLOYED.json"))


def select(operation, mode):
    nodes, deployed = registry()
    if operation in ("episode", "collect"):
        target = NATIVE if operation == "episode" else deployed["collect"]["node"]
        expected = NATIVE
    else:
        target = deployed["deploy"]["node"] if mode == "deploy" else POLICY
        expected = PIPELINE if mode == "deploy" else POLICY
    if target != expected or nodes[target]["status"] != "admitted":
        raise ValueError("unsupported or unadmitted HDMI entry")
    return target


def check(target):
    nodes, _ = registry()
    selected = {target, NATIVE, *nodes[target].get("components", [])}
    # The ACT-only evaluator shares the B4 observer, scorer, and v5.1 bootstrap.
    if target == POLICY:
        selected.add(PIPELINE)
    for node in sorted(selected):
        artifact = nodes[node]["artifact"]
        entry = artifact.get("entry")
        for relative, expected in artifact["files"].items():
            root = SKILL if entry and Path(relative).is_relative_to(Path(entry).parent) else FROZEN
            require_pin(root / relative, expected)
    if target in (POLICY, PIPELINE):
        manifest = read(B4 / "pins.json")
        for relative, expected in manifest["files"].items():
            path = (B4 / relative).resolve()
            if not path.is_relative_to(FROZEN):
                raise ValueError("invalid B4 pin path")
            require_pin(path, expected)
        for relative, expected in read(ACT.parent / "collect/bundle.json").items():
            require_pin(ACT.parent / "collect" / relative, expected)
        for relative, expected in read(SKILL / "rollout/evaluator_pins.json").items():
            require_pin(ACT / relative, expected)
    require_pin(DR, digest(ACT.parent / "collect/dr_config.json"))
