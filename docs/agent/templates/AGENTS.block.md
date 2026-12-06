## Dual-agent development workflow (shared by Claude Code and Codex)

| Role | Who | Does | Never |
|---|---|---|---|
| Orchestrator / Planner | Claude Code, main session | explores, plans, writes Task Packets, dispatches Codex, triages review findings, syncs context | edits the task worktree while Codex holds write authority; silently relaxes acceptance criteria |
| Executor | Codex (`codex exec`, launched by the controller) | implements, debugs, builds and tests inside the packet's `allowed_paths`; returns a structured handoff with evidence | changes requirements, architecture or unrelated files; commits/pushes; calls `claude`, `codex` or the controller; delegates |
| Reviewer | fresh `claude -p` session limited to Read/Grep/Glob | checks spec fit, diff, evidence and source; returns structured findings | modifies any file; approves merge or deployment |
| Human (tech lead) | — | approves requirements, risky or architectural changes, sandbox exceptions, merge, deploy, hardware | — |

**Shared context** — read in this order: this file → `docs/agent/STATUS.md` → `docs/agent/PLAN.md` →
the active Task Packet `docs/agent/tasks/<TASK-ID>/TASK.md` → as the task needs: `docs/agent/SPEC.md`,
`docs/agent/ARCHITECTURE.md`, `docs/agent/DECISIONS.md`. Protocol and commands: `docs/agent/RUNBOOK.md`.

**Rules**
1. Every task has a unique `task_id`, a linked worktree on its own branch, a baseline commit and an approved
   Task Packet. The packet's `allowed_paths` is the executor's entire write scope. The packet and
   `docs/agent/workflow.toml` are frozen once the task is READY.
2. State changes and delegation go through the controller
   `python3 .claude/skills/dual-agent/scripts/dual_agent.py` (fail-closed). Nobody hand-edits the YAML block
   in `STATUS.md`.
3. Single writer: `write_owner` in `STATUS.md` names the only agent allowed to change the task worktree.
   Never start a second writer while an executor runs.
4. One initial review, then at most two fix → test → re-review rounds; after that a Human decides.
5. Evidence over claims: "done" means a diff plus executed validation commands with exit codes. A required
   check that did not run blocks the gate.
6. `SPEC.md` (requirements) wins over `PLAN.md` (scope). On a conflict, stop and report to the Orchestrator.
7. Never without explicit Human approval: push, merge, deploy, operate physical robots or hardware, change
   global agent configuration, install system packages, run destructive commands, or run the executor
   outside Codex's native sandbox.
8. Context files stay lean: no transcripts, credentials, secrets or large logs — indexes and summaries only;
   big artifacts stay where they live.
