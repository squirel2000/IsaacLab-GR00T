"""Generate the HDMI naming glossary from the two registry manifests."""
import argparse
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
REGISTRY = SKILL / 'registry' / 'registry.json'
NAMING = SKILL / 'registry' / 'naming.json'
GLOSSARY = SKILL / 'GLOSSARY.md'
GROUPS = {'stages': '階段', 'gates': '門檻', 'metrics': '指標'}


def render(registry, naming):
    lines = [
        '# HDMI 名稱對照表',
        '',
        '<!-- 由 tools/glossary.py 產生。 -->',
        '',
        '## Registry 節點',
        '',
        '| 舊代碼或別名 | 名稱 | 意義 |',
        '| --- | --- | --- |',
    ]
    for node in registry['nodes']:
        aliases = ', '.join(f"`{alias}`" for alias in node['aliases'])
        lines.append(f"| {aliases} | `{node['id']}` | {node['title']} |")
    for group, title in GROUPS.items():
        lines.extend([
            '',
            f'## {title}',
            '',
            '| 舊代碼 | 名稱 | 意義 |',
            '| --- | --- | --- |',
        ])
        for entry in naming[group]:
            lines.append(
                f"| `{entry['code']}` | `{entry['name']}` | "
                f"{entry['title_zh']}。{entry['definition']} |"
            )
    return '\n'.join(lines) + '\n'


def is_current(path, expected):
    return path.is_file() and path.read_bytes() == expected.encode('utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if the glossary needs regeneration')
    args = parser.parse_args(argv)
    registry = json.loads(REGISTRY.read_bytes())
    naming = json.loads(NAMING.read_bytes())
    expected = render(registry, naming)
    if args.check:
        if not is_current(GLOSSARY, expected):
            print('GLOSSARY.md is stale; regenerate with hdmi_skill/tools/glossary.py')
            return 1
    else:
        GLOSSARY.write_bytes(expected.encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
