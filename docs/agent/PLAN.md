# PLAN — active tasks and approved scope

Owner: Claude (Orchestrator). Each task's full scope lives in its Task Packet
`docs/agent/tasks/<TASK-ID>/TASK.md`. The controller maintains the task index and the backlog of deferred
review findings between the markers below. Narrative planning goes outside the markers.

## Tasks
<!-- dual-agent:tasks:begin -->
<!-- dual-agent:tasks:end -->

## Backlog (deferred review findings and follow-ups)
<!-- dual-agent:backlog:begin -->
<!-- dual-agent:backlog:end -->

## Follow-ups outside the task flow
- [x] Human: decide the executor sandbox for this host. Decided 2026-12-06: `landlock` (DECISIONS D-003).
- [ ] Human: commit the workflow files (`AGENTS.md`, `CLAUDE.md`, `.claude/skills/`, `.claude/agents/`,
      `docs/agent/`, `.gitignore`) so that task worktrees and other clones carry them.
- [ ] Pre-existing: 4 evalbot unit-test errors at `53e9bb6` (camera/prompt count mismatch in
      `agents/evalbot/tests/test_dm05_client_adapter.py`). Candidate first task for the workflow.
- [ ] Pre-existing: vla-trainbot tests assume `agents/vla-trainbot/var/logs/` exists (created locally on
      2026-12-06). Until the tests create it, task packets run
      `mkdir -p agents/vla-trainbot/var/logs && conda run -n env_isaaclab python -m unittest discover -s agents/vla-trainbot/tests`.
- [ ] Human: before committing, re-stage the workflow files. The index holds copies from before the D-011 fixes
  (e.g. `dual_agent.py` sha256 `e4c8e895…`).
- [ ] Optional: a controller-side HTTPS proxy so that the executor can run with UDP blocked too (DECISIONS D-010).
