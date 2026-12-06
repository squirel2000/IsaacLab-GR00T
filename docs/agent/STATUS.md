# STATUS — dual-agent workflow

The YAML block between the markers is written only by `.claude/skills/dual-agent/scripts/dual_agent.py`. Do not hand-edit it; use the controller (`block`, `unblock`, ...). Free-form handoff notes go under **Notes**.

<!-- dual-agent:status:begin -->
```yaml
active_task: null
state: "IDLE"
orchestrator: "claude"
write_owner: "none"
baseline_commit: null
result_ref: null
branch: null
worktree: null
review_round: 0
fix_round: 0
last_verdict: null
last_validation: null
executor_sandbox: null
executor_session: null
blocked_from: null
next_action: "Start a task: dual_agent.py new-task TASK-001 --objective \"...\""
blockers: []
updated_at: "2026-12-06T14:46:06+08:00"
```
<!-- dual-agent:status:end -->

## Task history
<!-- dual-agent:history:begin -->
<!-- dual-agent:history:end -->

## Notes
- 2026-12-06 · Workflow built and accepted (see VALIDATION.md "BUILDER ACCEPTANCE"). No task is active.
- 2026-12-06 · Executor sandbox decided: `landlock` (DECISIONS D-003, approved by the Human). The controller
  was hardened after an independent audit (D-008), and acceptance A3 passed with real Codex under that
  confinement. `dispatch` works here now.
- 2026-12-06 · A second independent audit found 1 P0, 3 P1 and several P2/P3 issues. All were fixed with regression
  tests (DECISIONS D-011; 57 tests pass), and A3 was re-run with real Codex on the final controller. Inspect task
  results with `dual_agent.py diff TASK`, not plain git in the task worktree.
- This super-repo's main checkout is usually dirty (submodule pointers). Always plan with
  `new-task ... --create-worktree`.
