"""Site / group / file naming shared by asset generation and the registry adapter."""
import yaml

from .paths import CONFIG

SIDE_PREFIX = {"right": "R", "left": "L"}


def load_config(path=None) -> dict:
    with open(path or CONFIG, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def site_name(side: str, finger: str) -> str:
    return f"{side}_{finger}_pad"


def link_name(side: str, finger: str, cfg: dict) -> str:
    return f"{SIDE_PREFIX[side]}_{cfg['link_for'][finger]}"


def group_stem(side: str, group: str) -> str:
    """Official naming style: RTH / R4F / LTH / L4F."""
    suffix = {"thumb": "TH", "four": "4F"}[group]
    return f"tactileSensor_map_{SIDE_PREFIX[side]}{suffix}"


def sites_of_group(side: str, group: str, cfg: dict) -> list[str]:
    return [site_name(side, f) for f in cfg["groups"][group]]
