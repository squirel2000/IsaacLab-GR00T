# STATUS — dual-agent workflow

The YAML block between the markers is written only by `.claude/skills/dual-agent/scripts/dual_agent.py`. Do not hand-edit it; use the controller (`block`, `unblock`, ...). Free-form handoff notes go under **Notes**.

<!-- dual-agent:status:begin -->
```yaml
active_task: "TASK-013"
state: "COMPLETED"
orchestrator: "claude"
write_owner: "none"
baseline_commit: "a22f68a7ae9eaa09d64cb2d9f12852d29824eba2"
result_ref: "worktree-diff:d1c2169ad23f"
branch: "task/task-013"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-013"
review_round: 3
fix_round: 2
last_verdict: "PASS"
last_validation: "r2: pass (5 cmd) @ 2026-12-23T00:58:16+08:00"
executor_sandbox: "landlock (approved: Human (repo owner) approved in chat on 2026-12-06: 'Scratch A3 + this repo')"
executor_session: "01a29eaa-0ee9-7dd3-91a1-5e9340725d10 (CODEX_HOME=/home/asus/.local/state/dual-agent/IsaacLab-GR00T-622d666fbd94/TASK-013/codex-home)"
packet_sha: "0898cf2fdaed4679b3387925fddce61c2e8729dcd49562705f989f7d731f2fad"
config_sha: "9e4d755f432d382e0559d73ddc52e7287e88fcdfbe233aeb9079fdc348ed9525"
round_sha: "e3d0b275d7dd5e6de431647d2d53818368edc01e65bcb807612321d47059c20c"
review_sha: "9508dab342fd5f74098dbd9ccc3b005b9488479b133df078cf7e6db69d6929d6"
blocked_from: null
next_action: "None — start the next task with new-task"
blockers: []
updated_at: "2026-12-23T01:02:27+08:00"
```
<!-- dual-agent:status:end -->

## Task history
<!-- dual-agent:history:begin -->
| task_id | state | baseline | result_ref | reviews | fixes | updated_at |
|---|---|---|---|---|---|---|
| [TASK-001](tasks/TASK-001/TASK.md) | COMPLETED | `d51db5d518` | worktree-diff:d763d920e36c | 3 | 2 | 2026-12-21T14:38:52+08:00 |
| [TASK-002](tasks/TASK-002/TASK.md) | COMPLETED | `c57d40e67c` | worktree-diff:f6de1e7f41d9 | 3 | 2 | 2026-12-21T15:57:51+08:00 |
| [TASK-003](tasks/TASK-003/TASK.md) | ABANDONED | `2f4228f928` | worktree-diff:e4f6587c7b4c | 0 | 0 | 2026-12-21T16:13:14+08:00 |
| [TASK-004](tasks/TASK-004/TASK.md) | ABANDONED | `2f4228f928` | worktree-diff:eb5ee6d86274 | 0 | 0 | 2026-12-21T16:23:11+08:00 |
| [TASK-005](tasks/TASK-005/TASK.md) | COMPLETED | `18379a1e9d` | worktree-diff:59ed37a9922d | 3 | 2 | 2026-12-21T21:29:38+08:00 |
| [TASK-006](tasks/TASK-006/TASK.md) | ABANDONED | `18379a1e9d` |  | 0 | 0 | 2026-12-21T21:43:31+08:00 |
| [TASK-007](tasks/TASK-007/TASK.md) | COMPLETED | `cffcae1f40` | worktree-diff:9094184775d0 | 3 | 2 | 2026-12-21T22:21:54+08:00 |
| [TASK-008](tasks/TASK-008/TASK.md) | COMPLETED | `25b003b711` | worktree-diff:3ec7a15b3ccd | 4 | 3 | 2026-12-21T23:27:10+08:00 |
| [TASK-009](tasks/TASK-009/TASK.md) | COMPLETED | `ef91502d95` | worktree-diff:0c7aababb057 | 4 | 3 | 2026-12-22T00:23:49+08:00 |
| [TASK-010](tasks/TASK-010/TASK.md) | ABANDONED | `240188bf34` | worktree-diff:1c996e822a13 | 4 | 3 | 2026-12-22T19:41:41+08:00 |
| [TASK-011](tasks/TASK-011/TASK.md) | COMPLETED | `ebc9725a15` | worktree-diff:97ec5b4d2fac | 3 | 2 | 2026-12-22T22:12:53+08:00 |
| [TASK-012](tasks/TASK-012/TASK.md) | COMPLETED | `646b667e2b` | worktree-diff:8357ea69a336 | 4 | 3 | 2026-12-22T23:48:36+08:00 |
| [TASK-013](tasks/TASK-013/TASK.md) | COMPLETED | `a22f68a7ae` | worktree-diff:d1c2169ad23f | 3 | 2 | 2026-12-23T01:02:27+08:00 |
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
