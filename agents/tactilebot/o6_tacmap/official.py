"""Access to the official Bench2Dex tooling without modifying it."""
import importlib.util
import sys

from .paths import B2D_ROOT

_GEN_NAME = "gen_tacmap_npy"


def ensure_b2d_on_path() -> None:
    if str(B2D_ROOT) not in sys.path:
        sys.path.insert(0, str(B2D_ROOT))


def load_gen_tacmap():
    """Load tools/asset/gen_tacmap_npy.py as a module (it is a script, not a package).

    The module must be registered in sys.modules before exec: it uses `from __future__ import annotations`
    with dataclasses, which looks the module up by name.
    """
    if _GEN_NAME in sys.modules:
        return sys.modules[_GEN_NAME]
    ensure_b2d_on_path()
    spec = importlib.util.spec_from_file_location(_GEN_NAME, B2D_ROOT / "tools/asset/gen_tacmap_npy.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_GEN_NAME] = module
    spec.loader.exec_module(module)
    return module
