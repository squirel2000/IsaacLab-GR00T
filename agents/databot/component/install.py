#!/usr/bin/env python3
"""Put the checks into a checkout of the cloud platform, in place of the ones quality_check_vla has now.

    python component/install.py <checkout of data_collection_platform>

Copies curation/ and the adapter into backend/components/quality_check_vla/, their test into backend/tests/pipeline/, and
applies platform.patch. Nothing is written when
the platform's own files no longer fit the patch. Work in a branch of the platform; review the result with git diff.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def install(root: Path) -> Path:
    comp, patch = root / "backend/components/quality_check_vla", HERE / "platform.patch"
    if not (comp / "component.yaml").is_file():
        raise FileNotFoundError(f"{comp}/component.yaml: missing, so {root} is not a checkout of the platform")
    cmd = ["patch", "-p1", "--forward", "--batch", "--directory", str(root), "--input", str(patch)]
    dry = subprocess.run([*cmd, "--dry-run"], capture_output=True, text=True)
    if dry.returncode:
        raise ValueError(f"{patch.name}: does not fit {root}; the platform changed these files or the checks are already installed\n{dry.stdout}")
    subprocess.run([*cmd, "--no-backup-if-mismatch"], check=True, capture_output=True)
    shutil.rmtree(comp / "curation", ignore_errors=True)
    shutil.copytree(HERE.parent / "curation", comp / "curation", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(HERE / "curation_checks.py", comp)
    shutil.copy(HERE / "test_quality_curation.py", root / "backend/tests/pipeline")
    return comp


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(install(Path(sys.argv[1])))
