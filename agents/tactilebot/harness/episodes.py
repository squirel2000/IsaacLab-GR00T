"""Parse UniVTAC eval_policy.py stdout into per-seed episode records (resumable)."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

_DONE = re.compile(r"\]\s*Seed (\d+) (success|failed) after ([\d.]+) s")
_ERR = re.compile(r"\]\s*Seed (\d+) occurred exception")


@dataclass(frozen=True)
class Episode:
    seed: int
    status: Literal["success", "failed", "error"]
    seconds: float | None


def parse_line(line: str) -> Episode | None:
    if m := _DONE.search(line):
        return Episode(int(m.group(1)), m.group(2), float(m.group(3)))
    if m := _ERR.search(line):
        return Episode(int(m.group(1)), "error", None)
    return None


class EpisodeStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict[int, Episode]:
        out: dict[int, Episode] = {}
        if self.path.exists():
            for raw in self.path.read_text().splitlines():
                if raw.strip():
                    ep = Episode(**json.loads(raw))
                    out[ep.seed] = ep
        return out

    def append(self, ep: Episode) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(asdict(ep)) + "\n")

    def counts(self) -> tuple[int, int, int]:
        eps = self.load().values()
        succ = sum(e.status == "success" for e in eps)
        err = sum(e.status == "error" for e in eps)
        return succ, len(eps) - err, err


def next_seed(store: EpisodeStore, base_seed: int) -> int:
    seeds = store.load().keys()
    return max(seeds) + 1 if seeds else base_seed


def error_budget_exceeded(store: EpisodeStore, target: int, ratio: float = 0.05) -> bool:
    return store.counts()[2] > ratio * target


def ckpt_path(univtac_root: Path, task: str, task_config: str, ep_num: int, train_config: str) -> Path:
    return (Path(univtac_root) / "policy/ACT/act_ckpt" / f"act-{task}"
            / f"{task_config}-{ep_num}" / train_config / "policy_last.ckpt")


def require_ckpt(path: Path) -> None:
    if not Path(path).is_file():
        raise FileNotFoundError(f"checkpoint not found: {path}")
    stats = Path(path).parent / "dataset_stats.pkl"
    if not stats.is_file():
        raise FileNotFoundError(f"dataset_stats.pkl not found next to {path}")
