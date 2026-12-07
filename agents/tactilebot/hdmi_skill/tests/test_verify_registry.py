"""CPU tests for hdmi_skill/tools/verify_registry.py (no simulator, no var/ needed)."""
import copy
import json
from pathlib import Path

import pytest

from hdmi_skill.tools import glossary, verify_registry as vr

SKILL = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((SKILL / 'registry' / 'registry.json').read_text())
DEPLOYED = json.loads((SKILL / 'registry' / 'DEPLOYED.json').read_text())


def run(registry=REGISTRY, deployed=DEPLOYED):
    return vr.check(registry, deployed, Path('/nonexistent'), read_files=False)


def test_checked_in_registry_is_consistent():
    assert run() == []


def test_deploy_pointer_must_be_admitted_for_its_use():
    deployed = copy.deepcopy(DEPLOYED)
    deployed['deploy']['node'] = 'pipeline.hdmi_act_early_handover.v1'
    assert any('not admitted for deploy' in p for p in run(deployed=deployed))


def test_admitted_needs_passing_admission_evidence():
    registry = copy.deepcopy(REGISTRY)
    node = next(n for n in registry['nodes'] if n['id'] == 'pipeline.hdmi_act_early_handover.v1')
    node['status'] = 'admitted'
    assert any('without a passing admission' in p for p in run(registry=registry))


def test_unknown_component_and_duplicate_id():
    registry = copy.deepcopy(REGISTRY)
    registry['nodes'][0]['components'] = ['policy.missing.v9']
    registry['nodes'].append(copy.deepcopy(registry['nodes'][1]))
    problems = run(registry=registry)
    assert any('unknown component' in p for p in problems)
    assert any('duplicate id' in p for p in problems)


def test_card_citing_unknown_evidence(tmp_path):
    for card in (SKILL / 'registry' / 'cards').glob('*.md'):
        (tmp_path / card.name).write_text(card.read_text())
    (tmp_path / 'skill.hdmi_insert.md').write_text('see [ev:no_such_run]')
    problems = vr.check(REGISTRY, DEPLOYED, Path('/nonexistent'), read_files=False, cards_dir=tmp_path)
    assert any('unknown evidence [ev:no_such_run]' in p for p in problems)


def test_tracked_entry_and_hash_checked_without_var(tmp_path):
    node = next(n for n in REGISTRY['nodes'] if n['id'] == 'skill.hdmi_insert.v5.1')
    entry = node['artifact']['entry']
    tracked_entry = tmp_path / entry
    tracked_entry.parent.mkdir(parents=True)
    problems = vr.check(REGISTRY, DEPLOYED, tmp_path, read_files=False, skill_dir=tmp_path)
    assert f"{node['id']}: missing {entry}" in problems
    tracked_entry.write_text('changed')
    problems = vr.check(REGISTRY, DEPLOYED, tmp_path, read_files=False, skill_dir=tmp_path)
    assert f"{node['id']}: sha256 differs for {entry}" in problems


@pytest.mark.parametrize(('field', 'value', 'message'), [
    ('id', 'skill.hdmi_insert.v5.1.0', 'invalid HDMI id'),
    ('id', 'skill.insert.v5.1', 'invalid HDMI id'),
    ('slot', 'skill.hdmi_other', 'id must be <slot>.v<version>'),
    ('title', ' ', 'title must be non-empty'),
    ('aliases', [], 'aliases must be a non-empty list'),
    ('aliases', [REGISTRY['nodes'][-1]['id']], 'alias equals a node id'),
    ('aliases', REGISTRY['nodes'][-1]['aliases'], 'duplicate alias'),
])
def test_invalid_node_names(field, value, message):
    registry = copy.deepcopy(REGISTRY)
    registry['nodes'][0][field] = value
    assert any(message in problem for problem in run(registry=registry))


def test_naming_codes_and_names_are_unique_across_groups():
    naming = json.loads(glossary.NAMING.read_bytes())
    naming['metrics'].append(naming['gates'][0].copy())
    assert vr.check_naming(naming) == [
        'naming: duplicate code G1',
        'naming: duplicate name success_rate',
    ]


def test_stale_glossary_fails_generator_and_verifier(tmp_path, monkeypatch):
    path = tmp_path / 'GLOSSARY.md'
    path.write_text('stale')
    monkeypatch.setattr(glossary, 'GLOSSARY', path)
    assert glossary.main(['--check']) == 1
    assert vr.main(['--no-files']) == 1
    assert glossary.main([]) == 0
    assert path.read_bytes() == (SKILL / 'GLOSSARY.md').read_bytes()
    assert glossary.main(['--check']) == 0
    assert vr.main(['--no-files']) == 0
