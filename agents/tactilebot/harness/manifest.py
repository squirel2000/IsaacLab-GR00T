"""Write software_manifest.json: GPU/driver, OS, conda explicit-list hashes, repo commits."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Callable

import paths


def _sh(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()


def build(run: Callable[[list[str]], str] = _sh, envs: list[str] | None = None,
          repos: dict[str, str] | None = None) -> dict:
    envs = envs or ["UniVTAC-isaac51", "UniVTAC-isaac45"]
    repos = repos or {"univtac": str(paths.resolve("univtac")), "univtac45": str(paths.resolve("univtac45"))}
    m = {"gpu": run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"]),
         "os": run(["uname", "-srv"]), "envs": {}, "repos": {}}
    for env in envs:
        explicit = run(["conda", "list", "-n", env, "--explicit"])
        m["envs"][env] = {"explicit_sha256": hashlib.sha256(explicit.encode()).hexdigest()}
    for key, path in repos.items():
        m["repos"][key] = run(["git", "-C", path, "rev-parse", "--short", "HEAD"])
    m["patches"] = sorted(p.name for p in (paths.resolve("tactilebot") / "patches").glob("*.patch"))
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=paths.resolve("tactilebot") / "var/software_manifest.json")
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(build(), indent=2))
    print(args.out)


if __name__ == "__main__":
    main()
