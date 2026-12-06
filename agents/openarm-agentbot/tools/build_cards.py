"""Build the Markdown registry slot cards."""
import argparse

from openarm_agent.registry import cards
from openarm_agent.registry.skill_registry import Registry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    errors = cards.build(Registry(cards.REGISTRY), slot=args.slot, check=args.check)
    for error in errors:
        print(error)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
