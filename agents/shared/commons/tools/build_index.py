"""Validate capability measurements and regenerate capability/index.json.

    python agents/shared/commons/tools/build_index.py           # validate, then write index.json
    python agents/shared/commons/tools/build_index.py --check   # validate only; exit 1 on any error

index.json maps a lookup key (library + every key field) to all record ids for that key, newest first, so an agent
can reuse a measurement only when library, version and every key field match (skillkit capability_registry.md).
"""
import argparse
import json
import re
import sys
from pathlib import Path

CAP = Path(__file__).resolve().parents[1] / "capability"
KEY_FIELDS = ("object", "sensor", "calibration", "view", "lighting", "condition", "metric")
REQUIRED = ("id", "date", "library", "version", "key", "result", "verdict", "evidence")
ALLOWED = set(REQUIRED) | {"pipeline", "threshold", "notes"}
VERDICTS = {"pass", "fail", "partial"}


def validate(path: Path, rec: dict) -> list[str]:
    errs = [f"missing {k}" for k in REQUIRED if k not in rec]
    errs += [f"unknown field {k}" for k in rec if k not in ALLOWED]
    if not re.fullmatch(r"meas-\d{4}", str(rec.get("id", ""))):
        errs.append("id must look like meas-0001")
    elif rec["id"] != path.stem:
        errs.append(f"id {rec['id']} does not match the file name")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(rec.get("date", ""))):
        errs.append("date must be YYYY-MM-DD")
    key = rec.get("key", {})
    if not isinstance(key, dict) or set(key) != set(KEY_FIELDS):
        errs.append(f"key must have exactly {', '.join(KEY_FIELDS)}")
    if rec.get("verdict") not in VERDICTS:
        errs.append(f"verdict must be one of {sorted(VERDICTS)}")
    return [f"{path.name}: {e}" for e in errs]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate only")
    args = ap.parse_args()

    errors, index = [], {}
    for path in sorted((CAP / "measurements").glob("*.json")):
        try:
            rec = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            errors.append(f"{path.name}: invalid JSON ({e})")
            continue
        errs = validate(path, rec)
        errors += errs
        if errs:
            continue
        lookup = "|".join([rec["library"], *(rec["key"][f] for f in KEY_FIELDS)])
        index.setdefault(lookup, []).append(
            {"id": rec["id"], "date": rec["date"], "version": rec["version"], "verdict": rec["verdict"]})

    for msg in errors:
        print("ERROR", msg)
    if errors:
        return 1
    for rows in index.values():
        rows.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    out = {"key_order": ["library", *KEY_FIELDS], "entries": dict(sorted(index.items()))}
    n = sum(len(v) for v in index.values())
    if args.check:
        print(f"ok: {n} measurements, {len(index)} keys")
        return 0
    (CAP / "index.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote capability/index.json: {n} measurements, {len(index)} keys")
    return 0


if __name__ == "__main__":
    sys.exit(main())
