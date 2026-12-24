import pytest

from openarm_agent.registry.seeds import parse_seeds, seed_findings
from openarm_agent.registry.skill_registry import Registry


@pytest.mark.parametrize(("value", "expected"), [
    ("4-6", {4, 5, 6}), ("-2--1", {-2, -1}), ([2, 2, 7], {2, 7}), ([], set()),
    ("6-4", None), ("36 seeds (REPORT.md)", None), ([1, True], None), ("2", None),
    ("3420,3480", {3420, 3480}), ("1-2,5,7-8", {1, 2, 5, 7, 8}), ("1-2,x", None), ("1-2,", None),
])
def test_parse_seeds(value, expected):
    assert parse_seeds(value) == expected


def test_admission_overlap_and_coverage():
    def node(name, kind="skill"):
        return dict(id=name, slot=name, kind=kind, version=1, status="admitted")

    def evidence(run, split, values, pins=()):
        return {"run": run, "split": split, "seeds": values, "pins": list(pins),
                "n": 1, "pass": 1, "passed": True, "benchmark": "test", "gate": "pass", "report": None}

    registry = Registry(data={"nodes": [node("a"), node("b"), node("c"), node("p", "pipeline")], "edges": []})
    registry.add_evidence("p", evidence("admit", "admission", "10-12", ["a"]))
    registry.add_evidence("b", evidence("dev", "dev", [12, 15], ["a"]))
    registry.add_evidence("b", evidence("repeat", "rerun", [12], ["a"]))
    with pytest.raises(ValueError, match="invalid split"):
        registry.add_evidence("a", evidence("bad", "test", []))
    with pytest.raises(ValueError, match="missing split"):
        registry.add_evidence("a", {"run": "missing"})
    assert registry.validate() == []
    errors, warnings = seed_findings(registry)
    assert errors == ["p/admit overlaps b/dev on a: [12]"]
    assert warnings == ["b: no passed admission evidence", "c: no passed admission evidence"]
    registry.nodes["p"]["evidence"][0].pop("split")
    assert registry.validate() == ["p: evidence admit missing split"]


def test_ledger_rows_reservations_and_next_free(tmp_path):
    from openarm_agent.registry.seeds import ledger, next_free

    class Reg:
        nodes = {"a.v1": {"evidence": [{"run": "r1", "seeds": "4100-4149", "split": "admission"},
                                       {"run": "r2", "seeds": "4100-4149", "split": "rerun"},
                                       {"run": "c", "seeds": "calib", "split": "calibration"}]}}

    arms = tmp_path / "arms_x.txt"
    arms.write_text("# comment\nfresh 4300-4349 --flag\nsmoke 4250-4251 collect\n")
    rows = ledger(Reg(), [arms])
    assert [(lo, hi, split) for lo, hi, split, _ in rows] == [
        (4100, 4149, "admission"), (4100, 4149, "rerun"), (4250, 4251, "reserved"), (4300, 4349, "reserved")]
    assert rows[-1][3] == ["arms_x.txt:fresh"]
    assert next_free(rows) == 4350
    assert next_free([(6950, 6999, "dev", [])]) is None
