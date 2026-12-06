#!/usr/bin/env python3
"""Fake `claude -p` for controller tests. Verdict selected with FAKE_REVIEW."""
import json
import os
import re
import sys
from pathlib import Path


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--version"]:
        print("0.0.0 (Claude Code fake)")
        return 0
    assert "-p" in argv, argv
    tools = argv[argv.index("--tools") + 1]
    assert tools == "Read,Grep,Glob", tools  # the controller must restrict the reviewer
    assert os.environ.get("DUAL_AGENT_ROLE") == "reviewer"
    assert "CLAUDECODE" not in os.environ
    bundle = Path.cwd()  # the controller runs the reviewer from the bundle, never the worktree
    assert (bundle / "scope.md").is_file(), "reviewer cwd must be the review bundle"
    wt = Path(argv[argv.index("--add-dir") + 1])
    assert (wt / ".git").exists(), "--add-dir must be the task worktree"
    sys.stdin.read()
    scope = (bundle / "scope.md").read_text()
    sect = scope.split("## Acceptance criteria", 1)[1].split("##", 1)[0]
    crits = [re.sub(r"^\d+\.\s*", "", l).strip() for l in sect.splitlines() if re.match(r"^\d+\.", l)]
    mode = os.environ.get("FAKE_REVIEW", "pass")
    if mode == "tamper":
        (wt / "calc" / "add.py").write_text("# reviewer tampered\n")
    findings = []
    if mode in ("changes_p1",):
        findings = [{"finding_id": "R-001", "severity": "P1", "confidence": "confirmed",
                     "location": "calc/add.py:2", "evidence": "fake", "impact": "fake major issue",
                     "suggested_fix": "fix it", "validation": "rerun tests"}]
    if mode in ("changes_p2", "pass_with_p3"):
        findings = [{"finding_id": "R-001", "severity": "P2" if mode == "changes_p2" else "P3",
                     "confidence": "confirmed", "location": "calc/add.py:1", "evidence": "fake",
                     "impact": "minor", "suggested_fix": "docstring", "validation": "n/a"}]
    verdict = {"pass": "PASS", "tamper": "PASS", "pass_with_p3": "PASS"}.get(mode, "CHANGES_REQUESTED")
    review = {"verdict": verdict, "summary": f"fake review ({mode})",
              "acceptance_criteria": [{"criterion": c, "status": "met", "evidence": "fake"} for c in crits],
              "findings": findings, "scope_notes": []}
    print(json.dumps({"type": "result", "is_error": False, "result": json.dumps(review),
                      "structured_output": review}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
