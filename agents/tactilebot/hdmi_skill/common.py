"""Shared workspace paths, durable JSON and development input checks."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from types import ModuleType

from .registry.hdmi_insert_v5_1.paths import find_repo_root

ROOT = find_repo_root()
SKILL = Path(__file__).resolve().parent
FROZEN = ROOT / "agents/tactilebot/var/hdmi_gates"
RUNS = ROOT / "agents/tactilebot/var/runs"
ACT = FROZEN / "skill/s8/act"
B4 = ACT / "admission_b4"
INSERT_V5_1 = SKILL / "registry/hdmi_insert_v5_1"
DR = SKILL / "collect/dr_config.json"

# B4 reserves [1_000_000, 2_000_000_000). Allocate generated inputs above it.
DEV_BASE = 2_100_000_000
MAX_SEED = 2**31 - 1


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    atomic_text(path, json.dumps(data, indent=2, allow_nan=False) + "\n")


def atomic_text(path, text):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def checked_source(name, path, tree, **bindings):
    module = ModuleType(name)
    module.__file__ = str(path)
    module.__dict__.update(bindings)
    exec(compile(tree, str(path), "exec"), module.__dict__)
    return module


def external(path):
    resolved = path.resolve()
    if resolved.is_relative_to(FROZEN) or any(
        part.lower().startswith("sealed") for candidate in (path.absolute(), resolved)
        for part in candidate.parts
    ):
        raise ValueError("use an external development input")
    return resolved


def dev_seeds(values):
    if not isinstance(values, list) or not values or not all(
        type(seed) is int and DEV_BASE <= seed <= MAX_SEED for seed in values
    ) or len(set(values)) != len(values):
        raise ValueError(f"expected unique development seeds in [{DEV_BASE}, {MAX_SEED}]")
    return values


def seed_file(path):
    path = external(path)
    if path.stat().st_size > 1_000_000:
        raise ValueError("seed file is too large")
    return dev_seeds(read(path))
