"""Generate the sealed F3d condition manifest. Running this module starts no lab."""
import argparse
import hashlib
import json
from pathlib import Path
import random

if __package__:
    from .skill_s1b_run import conditions, stress_conditions
else:
    from skill_s1b_run import conditions, stress_conditions


PLAN_SEED = 20261125
OUT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill/fh_f3b1"


def heldout():
    rng = random.Random(PLAN_SEED)
    train = conditions() + stress_conditions()
    directions = [i * 22.5 for i in range(16)]
    train_offset = {od for _, offset, od, _, _ in train if offset}
    train_tilt = {td for _, _, _, tilt, td in train if tilt}
    offset_dirs = [d for d in directions if d not in train_offset]
    tilt_dirs = [d for d in directions if d not in train_tilt]
    cells = []
    for offset in (.75, 1.25, 1.75):
        cells.extend((f'o{offset:g}_d{d:g}_t0', offset, d, 0., 0.)
                     for d in rng.sample(offset_dirs, 8))
    for tilt in (.5, 1.25):
        cells.extend((f'o0_t{tilt:g}_d{d:g}', 0., 0., tilt, d)
                     for d in rng.sample(tilt_dirs, 8))
    rng.shuffle(cells)
    seeds = rng.sample(range(1000, 10_000), len(cells))
    return [dict(condition=cell, seed=seed) for cell, seed in zip(cells, seeds, strict=True)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(heldout(), indent=2) + "\n").encode()
    (args.out / "heldout.json").write_bytes(data)
    (args.out / "heldout.sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  heldout.json\n")


if __name__ == "__main__":
    main()
