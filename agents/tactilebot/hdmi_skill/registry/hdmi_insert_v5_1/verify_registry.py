"""CPU-only registry integrity and sealed-condition non-disclosure checks."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import ModuleType

OUT = Path(__file__).absolute().parent
TACTILEBOT = Path("agents/tactilebot")
GATES = TACTILEBOT / "var/hdmi_gates"
ARCHIVE = GATES / "skill/registry/hdmi_insert_l1"
PATH_BASE = "repo_root (directory containing workspace.yaml)"
ARCHIVE_FILES = {"SKILL.md", "skill.json", "DEPLOYED.json", "DEPLOYED_v4.json",
                 "run_snapshot.py", "verify_registry.py", "test_verify_registry.py", "verify.log", "DONE"}
EXPECTED = "2d48e0fa0efde3e5fa5df7c7ff9610be3fcd63c2d7d2c4f74ba5c71de5cddfad"
MANIFEST = "V51_SOURCE.sha256"
ENTRY_COUNT = 7966
ADMISSION_SHA = "a39aeecd98957a5f709815e8b284199e9a5875082dae1e8384d65bebb2cf4344"
BOOTSTRAP_SHA = "deee8b71e737badeec5e766f5f499243263bb9f7e4d47880157b0ec85738153b"
V4_RECORD_SHA = "bc90694b838605c1685f3785d300b3ab705191c6a9e0b361fa254f95d5be5783"
SEALED = {"name": "s7_v51", "count": 40,
          "sha256": "9bd35d7d0e41b91c374e98807fa273ea51a39ef70d306ff5e6753fd9a2b3b74b"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


paths = load_module("hdmi_registry_paths", OUT / "paths.py")
ROOT = paths.find_repo_root()


def verify_snapshot(data, root=ROOT):
    skill = root / GATES / "skill"
    snapshot = root / GATES / "snapshots/l1_f3f_v51"
    require(data["snapshot"] == snapshot.relative_to(root).as_posix(), "snapshot path mismatch")
    require(data["manifest_sha256"] == EXPECTED, "manifest digest mismatch")
    pin = skill / "fh_f3f/v51/snapshot.sha256"
    require(data["pin_path"] == pin.relative_to(root).as_posix(), "pin path mismatch")
    require(pin.read_text().split() == [EXPECTED, MANIFEST], "manifest pin mismatch")

    # Reuse the exact S7 checker and its import provenance rules.
    path = skill / "s7_v51/bootstrap.py"
    source = path.read_bytes()
    require(hashlib.sha256(source).hexdigest() == BOOTSTRAP_SHA, "admission bootstrap digest mismatch")
    bootstrap = ModuleType("registry_admission_bootstrap")
    bootstrap.__file__ = str(path)
    exec(compile(source, str(path), "exec"), bootstrap.__dict__)
    entries = bootstrap.verify(snapshot, EXPECTED)
    require(len(entries) == ENTRY_COUNT, "snapshot entry count mismatch")
    require({"sim_entry.py", "admission_route.py"} <= entries.keys(), "entry sources absent from manifest")
    actual = set()
    for item in (snapshot, *snapshot.rglob("*")):
        require(not item.is_symlink() and not item.stat().st_mode & 0o222,
                "snapshot must be read-only and symlink-free")
        if item.is_file():
            actual.add(item.relative_to(snapshot).as_posix())
    require(actual == entries.keys() | {MANIFEST, "integrity_v51.json"}, "snapshot inventory mismatch")
    return bootstrap, entries


def verify_admission(deployed, evidence, root):
    admission = deployed["admission"]
    relative = GATES / "skill/s7_v51/RESULT.md"
    path = root / relative
    require(admission["path"] == relative.as_posix(), "admission path mismatch")
    require(admission["sha256"] == ADMISSION_SHA == digest(path), "admission digest mismatch")
    require(any(item["path"] == relative.as_posix() and item["sha256"] == ADMISSION_SHA for item in evidence),
            "admission evidence missing")


def condition_tokens(value):
    """Extract labels and full condition serializations, never individual numbers."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "condition":
                if isinstance(child, str):
                    yield child
                elif isinstance(child, (list, tuple)):
                    if child and isinstance(child[0], str):
                        yield child[0]
                    yield json.dumps(child)
                    yield json.dumps(child, separators=(",", ":"))
                    yield repr(child)
                    yield repr(tuple(child))
            else:
                yield from condition_tokens(child)
    elif isinstance(value, list):
        # Some lists use one constant redaction label for every row. It carries
        # no row identity; still check every complete numeric condition tuple.
        labels = [row["condition"][0] for row in value
                  if isinstance(row, dict) and isinstance(row.get("condition"), list)
                  and row["condition"] and isinstance(row["condition"][0], str)]
        placeholder = labels[0] if len(labels) > 1 and len(set(labels)) == 1 else None
        for child in value:
            for token in condition_tokens(child):
                if token != placeholder:
                    yield token


def assert_no_conditions(files, tokens):
    needles = {token.encode() for token in tokens if token}
    require(bool(needles), "sealed condition extraction empty")
    for path in files:
        payload = path.read_bytes()
        # Keep diagnostics constant: neither path nor matched token is exposed.
        require(not any(token in payload for token in needles),
                "sealed condition disclosure detected")


def verify(out=OUT, root=ROOT):
    require(os.environ.get("CUDA_VISIBLE_DEVICES") == "", "CPU environment required")
    require(sys.dont_write_bytecode, "run with -B")
    data = json.loads((out / "skill.json").read_bytes())
    require(data["schema_version"] == 1 and data["skill"] == "hdmi_insert"
            and data["version"] == "v5.1", "skill version mismatch")
    verify_snapshot(data, root)
    snapshot = paths.repo_path(root, data["snapshot"])
    require(paths.repo_path(root, data["entry"]) == out / "run_snapshot.py", "entry mismatch")
    route = load_module("registry_frozen_route", snapshot / "admission_route.py")
    require(data["route_flags"] == list(route.ADMISSION2_FLAGS), "route flags mismatch")
    require(data["route_extra"] == list(route.EXTRA), "route extras mismatch")
    for item in data["evidence"]:
        path = paths.repo_path(root, item["path"])
        require(digest(path) == item["sha256"], "evidence digest mismatch")
    deployed = json.loads((out / "DEPLOYED.json").read_bytes())
    for key in ("skill", "version", "snapshot", "manifest_sha256"):
        require(deployed[key] == data[key], "deployment mismatch")
    require(deployed["previous"] == data["supersedes"], "previous version mismatch")
    require(deployed["deployed"] == "2026-12-04" and deployed["decided_by"] == "user", "deployment decision mismatch")
    require(data["path_base"] == deployed["path_base"] == PATH_BASE, "path base mismatch")
    frozen = data["frozen_registration"]
    require(frozen == deployed["frozen_registration"] and frozen["path"] == ARCHIVE.as_posix()
            and frozen["files"].keys() == ARCHIVE_FILES, "frozen registration mismatch")
    for name, sha in frozen["files"].items():
        require(digest(root / ARCHIVE / name) == sha, "frozen registration digest mismatch")
    archive = root / ARCHIVE / "DEPLOYED_v4.json"
    require(digest(archive) == V4_RECORD_SHA, "v4 deployment archive mismatch")
    v4 = json.loads(archive.read_bytes())
    previous = deployed["previous"]
    require(previous["snapshot"] == Path(v4["snapshot"]).name
            and previous["manifest"] == v4["manifest_sha256"]
            and previous["date"] == deployed["deployed"], "v4 deployment linkage mismatch")
    verify_admission(deployed, data["evidence"], root)
    # Discover every heldout.json, including older lists, without logging rows.
    sealed = sorted((root / GATES).rglob("heldout.json"))
    require(len(sealed) >= 2, "sealed lists missing")
    tokens = set()
    for path in sealed:
        tokens.update(condition_tokens(json.loads(path.read_bytes())))
    require(SEALED in data["sealed_admissions"], "v5.1 sealed metadata missing")
    for item in data["sealed_admissions"]:
        path = root / GATES / "skill" / item["name"] / "heldout.json"
        rows = json.loads(path.read_bytes())
        require(digest(path) == item["sha256"] and len(rows) == item["count"], "sealed metadata mismatch")
        for index, key in ((1, "offset_mm"), (3, "tilt_deg")):
            magnitudes = sorted({float(row["condition"][index]) for row in rows})
            require(magnitudes == data["preconditions"]["admitted"][key]["sampled_magnitudes"], "envelope mismatch")
    required = {"SKILL.md", "skill.json", "DEPLOYED.json", "paths.py", "run_snapshot.py",
                "verify_registry.py", "test_verify_registry.py"}
    files = [path for path in out.rglob("*") if path.is_file()]
    require(required <= {p.name for p in files}, "registry deliverable missing")
    doc = (out / "SKILL.md").read_text()
    require(len(doc.splitlines()) <= 250, "skill document too long")
    for key in ("route_flags", "route_extra"):
        require("\n" + " ".join(data[key]) + "\n" in doc, "document route mismatch")
    assert_no_conditions(files, tokens)
    return len(data["evidence"]), len(sealed)


if __name__ == "__main__":
    try:
        evidence, sealed = verify()
    except Exception:
        # Never print exception payloads, tracebacks, row data, or seeds.
        print("FAIL registry verification (details withheld to protect sealed inputs)")
        raise SystemExit(1)
    print(f"PASS CPU registry: {ENTRY_COUNT} pinned files, manifest and pin, route, {evidence} evidence hashes, deployment and archive; {sealed} sealed lists checked")
