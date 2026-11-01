"""Phase 0: record exactly what the Bench2Dex reference run is built from."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

# Make the shared tactilebot harness (paths.py) importable when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))

PROBE = (
    "import sys, json, importlib.metadata as m\n"
    "def v(n):\n"
    "    try: return m.version(n)\n"
    "    except Exception as e: return 'unavailable: ' + repr(e)\n"
    "import torch\n"
    "print(json.dumps({'python': sys.version.split()[0], 'isaacsim': v('isaacsim'),"
    " 'isaaclab': v('isaaclab'), 'torch': torch.__version__, 'cuda': str(torch.version.cuda),"
    " 'numpy': v('numpy')}))\n"
)
PY_FIELDS = ("python", "isaacsim", "isaaclab", "torch", "cuda", "numpy")


def _try(run: Callable[[list[str]], str], argv: list[str]) -> str:
    try:
        return run(argv).strip()
    except Exception as exc:  # any failure becomes data, never aborts the manifest
        return f"unavailable: {exc}"


def collect(run: Callable[[list[str]], str], b2d_repo: Path, conda_env: str) -> dict:
    git = ["git", "-C", str(b2d_repo)]
    out: dict = {
        "bench2dex_commit": _try(run, git + ["rev-parse", "HEAD"]),
        "bench2dex_branch": _try(run, git + ["rev-parse", "--abbrev-ref", "HEAD"]),
    }
    status = _try(run, git + ["status", "--porcelain"])
    # None = unknown (git status failed); True/False only when git status really ran
    out["bench2dex_dirty"] = None if status.startswith("unavailable:") else bool(status)
    try:
        probed = json.loads(run(["conda", "run", "-n", conda_env, "--no-capture-output", "python", "-c", PROBE]))
        out.update({k: probed.get(k, "unavailable: missing") for k in PY_FIELDS})
    except Exception as exc:
        out.update({k: f"unavailable: {exc}" for k in PY_FIELDS})
    out["gpu"] = _try(run, ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                            "--format=csv,noheader"])
    return out


def subprocess_run(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


def main() -> None:
    import paths
    ap = argparse.ArgumentParser()
    ap.add_argument("--conda-env", default="env_b2d")
    ap.add_argument("--out", type=Path, default=paths.resolve("b2dbot") / "var/b2d_manifest.json")
    args = ap.parse_args()
    manifest = collect(subprocess_run, paths.resolve("b2d") / "Bench2Dex", args.conda_env)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
