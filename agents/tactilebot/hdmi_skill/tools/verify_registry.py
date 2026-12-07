"""Check the HDMI skill registry: schema, references, deploy pointer and sha256 pins.

Usage (CPU only, a few seconds):
    python agents/tactilebot/hdmi_skill/tools/verify_registry.py [--no-files]

--no-files skips reading pinned files under frozen_root (for a checkout without var/).
Exit code 0 = OK; otherwise every problem is printed, one per line.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __package__:
    from . import glossary
else:
    sys.path.insert(0, str(HERE))
    import glossary

SKILL = HERE.parent
REGISTRY = glossary.REGISTRY
DEPLOYED = SKILL / 'registry' / 'DEPLOYED.json'
CARDS = SKILL / 'registry' / 'cards'

KINDS = {'skill', 'policy', 'pipeline', 'verifier'}
NODE_ID = re.compile(r'^(skill|policy|pipeline|verifier)\.hdmi_[a-z0-9_]+\.v\d+(\.\d+)?$')
STATUSES = {'candidate', 'admitted', 'rejected', 'retired'}
USES = {'collect', 'deploy'}
EVIDENCE_KEYS = {'run', 'benchmark', 'seeds', 'n', 'passed', 'pass', 'gate', 'report', 'pins', 'split'}
EDGE_TYPES = {'REQUIRES', 'COUPLED_WITH', 'VERIFIED_BY', 'CAN_RECOVER'}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def check_naming(naming):
    problems = []
    keys = {'code': set(), 'name': set()}
    for group in glossary.GROUPS:
        entries = naming.get(group) if isinstance(naming, dict) else None
        if not isinstance(entries, list) or not entries:
            problems.append(f'naming: {group} must be a non-empty list')
            continue
        for index, entry in enumerate(entries, 1):
            fields = ('code', 'name', 'title_zh', 'definition')
            if not isinstance(entry, dict) or not all(nonempty_text(entry.get(field)) for field in fields):
                problems.append(f'naming: {group} entry {index} needs non-empty {", ".join(fields)}')
                continue
            for field, seen in keys.items():
                value = entry[field]
                if value in seen:
                    problems.append(f'naming: duplicate {field} {value}')
                seen.add(value)
    return problems


def check(registry, deployed, frozen_root, read_files=True, cards_dir=CARDS, skill_dir=SKILL):
    problems = []
    nodes = registry.get('nodes', [])
    ids = [n.get('id') for n in nodes]
    by_id = {n.get('id'): n for n in nodes}
    for dup in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        problems.append(f'duplicate id {dup}')
    aliases = set()

    def pin(rel, digest, where, *, tracked=False):
        if not tracked and not read_files:
            return
        path = (skill_dir if tracked else frozen_root) / rel
        if not path.is_file():
            problems.append(f'{where}: missing {rel}')
        elif sha256(path) != digest:
            problems.append(f'{where}: sha256 differs for {rel}')

    for n in nodes:
        nid = n.get('id', '?')
        slot = n.get('slot', '')
        if not isinstance(nid, str) or not NODE_ID.fullmatch(nid):
            problems.append(f'{nid}: invalid HDMI id')
        elif nid.split('.v', 1)[0] != slot:
            problems.append(f'{nid}: id must be <slot>.v<version>')
        if not isinstance(slot, str) or n.get('kind') not in KINDS or not slot.startswith(f"{n.get('kind')}."):
            problems.append(f'{nid}: kind/slot mismatch')
        if not nonempty_text(n.get('title')):
            problems.append(f'{nid}: title must be non-empty text')
        node_aliases = n.get('aliases')
        if not isinstance(node_aliases, list) or not node_aliases or not all(map(nonempty_text, node_aliases)):
            problems.append(f'{nid}: aliases must be a non-empty list of non-empty strings')
        else:
            for alias in node_aliases:
                if alias in by_id:
                    problems.append(f'{nid}: alias equals a node id: {alias}')
                if alias in aliases:
                    problems.append(f'{nid}: duplicate alias {alias}')
                aliases.add(alias)
        if n.get('status') not in STATUSES:
            problems.append(f'{nid}: bad status {n.get("status")}')
        if not set(n.get('use', [])) <= USES:
            problems.append(f'{nid}: bad use {n.get("use")}')
        if n.get('use') and n.get('status') != 'admitted':
            problems.append(f'{nid}: only admitted nodes may have a use')
        if n.get('status') == 'admitted' and not any(e.get('pass') and e.get('split') == 'admission'
                                                     for e in n.get('evidence', [])):
            problems.append(f'{nid}: admitted without a passing admission evidence entry')
        for c in n.get('components', []):
            if c not in by_id:
                problems.append(f'{nid}: unknown component {c}')
        artifact = n.get('artifact', {})
        files = artifact.get('files', {})
        entry = artifact.get('entry')
        entry_dir = Path(entry).parent if entry else None
        if entry and (Path(entry).is_absolute() or '..' in Path(entry).parts
                      or entry_dir == Path('.') or entry not in files):
            problems.append(f'{nid}: entry must be a pinned path relative to hdmi_skill')
            entry_dir = None
        for rel, digest in files.items():
            tracked = entry_dir is not None and Path(rel).is_relative_to(entry_dir)
            if tracked and '..' in Path(rel).parts:
                problems.append(f'{nid}: invalid tracked path {rel}')
                continue
            pin(rel, digest, nid, tracked=tracked)
        for rel, digest in artifact.get('frozen_registration_files', {}).items():
            pin(rel, digest, f'{nid}:frozen_registration')
        if read_files and 'snapshot' in n.get('artifact', {}):
            if n['artifact'].get('snapshot_deleted'):
                if n.get('status') not in ('retired', 'rejected') or n.get('use'):
                    problems.append(f'{nid}: only retired/rejected nodes without a use may have a deleted snapshot')
            elif not (frozen_root / n['artifact']['snapshot']).is_dir():
                problems.append(f'{nid}: missing snapshot {n["artifact"]["snapshot"]}')
        for e in n.get('evidence', []):
            missing = EVIDENCE_KEYS - set(e)
            if missing:
                problems.append(f'{nid}: evidence {e.get("run")} lacks {sorted(missing)}')
                continue
            if e['pass'] != (e['passed'] == e['n']) and e['pass']:
                problems.append(f'{nid}: evidence {e["run"]} pass flag inconsistent')
            for p in e['pins']:
                if p not in by_id:
                    problems.append(f'{nid}: evidence {e["run"]} pins unknown {p}')
            pin(e['report']['path'], e['report']['sha256'], f'{nid}:{e["run"]}')
            if read_files and not (frozen_root / e['gate']).is_file():
                problems.append(f'{nid}: evidence {e["run"]} gate missing {e["gate"]}')

    for edge in registry.get('edges', []):
        if edge.get('type') not in EDGE_TYPES:
            problems.append(f'edge {edge}: bad type')
        for end in ('src', 'dst'):
            if edge.get(end) not in by_id:
                problems.append(f'edge {edge}: unknown {end}')

    for use in sorted(USES):
        entry = deployed.get(use)
        if not entry:
            problems.append(f'DEPLOYED: no {use} pointer')
            continue
        node = by_id.get(entry.get('node'))
        if node is None:
            problems.append(f'DEPLOYED.{use}: unknown node {entry.get("node")}')
        elif node.get('status') != 'admitted' or use not in node.get('use', []):
            problems.append(f'DEPLOYED.{use}: {node["id"]} is not admitted for {use}')
        if entry.get('pending') and entry['pending'] not in by_id:
            problems.append(f'DEPLOYED.{use}: unknown pending node {entry["pending"]}')
    frozen = deployed.get('frozen_registration')
    if frozen:
        pin(frozen['path'], frozen['sha256'], 'DEPLOYED.frozen_registration')

    slots = {n['slot'] for n in nodes if n.get('status') in ('admitted', 'candidate')
             and isinstance(n.get('slot'), str)}
    for slot in sorted(slots):
        if not (cards_dir / f'{slot}.md').is_file():
            problems.append(f'card missing for slot {slot}')
    for card in sorted(cards_dir.glob('*.md')):
        text = card.read_text()
        for run in {part.split(']')[0] for part in text.split('[ev:')[1:]}:
            if not any(e.get('run') == run for n in nodes for e in n.get('evidence', [])):
                problems.append(f'{card.name}: cites unknown evidence [ev:{run}]')
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--no-files', action='store_true', help='skip pinned files under frozen_root')
    args = parser.parse_args(argv)
    registry = json.loads(REGISTRY.read_bytes())
    deployed = json.loads(DEPLOYED.read_bytes())
    try:
        naming = json.loads(glossary.NAMING.read_bytes())
    except (OSError, ValueError) as error:
        print(f'naming.json: {error}')
        return 1
    frozen_root = (REGISTRY.parent.parent / registry['frozen_root']).resolve()
    problems = check(registry, deployed, frozen_root, read_files=not args.no_files)
    problems.extend(check_naming(naming))
    if not problems and not glossary.is_current(glossary.GLOSSARY, glossary.render(registry, naming)):
        problems.append('GLOSSARY.md is stale; regenerate with hdmi_skill/tools/glossary.py')
    for p in problems:
        print(p)
    print('OK' if not problems else f'{len(problems)} problem(s)')
    return 0 if not problems else 1


if __name__ == '__main__':
    sys.exit(main())
