"""Build the Markdown registry slot cards, and the SKILL.md views of agent-stepped skills.

The card is the only skill document. `--skill-views DIR` writes DIR/<slot>/SKILL.md for every card whose Contract has
`agent_stepped: true` (a scripted node gets no view); the views are generated output, never edited by hand.
"""
import argparse
from pathlib import Path

from openarm_agent.registry import cards
from openarm_agent.registry.skill_registry import Registry


def write_views(registry, out, directory=cards.CARD_DIR):
    written = []
    for slot in sorted({n["slot"] for n in registry.nodes.values()}):
        path = directory / f"{slot}.md"
        view = cards.skill_view(slot, path.read_text(encoding="utf-8")) if path.exists() else None
        if view is not None:
            target = out / slot / "SKILL.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(view, encoding="utf-8")
            written.append(target)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--skill-views", type=Path, metavar="DIR",
                        help="write DIR/<slot>/SKILL.md for agent-stepped skills (e.g. var/skill_views)")
    args = parser.parse_args()
    registry = Registry(cards.REGISTRY)
    errors = cards.build(registry, slot=args.slot, check=args.check)
    for error in errors:
        print(error)
    if args.skill_views and not errors:
        for path in write_views(registry, args.skill_views):
            print(path)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
