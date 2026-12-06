#!/usr/bin/env python3
"""Per-episode task-stage table for pour-water evals, from the saved joint states only.

    python agents/evalbot/harness/analysis/stage_table.py [--root DIR] LABEL=SAVE_ID [...]

Each LABEL=SAVE_ID reads every episode parquet under
<root>/<save_id>/*/*/episode_*/episode_*.parquet (root default
engines/sim/IsaacLab/output/infer_record, relative to the repo root) and prints one row: the
number of episodes, then how many reached each stage of the scripted demo timeline

    L-grasp -> L-carry -> L-release -> R-grasp -> R-release -> success

It is a PROXY: the eval logs no object poses, so every stage is inferred from
`observation.state` (26-D: left_arm 0:7, right_arm 7:14, left_hand 14:20, right_hand 20:26):

  * the first SKIP_STEPS (30) steps are ignored (carry-over from the previous episode), and so
    is the LAST logged row: it is the post-reset init state (fingers open, identical every
    episode), which would otherwise read as a hand release;
  * a hand is "closed" when the mean of its four finger joints (left 14:18, right 20:24) is
    > CLOSED (0.5), and "open" when it is < OPEN (0.2);
  * L-grasp: the left hand closes at some step g;
  * L-carry: while the left hand is closed (from g on), the left arm moves > CARRY (0.3) away
    from its pose at g (L2 norm in joint space, radians);
  * L-release: after an L-carry, the left hand opens after its last closed step;
  * R-grasp: the right hand closes; R-release: it opens again afterwards;
  * success: the episode was saved under a `success/` directory (the env's own verdict).

Limitation: it cannot tell placing from dropping. A hand that opens with the object over the
mat and one that opens mid-air (or closes on nothing and moves) look identical in joint space,
so L-carry / L-release are upper bounds on real carries / placements.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ROOT = "engines/sim/IsaacLab/output/infer_record"
STAGES = ["L-grasp", "L-carry", "L-release", "R-grasp", "R-release", "success"]
SKIP_STEPS = 30
CLOSED = 0.5
OPEN = 0.2
CARRY = 0.3
STATE_DIM = 26
LEFT_ARM = slice(0, 7)
LEFT_FINGERS = slice(14, 18)
RIGHT_FINGERS = slice(20, 24)


def episode_stages(states: np.ndarray, success: bool, skip: int = SKIP_STEPS) -> dict:
    """{stage: reached} for one episode's [T, 26] joint states (see the module docstring)."""
    s = np.asarray(states, dtype=np.float64)
    if s.ndim != 2 or s.shape[1] != STATE_DIM:
        raise ValueError(f"expected [T, {STATE_DIM}] states, got {s.shape}")
    s = s[skip:-1]        # drop the post-reset init row the eval logs last
    out = dict.fromkeys(STAGES, False)
    out["success"] = bool(success)
    if not len(s):
        return out
    left, right = s[:, LEFT_FINGERS].mean(1), s[:, RIGHT_FINGERS].mean(1)

    left_closed = np.flatnonzero(left > CLOSED)
    if len(left_closed):
        out["L-grasp"] = True
        g = left_closed[0]
        moved = np.linalg.norm(s[left_closed, LEFT_ARM] - s[g, LEFT_ARM], axis=1).max()
        out["L-carry"] = bool(moved > CARRY)
        out["L-release"] = out["L-carry"] and bool((left[left_closed[-1]:] < OPEN).any())

    right_closed = np.flatnonzero(right > CLOSED)
    if len(right_closed):
        out["R-grasp"] = True
        out["R-release"] = bool((right[right_closed[0]:] < OPEN).any())
    return out


def count_stages(results: list[dict]) -> dict:
    return {stage: sum(bool(r[stage]) for r in results) for stage in STAGES}


def format_row(label: str, n: int, counts: dict) -> str:
    return f"{label:22s} n={n:3d} " + "  ".join(f"{s} {counts[s]:3d}" for s in STAGES)


def is_success_path(path: str) -> bool:
    return f"{os.sep}success{os.sep}" in str(path)


def episode_files(root: Path, save_id: str) -> list[str]:
    return sorted(glob.glob(str(Path(root) / save_id / "*" / "*" / "episode_*" / "episode_*.parquet")))


def load_states(path) -> np.ndarray:
    import pandas as pd
    return np.stack(pd.read_parquet(path)["observation.state"].to_numpy())


def parse_label_args(pairs: list[str]) -> list[tuple[str, str]]:
    out = []
    for pair in pairs:
        label, sep, save_id = pair.partition("=")
        if not sep or not label or not save_id:
            raise SystemExit(f"expected LABEL=SAVE_ID, got {pair!r}")
        out.append((label, save_id))
    return out


def resolve_root(root: str) -> Path:
    p = Path(root)
    return p if p.is_absolute() else REPO_ROOT / p


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Per-episode pour-water stage table (joint-state proxy).")
    p.add_argument("pairs", nargs="+", metavar="LABEL=SAVE_ID",
                   help="row label and the eval's save_id (dir under --root)")
    p.add_argument("--root", default=DEFAULT_ROOT,
                   help=f"infer_record root (default {DEFAULT_ROOT}, relative to the repo root)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    root = resolve_root(args.root)
    for label, save_id in parse_label_args(args.pairs):
        files = episode_files(root, save_id)
        if not files:
            print(f"{label} no episodes")
            continue
        results = [episode_stages(load_states(f), is_success_path(f)) for f in files]
        print(format_row(label, len(files), count_stages(results)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
