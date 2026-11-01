"""Launch the official ACT-Tactile trainer without editing the official tree.

policy/ACT-Tactile/train.sh and README call `python -m policy.tactile_policy.train`, but the directory is named
`ACT-Tactile` (a hyphen is not importable). train.py uses package-relative imports (`from .act.utils ...`), so we
register the directory under the module name the code expects and run train.py unchanged.
Run from the Bench2Dex repo root with PYTHONPATH=<repo root>. All arguments are forwarded to train.py.
"""
import importlib.util
import runpy
import sys
from pathlib import Path

root = Path.cwd()
pkg_dir = root / "policy" / "ACT-Tactile"
spec = importlib.util.spec_from_file_location(
    "policy.tactile_policy", pkg_dir / "__init__.py", submodule_search_locations=[str(pkg_dir)]
)
module = importlib.util.module_from_spec(spec)
sys.modules["policy.tactile_policy"] = module
spec.loader.exec_module(module)
runpy.run_module("policy.tactile_policy.train", run_name="__main__", alter_sys=True)
