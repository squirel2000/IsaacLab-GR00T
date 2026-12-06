"""Print the seed ledger: ranges already used by registry evidence or reserved by tools/arms_*.txt, and the next free
block for a new admission run.

    python -m openarm_agent seed-ledger [--block 50]
"""
import argparse
import sys
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT))
from openarm_agent.registry import cards, seeds  # noqa: E402
from openarm_agent.registry.skill_registry import Registry  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--block", type=int, default=50, help="admission block size (default 50)")
    args = parser.parse_args()
    rows = seeds.ledger(Registry(cards.REGISTRY), sorted((AGENT / "tools").glob("arms_*.txt")))
    print(cards._table(("Seeds", "Split", "Used by"),
                       ((f"{lo}-{hi}", split, ", ".join(runs)) for lo, hi, split, runs in rows)))
    start = seeds.next_free(rows, block=args.block)
    print(f"\nNext free admission block: {start}-{start + args.block - 1}" if start is not None
          else "\nNo free block below 7000 (7000-7029 is the residual-RL bench).")


if __name__ == "__main__":
    main()
