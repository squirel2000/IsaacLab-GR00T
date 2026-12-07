"""Invoke the admitted v5.1 snapshot with an authorized external plan."""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).absolute().parent


class EntryParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid entry arguments")


def read_plan(directory):
    payload = (directory / "heldout.json").read_bytes()
    sha = hashlib.sha256(payload).hexdigest()
    if (directory / "heldout.sha256").read_text().split() != [sha, "heldout.json"]:
        raise ValueError("external plan digest mismatch")
    rows = json.loads(payload)
    if len(rows) != 40 or len({row["seed"] for row in rows}) != 40:
        raise ValueError("external plan cardinality mismatch")
    return rows, sha


def simulator_code(frozen_entry, route, out):
    tree = frozen_entry.relocated_tree(route)
    chdir_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "os.chdir"
        and len(node.args) == 1 and ast.unparse(node.args[0]) == "UNIVTAC"
    ]
    if len(chdir_calls) != 1:
        raise ValueError("unexpected simulator cwd layout")
    chdir_calls[0].args[0] = ast.Constant(str(out))
    return compile(ast.fix_missing_locations(tree), str(route.LAB_SOURCE), "exec")


def main():
    parser = EntryParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("slot", type=int)
    parser.add_argument("--plan-dir", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not sys.dont_write_bytecode or os.environ.get("DISPLAY") != ":0":
        raise ValueError("expected -B and windowed DISPLAY=:0")
    slot = args.slot
    if not 1 <= slot <= 40:
        raise ValueError("invalid episode slot")

    spec = importlib.util.spec_from_file_location("registry_verifier", HERE / "verify_registry.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    data = json.loads((HERE / "skill.json").read_bytes())
    repo_path = verifier.paths.repo_path
    snapshot = repo_path(verifier.ROOT, data["snapshot"])
    plan_dir = args.plan_dir or repo_path(verifier.ROOT, data["pin_path"]).parent
    out = args.out or plan_dir / "runs" / f"{slot:02d}" / "attempt1"
    if out.exists() or out.is_symlink():
        raise FileExistsError("output already exists")
    out = out.resolve()
    bootstrap, entries = verifier.verify_snapshot(data)
    rows, plan_hash = read_plan(plan_dir)

    bootstrap.SNAP = snapshot
    bootstrap.configure(entries)
    import admission_route as route

    frozen_entry = verifier.load_module("registry_frozen_entry", snapshot / "sim_entry.py")
    bootstrap.check_loaded(entries)
    code = simulator_code(frozen_entry, route, out)
    argv = route.command(rows[slot - 1], out)
    bootstrap.check_loaded(entries)
    out.mkdir(parents=True, mode=0o700)
    route.write_json(out / "snapshot_verified.json", {
        "snapshot_sha256": data["manifest_sha256"],
        "sealed_sha256": plan_hash,
        "command_sha256": hashlib.sha256(json.dumps(argv).encode()).hexdigest(),
        "display": os.environ["DISPLAY"],
    })
    os.chdir(out)
    sys.argv = [str(route.LAB_SOURCE), *argv]
    exec(code, {"__name__": "__main__", "__file__": str(route.LAB_SOURCE), "__package__": None})


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"v5.1 entry failed ({type(error).__name__})") from None
