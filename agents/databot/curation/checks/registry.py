"""Check name -> class, by category. Same calls as the registry of the first version."""
from __future__ import annotations

from .base import BaseCheck

CATEGORIES = ("episode_integrity", "video_quality", "motion_quality")
_registry: dict[str, dict[str, type[BaseCheck]]] = {c: {} for c in CATEGORIES}


def register_check(category: str):
    def deco(cls: type[BaseCheck]) -> type[BaseCheck]:
        if cls.name in _registry[category] and _registry[category][cls.name] is not cls:
            raise ValueError(f"check {cls.name!r} is registered twice in {category}")
        cls.category = category
        _registry[category][cls.name] = cls
        return cls
    return deco


def get_all_checks() -> list[type[BaseCheck]]:
    return [c for by_name in _registry.values() for c in by_name.values()]


def get_checks_by_category(category: str) -> list[type[BaseCheck]]:
    return list(_registry[category].values())


def get_check_by_name(name: str) -> type[BaseCheck]:
    for by_name in _registry.values():
        if name in by_name:
            return by_name[name]
    raise KeyError(f"no check is registered under the name {name!r}")


def resolve_check_process(process: dict) -> list[type[BaseCheck]]:
    """check_process.yaml -> classes. A category stands for all its checks."""
    out: dict[str, type[BaseCheck]] = {}
    for level, entries in process.items():
        for x in entries or []:
            if x not in _registry and x not in [c.name for c in get_all_checks()]:
                raise KeyError(f"check_process.yaml: {level}: no check is registered under the name {x!r}")
            found = get_checks_by_category(x) if x in _registry else [get_check_by_name(x)]
            out |= {c.name: c for c in found}
    return list(out.values())
