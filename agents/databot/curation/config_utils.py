"""Everything a run needs from configs/. A wrong key stops the program and names the file and the field."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from . import objects as O
from . import policy as P

CONFIGS = Path(__file__).with_name("configs")


@dataclass(frozen=True)
class Config:
    process: dict                               # level -> check names
    thresholds: dict                            # name -> number
    policy: dict
    scenarios: dict
    baseline: dict | None = None
    versions: dict = field(default_factory=dict)

    def __call__(self, name: str) -> float:
        return self.thresholds[name]

    def with_thresholds(self, other: dict) -> "Config":
        """Numbers of a flow version of the platform; keys this library does not know belong to other checks."""
        return replace(self, thresholds={**self.thresholds, **{k: v for k, v in other.items() if k in self.thresholds}})


def _yaml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"{path}: missing")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_config(folder: Path = CONFIGS, baseline: dict | None = None) -> Config:
    folder = Path(folder)
    th, sc = _yaml(folder / "thresholds.yaml"), _yaml(folder / "scenarios.yaml")
    version = str(th.pop("version"))
    for k, v in th.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{folder / 'thresholds.yaml'}: {k}={v!r} is not a number")
    policy, shipped = P.load(folder / "policy.yaml"), folder / "baseline.json"
    if baseline is None and shipped.is_file():
        baseline = json.loads(shipped.read_text(encoding="utf-8"))
    known = O.reference(folder / "objects.npz")
    return Config(_yaml(folder / "check_process.yaml"), th, policy, sc, baseline,
                  {"thresholds": version, "policy": str(policy["version"]), "baseline": (baseline or {}).get("name"),
                   "objects": known and known.info["name"]})


def apply_scenario(card: dict, scenarios: dict, name: str | None = None) -> dict:
    """What training takes. The list in the recording wins, then a named scenario, then the default of the source."""
    if name:
        if name not in scenarios["scenarios"]:
            raise KeyError(f"scenarios.yaml: scenario {name!r} is not one of {sorted(scenarios['scenarios'])}")
        s = scenarios["scenarios"][name]
        if card["source"]["origin"] in ("missing", "default"):
            card["source"] = {"value": s["source"], "origin": f"scenario {name}"}
        if "use" in s and "use" not in card:
            card["use"] = {"value": s["use"], "origin": f"scenario {name}"}
    default = (scenarios.get("default_by_source") or {}).get(card["source"]["value"])
    if default and "use" not in card:
        card["use"] = {"value": default, "origin": "scenarios.yaml default_by_source"}
    return card
