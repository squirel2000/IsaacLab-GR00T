"""Importing this package registers every check. A new check is one new file in a category folder plus its codes in
configs/policy.yaml, its numbers in configs/thresholds.yaml and its name in configs/check_process.yaml."""
from importlib import import_module
from pkgutil import iter_modules

from .registry import CATEGORIES

for _c in CATEGORIES:
    for _m in iter_modules(import_module(f"{__name__}.{_c}").__path__):
        import_module(f"{__name__}.{_c}.{_m.name}")
