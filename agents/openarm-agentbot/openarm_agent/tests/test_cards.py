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
    assert warnings == ["4 _TODO_ sections", "1 Review: draft cards"]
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
