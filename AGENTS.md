# AGENTS.md — IsaacLab-GR00T workspace

Shared instructions for every coding agent (Claude Code, Codex) in this super-repo. This file is the single
source of truth: `CLAUDE.md` imports it, Codex loads it natively, and there is no separate `CODEX.md`.

## Project at a glance
- Workspace for training, evaluating and orchestrating VLA models (GR00T N1.x, starVLA, RLDX-1, DM0.5) on
  the OpenArm robot in IsaacLab. Overview: `README.md`; details: `docs/agent/ARCHITECTURE.md`.
- Three planes:
  - `agents/` — control plane. Role agents such as agentbot, vla-trainbot and evalbot: **robot/pipeline
    agents, not coding agents**. Each has `README.md` (runbook), `charter.md` (role), `config.yaml` and a
    gitignored `var/`.
  - `engines/` — execution plane: pinned engine repos.
  - `datasets/`, `artifacts/` — data plane, gitignored.
- `workspace.yaml` is the single source of truth for paths (`paths.env` mirrors it for bash). Resolve paths
  through it; never hardcode.
- Feature specs live in `openspec/changes/<change>/` (proposal, design, tasks, specs). `docs/agent/SPEC.md`
  indexes them.

## Boundaries
- `engines/*` and `agents/agentbot` are separate repositories (gitlinks without `.gitmodules`). Do not change
  them, or their pinned commits, unless the Task Packet names them. Inside them, their own
  `AGENTS.md`/`CLAUDE.md` apply.
- Storage: bulk data goes only under `datasets/` (training/eval data) or `artifacts/` (checkpoints,
  outputs, `runs/<agent>/`), both symlinks to the data disks; see README "Shared storage conventions".
  `agents/*/var/` is for small run state; never create a new large data folder inside an agent or engine.
- Never commit datasets, checkpoints, `agents/*/var/`, local `config.yaml` files (may hold LAN credentials),
  `cookies.txt` or certificates/keys.
- RLDX-1 weights are non-commercial only (`agents/rldx-trainbot/charter.md`).
- Human-approved stages only: the physical OpenArm robot, ROS2 controllers/teleop on hardware, Pegasus 2×H100
  jobs, training runs, long benchmarks.

## Build and test
Python tests use stdlib `unittest`. Run them in the project conda env `env_isaaclab` (Python 3.11), from the
repository root:

| Scope | Command | Baseline at `53e9bb6` (2026-12-06) |
|---|---|---|
| vla-trainbot | `conda run -n env_isaaclab python -m unittest discover -s agents/vla-trainbot/tests` | 65 OK — needs `agents/vla-trainbot/var/logs/` to exist and `paramiko` (installed) |
| dm05-trainbot | `conda run -n env_isaaclab python -m unittest discover -s agents/dm05-trainbot/tests` | 3 OK |
| evalbot | `conda run -n env_isaaclab python -m unittest discover -s agents/evalbot/tests` | 13 run, **4 errors, pre-existing** (camera/prompt count mismatch in `test_dm05_client_adapter`) |
| dual-agent controller | `python3 -m unittest discover -s .claude/skills/dual-agent/scripts/tests` | stdlib only |

There is no CI in this repository; the commands above are the validation baseline.

<!-- dual-agent:agents-block:begin -->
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
4. One initial review, then at most three fix → test → re-review rounds (`max_fix_rounds`); after that a Human
   decides. Fix rounds carry the accepted review findings plus the Orchestrator's own findings (`triage --add`).
5. Evidence over claims: "done" means a diff plus executed validation commands with exit codes. A required
   check that did not run blocks the gate.
6. `SPEC.md` (requirements) wins over `PLAN.md` (scope). On a conflict, stop and report to the Orchestrator.
7. Never without explicit Human approval: push, merge, deploy, operate physical robots or hardware, change
   global agent configuration, install system packages, run destructive commands, or run the executor
   outside Codex's native sandbox.
8. Context files stay lean: no transcripts, credentials, secrets or large logs — indexes and summaries only;
   big artifacts stay where they live.
<!-- dual-agent:agents-block:end -->
