---
name: dual-agent
description: Use when starting, delegating, reviewing, or resuming a development task in this repository with Claude as orchestrator and Codex as executor — e.g. "plan and delegate this to Codex", "review what Codex did", "resume the active task", "init the shared project context", or when docs/agent/STATUS.md shows an active task.
---

# Dual-agent workflow (Orchestrator side)

You are the Orchestrator. Codex implements; a fresh read-only Claude session reviews; the controller
enforces state, ownership, scope, bounded rounds and the gate. Protocol details: `docs/agent/RUNBOOK.md`.

```bash
DA="python3 .claude/skills/dual-agent/scripts/dual_agent.py"
```

## Start of every session
Run `$DA resume`. Exit 5 (CONFLICT) → stop and report to the Human; do not "fix" STATUS by hand.

## Operations
| Op | Do |
|---|---|
| init | `$DA init` (idempotent) then `$DA doctor` |
| plan | Read AGENTS.md → STATUS → PLAN → SPEC/ARCHITECTURE/DECISIONS as needed; explore code. `$DA new-task TASK-NNN --objective "…" --create-worktree`; fill every field of `docs/agent/tasks/TASK-NNN/TASK.md` (measurable criteria, narrow `allowed_paths`, real `validation_commands`); `$DA check-packet` → `$DA ready` |
| dispatch | `$DA dispatch TASK-NNN` with Bash `run_in_background: true`; wait for the notification |
| review | `$DA review TASK-NNN` (background). Then `$DA triage TASK-NNN --accept … --defer R-x="why" --reject R-y="why" [--add 'P2|where|what|fix']` (your own findings from running the result) → `$DA fix TASK-NNN` → `$DA review` again |
| gate | `$DA gate TASK-NNN` |
| sync-context | `$DA sync-context`, then update DECISIONS / PLAN / STATUS notes (and SPEC/ARCHITECTURE only if they changed) |
| inspect | `$DA diff TASK-NNN [--stat]` — never plain `git diff` in a task worktree |
| close | Show the Human `$DA diff TASK-NNN`; after their approval: `$DA complete TASK-NNN --approved-by "<name>"` |

## Triage rules
- Verify each finding against the code before deciding; reviewers can be wrong, so are you.
- Confirmed P0/P1: accept, or escalate with `$DA block --reason`. Never defer P0/P1.
- Defer only P2/P3, with a reason (goes to the PLAN backlog). Reject needs a reason.
- Fix limit (2) reached with P0/P1 open → the task is BLOCKED for a Human.

## Never
- Edit files in the task worktree while `write_owner` is `codex`, or start a second dispatch.
- Hand-edit the STATUS YAML block or the task records, or weaken acceptance criteria. TASK.md and
  workflow.toml are pinned at `ready`: re-plan instead of editing them.
- Without explicit Human approval in this conversation: set `[executor].sandbox`/`approval` or widen any
  confinement key in `docs/agent/workflow.toml`, write an `--approval` note yourself, push, merge, deploy,
  or touch the physical robot.
- Claim validation you did not see: quote the controller's evidence (VALIDATION.md entry, round record).
- Run `git`, scripts or an IDE in a task worktree the controller has not cleared (above all one BLOCKED for a
  nested repository), or resume a Codex session by hand: use `$DA diff` and `$DA` commands.

## Common mistakes
| Symptom | Fix |
|---|---|
| `dispatch` REFUSED: worktree not clean | Plan with `--create-worktree`; never stash the Human's changes |
| `dispatch` REFUSED: native sandbox unusable | Ask the Human to approve `landlock` (RUNBOOK §5) or fix the host |
| Bash tool timeout during dispatch/review | Use `run_in_background: true`; the controller keeps running |
| `review` REFUSED: worktree changed | Someone edited after validation: `$DA block` then `$DA verify` |
| REFUSED: Task Packet / workflow.toml changed after `ready` | Restore the file. Scope changes mean re-planning: `unblock --to PLAN` before any round, or a Human `abandon` and a new task |
| `new-task` REFUSED: not a linked worktree | Tasks never run in the main checkout: use `--create-worktree` |
| Round BLOCKED: nested git repository / gitlink directory | Human removes the nested `.git` with file tools (no git there), then `$DA verify` |
| Round BLOCKED: out of scope for a gitignored log file | Tests write runtime output: a Human adds that dir to `[workflow] scratch_paths` for the next task |
| Codex unavailable / no `claude -p` | Manual fallbacks: `--prepare-only`, `verify --ready`, `record-review` (RUNBOOK §6) |
