from openarm_agent.registry import cards
from openarm_agent.registry.skill_registry import Registry


def test_card_build_check_and_preserve_hand_bytes(tmp_path):
    registry = Registry(cards.REGISTRY)
    slot = "motion.approach"
    path = tmp_path / f"{slot}.md"
    assert cards.build(registry, slot=slot, check=True, directory=tmp_path) == [f"{path.name}: missing card"]
    assert cards.build(registry, slot=slot, directory=tmp_path) == []
    raw = path.read_bytes().replace(b"## Flow\n_TODO_", b"## Flow\r\nHand notes.  \r\n[ev:m5_fresh_llm]")
    path.write_bytes(raw)
    registry.in_slot(slot)[-1]["config"]["test"] = 5
    assert cards.build(registry, slot=slot, check=True, directory=tmp_path) == [f"{path.name}: stale blocks params"]
    assert cards.build(registry, slot=slot, directory=tmp_path) == []
    assert cards.BLOCK.sub("", path.read_bytes().decode()) == cards.BLOCK.sub("", raw.decode())
    assert b"## Flow\r\nHand notes.  \r\n[ev:m5_fresh_llm]" in path.read_bytes()
    assert cards.build(registry, slot=slot, check=True, directory=tmp_path) == []
    errors, warnings = cards.lint(registry, directory=tmp_path)
    assert errors == []
    assert warnings == ["5 _TODO_ sections", "1 Review: draft cards", "1 admitted cards without a contract"]
    path.write_bytes(path.read_bytes().replace(b"[ev:m5_fresh_llm]", b"[ev:unknown]"))
    assert "unknown evidence run unknown" in cards.lint(registry, directory=tmp_path)[0][0]


def test_reference_caps(tmp_path):
    path = tmp_path / "test.md"
    path.write_text("# test\n\n## Judging\n" + "x" * 7000 + "\n\n## Common failures and fixes\nNotes")
    proposal = cards.proposal_cards(["test"], tmp_path)["test"]
    assert len(proposal) == 2500 and proposal.endswith("[truncated]")
    repair, = cards.repair_cards(["test"], tmp_path)
    assert len(repair) + len("\n\n## Reference cards\n\n") == 6000
    assert repair.endswith("[truncated]")


CONTRACT_CARD = """# demo.pick
Review: draft

## Judging
Success is the object held at wrist +5 cm. More text [ev:packing_r11].

## Contract
Runtime interface.

```yaml
schema: skillkit/contract@1
verb: pick
agent_stepped: true
embodiment: openarm_o6
objects: [box]
inputs: [{name: box_pose, frame: world}]
outputs: [{name: hand_state}]
pre: ["box seen lying on the table"]
post: "box not seen at its planned spot at wrist +5 cm"
outcomes: {held: reached, missed: stalled}
budget: {steps: 300, retries: 2, source: "p99 x 1.5"}
monitor: []
requires: ["SAM3 server"]
binding: []
couples: []
coupled_with: []
symptoms:
  - {code: PICK_MISS, detect: "box still at its planned spot", resume_when: "plan look ready"}
reports: ["attempt"]
tests: []
safety: []
```

## Evidence
"""


def test_contract_parse_lint_and_skill_view():
    data = cards.contract(CONTRACT_CARD)
    assert data["outcomes"] == {"held": "reached", "missed": "stalled"}
    assert cards.contract_errors("demo", data) == []
    view = cards.skill_view("demo.pick", CONTRACT_CARD)
    assert view.startswith("---\nname: demo.pick\ndescription: \"Success is the object held at wrist +5 cm\"\n---")
    assert "| PICK_MISS | box still at its planned spot | stalled | R2 | plan look ready |" in view
    assert "- 300 env steps, 2 retries" in view
    scripted = CONTRACT_CARD.replace("agent_stepped: true", "agent_stepped: false")
    assert cards.skill_view("demo.pick", scripted) is None
    assert cards.contract("# no contract\n\n## Judging\nx\n") is None


def test_contract_errors_name_the_broken_field():
    bad = cards.contract(CONTRACT_CARD.replace("missed: stalled", "missed: failed")
                         .replace("code: PICK_MISS,", "code: PICK_NOPE,").replace("steps: 300", "steps: many"))
    del bad["safety"]
    errors = cards.contract_errors("demo", bad)
    assert "demo: contract misses safety" in errors
    assert "demo: outcome missed maps to unknown status failed" in errors
    assert "demo: budget needs integer steps and a source" in errors
    assert "demo: symptom code PICK_NOPE not in commons/failures/pick.yaml" in errors


def test_packing_template_contracts_are_clean():
    registry = Registry(cards.REGISTRY)
    for slot in ("pick.pouch.m2_qlatch", "place.tray"):
        data = cards.contract((cards.CARD_DIR / f"{slot}.md").read_text(encoding="utf-8"))
        assert cards.contract_errors(slot, data) == [], slot
        assert data["agent_stepped"] is False and cards.skill_view(slot, (cards.CARD_DIR / f"{slot}.md").read_text()) is None
    assert cards.lint(registry)[0] == []


def applies_contract():
    data = cards.contract(CONTRACT_CARD)
    data["applies_when"] = [{"id": "box_visible", "cond": "Box is visible.", "check": "camera",
                             "src": "spec", "ev": "demo spec"}]
    return data


def test_applies_when_valid_and_optional():
    assert cards.contract_errors("demo", applies_contract()) == []
    assert cards.contract_errors("demo", cards.contract(CONTRACT_CARD)) == []


def test_applies_when_duplicate():
    data = applies_contract()
    data["applies_when"].append(data["applies_when"][0].copy())
    assert cards.contract_errors("demo", data) == ["demo: applies_when duplicate id box_visible"]


def test_applies_when_missing_cond():
    data = applies_contract()
    del data["applies_when"][0]["cond"]
    assert cards.contract_errors("demo", data) == ["demo: applies_when missing cond"]


def test_applies_when_missing_check():
    data = applies_contract()
    del data["applies_when"][0]["check"]
    assert cards.contract_errors("demo", data) == ["demo: applies_when missing check"]


def test_applies_when_unknown_src():
    data = applies_contract()
    data["applies_when"][0]["src"] = "unknown"
    assert cards.contract_errors("demo", data) == ["demo: applies_when unknown src unknown"]
