import sys

from tools import skill_lint


def test_lint_and_admission_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["skill-lint"])
    assert skill_lint.main() == 0
    assert "Baselined findings: 7" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["skill-lint", "--admit", "pipeline.pour_water.v4"])
    assert skill_lint.main() == 1
    result = capsys.readouterr().out
    assert "card requires review" in result and "no passed admission evidence" in result
    assert "ground-truth leak in related pipeline/graph" not in result


def test_admission_checks_even_baselined_leaks(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["skill-lint", "--admit", "pipeline.pour_water.v3"])
    assert skill_lint.main() == 1
    assert "ground-truth leak in related pipeline/graph: registry/graph_pour_water_v3.json" in capsys.readouterr().out
