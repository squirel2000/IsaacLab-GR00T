# Review entry template

The controller writes review entries into `docs/agent/REVIEW.md` automatically from the Reviewer's structured
JSON (`docs/agent/tasks/<TASK-ID>/review-r<N>.json`). Use this template only for a review produced outside the
controller; convert it to JSON and record it with `dual_agent.py record-review <TASK-ID> --file <json>`.

```yaml
verdict: CHANGES_REQUESTED        # PASS / CHANGES_REQUESTED / BLOCKED
summary: "<two or three sentences>"
acceptance_criteria:              # one per packet criterion, same order
  - criterion: "<copied text>"
    status: met                   # met / unmet / unverified
    evidence: "<file:line, test name, exit code>"
findings:
  - finding_id: R-001
    severity: P1                  # P0 critical · P1 major · P2 minor · P3 suggestion
    confidence: confirmed         # confirmed / suspected
    location: "src/example.py:42"
    evidence: "<code path, failing case or test evidence>"
    impact: "<observable failure or risk>"
    suggested_fix: "<minimal remediation>"
    validation: "<how to verify the fix>"
scope_notes: []
```

Disposition rules (enforced by `triage`): every finding gets accept / defer / reject; a confirmed P0/P1 can only
be accepted (fixed) or escalated to a Human; P0/P1 are never deferred; defer and reject need a reason. Deferred
findings are appended to the PLAN.md backlog.
