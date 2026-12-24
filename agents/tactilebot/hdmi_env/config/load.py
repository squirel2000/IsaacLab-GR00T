"""Read a config file whose entries carry a value, a source and evidence."""
from pathlib import Path

import yaml

SOURCES = {"spec", "measured", "human", "suggested"}


def load(name: str) -> dict:
    """Values of config/<name>.yaml. Refuses an entry without a value, a known source or evidence."""
    raw = yaml.safe_load((Path(__file__).parent / f"{name}.yaml").read_text())
    for key, row in raw.items():
        if not isinstance(row, dict) or row.get("v") is None:
            raise ValueError(f"{name}.{key}: no value")
        if row.get("src") not in SOURCES or not row.get("ev"):
            raise ValueError(f"{name}.{key}: needs src {sorted(SOURCES)} and ev")
    return {key: row["v"] for key, row in raw.items()}
