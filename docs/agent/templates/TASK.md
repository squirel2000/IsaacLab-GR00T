# Task Packet — {{TASK_ID}}

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet {{TASK_ID}}`.

```yaml
task_id: "{{TASK_ID}}"
objective: {{OBJECTIVE}}
context_refs:
  - "docs/agent/SPEC.md"
  - "docs/agent/ARCHITECTURE.md"
  - "docs/agent/PLAN.md"
baseline_commit: "{{BASELINE}}"
branch: "{{BRANCH}}"
worktree: "{{WORKTREE}}"
allowed_paths:
  - "<FILL: repo-relative files or directories the executor may change>"
protected_paths:
  - "<FILL: paths that must not change, or N/A>"
constraints:
  - "<FILL: runtime / compatibility / safety / performance constraints>"
implementation_steps:
  - "<FILL: step 1>"
acceptance_criteria:
  - "<FILL: observable, verifiable criterion>"
validation_commands:
  - "<FILL: command run from the worktree root, e.g. conda run -n env_isaaclab python -m unittest discover -s <dir>>"
expected_artifacts:
  - "diff"
  - "test evidence"
  - "handoff report"
stop_conditions:
  - "out-of-scope change required"
  - "unsafe or destructive operation required"
  - "spec / plan conflict"
  - "unresolved blocker"
```

## Notes (not parsed)
- Risk level and approvals obtained:
- Simplified single-agent mode? If yes, why (record in STATUS notes as well):
