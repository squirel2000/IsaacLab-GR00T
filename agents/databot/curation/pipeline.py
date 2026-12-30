"""Checks -> findings -> verdict for one episode. The command line, the cloud component and the offline scan all use this."""
from __future__ import annotations

from . import policy as P
from .checks.base import record
from .checks.registry import resolve_check_process
from .config_utils import Config
from .episode import Episode


def measure(ep: Episode, cfg: Config, only: set[str] | None = None) -> dict:
    """What the episode shows on its own."""
    r = record(ep)
    for cls in resolve_check_process(cfg.process):
        if only is None or cls.name in only:
            cls(cfg).measure(ep, r)
    return r


def compare(r: dict, cfg: Config, base: dict) -> dict:
    """What the comparison with accepted episodes adds. Needs the numbers only, not the videos."""
    for cls in resolve_check_process(cfg.process):
        if cls.name in r["measured"]:
            cls(cfg).judge_group(r, base)
    return r


def check_episode(ep: Episode, cfg: Config) -> dict:
    """All of it for one episode, as in the cloud."""
    r = measure(ep, cfg)
    if cfg.baseline:
        compare(r, cfg, cfg.baseline)
    else:
        r["skipped"]["baseline"] = "configs/baseline.json is missing, so nothing was compared with a group"
    return r | P.decide(r, cfg.policy) | {"versions": cfg.versions}
