# ARCHITECTURE — modules, interfaces, data flow, environment

Owner: Claude. Update after an accepted architectural change. Sources: `README.md`, `agents/README.md`,
`workspace.yaml`, `docs/agents/` (HTML reports and diagrams).

## Planes
| Plane | Location | Contents |
|---|---|---|
| Control | `agents/` | One agent per role; shared non-agent material (skillkit method kit and Skill Studio, commons facts, cross-agent tools) lives in `agents/shared/`. `agentbot` is the stack orchestrator (Brain→Skill→VLA; separate repo, gitlink). The others are charter + harness or runbook: `vla-trainbot` (H100 train→eval→deploy pipeline), `vlm-trainbot`, `rldx-trainbot`, `dm05-trainbot`, `evalbot` (closed-loop IsaacLab eval), `rosbot`, `teleopbot`. Shared utilities: `agents/shared/tools/` (`workspace_paths.py`, `common/pegasus.py` transport, `common/h100.py`). |
| Execution | `engines/` | Pinned gitlinks (no `.gitmodules`), listed below |
| Data | `datasets/`, `artifacts/checkpoints/{gr00t,starvla,dm05}/` | LeRobot v2 datasets and fine-tuned checkpoints; gitignored except READMEs. Roots can be overridden with `VLA_DATASETS_ROOT`, `VLA_CHECKPOINTS_ROOT`. |

Engines pinned at `53e9bb6`:

| Path | Commit |
|---|---|
| `engines/vla/Isaac-GR00T` | `6fb9e138` |
| `engines/vla/Isaac-GR00T_n1d7` | `7e2ccf63` |
| `engines/vla/RLDX-1` | `cf67c31f` |
| `engines/vla/starVLA` | `22f82bae` |
| `engines/vla/opendm` | `1890b1dd` |
| `engines/vla/vla_control` | `ff5531ad` |
| `engines/vlm/Isaac-GR00T-VLM` | `5f63b90b` |
| `engines/vlm/ProcVLM` | `377523a3` |
| `engines/sim/IsaacLab` | `809ddb97` |
| `engines/robot/openarm_ros2` | `636c2594` |
| `engines/robot/openarm_teleop` | `c15a2121` |
| `engines/robot/gallop_teleop` | `f0899bd9` |
| `agents/agentbot` (control-plane repo) | `b85cf6cb` |

## Interfaces and data flow (summary)
- Path resolution: scripts walk up to the `workspace.yaml` root marker and read flat `key: path` lines
  (`agents/shared/tools/workspace_paths.py`, `paths.env`).
- Training: agents drive Pegasus 2×H100 through `agents/shared/tools/common/pegasus.py` (Jupyter HTTP and WebSocket
  transport). Checkpoints come back under `artifacts/checkpoints/<backend>/<run>/`.
- Evaluation: `agents/evalbot/harness/run_eval.py` runs closed-loop IsaacLab tasks against policy servers
  (GR00T server; RLDX-1 over ZeroMQ + msgpack through an adapter).
- Detailed diagrams: `docs/agents/pipeline/`, `docs/agents/agentbot/`, `docs/agents/vla-hardware/`.

## Runtime environment
- Host verified 2026-12-06: Linux 6.17, system Python 3.12.3, git 2.43, conda (miniforge).
- Project env: conda `env_isaaclab` (Python 3.11.16), used for the agents' unit tests. `env_cosmos3` also
  exists (purpose TBD).
- TBD: GPU and driver versions, and IsaacSim/IsaacLab versions in `env_isaaclab` — record them when a task
  depends on them.

## Development workflow (coding agents)
- Shared context: `AGENTS.md` (rules), `CLAUDE.md` (imports AGENTS.md), `docs/agent/*`.
- Controller: `.claude/skills/dual-agent/scripts/dual_agent.py`. Fail-closed state machine over `STATUS.md`;
  launches Codex (`codex exec`, codex-cli 0.172.0) and the reviewer (`claude -p`, Claude Code 2.1.285); writes
  evidence to `docs/agent/tasks/<ID>/`, with raw logs in `docs/agent/var/` (gitignored).
- Executor confinement on this host: `landlock` mode (DECISIONS D-003, D-010; RUNBOOK §5). Landlock limits
  writes and TCP ports, seccomp limits socket types and protocols, and Codex gets a private per-task home
  under `~/.local/state/dual-agent/`, wiped before every run. Before running git on a task worktree, the
  controller refuses nested repositories (D-011). Task worktrees are linked worktrees, by default in
  `../IsaacLab-GR00T.worktrees/<ID>`, on branch `task/<id>`. Humans inspect results with
  `dual_agent.py diff <ID>`.
- Prompts and schemas: `docs/agent/prompts/`, `docs/agent/schemas/`. Settings: `docs/agent/workflow.toml`.
- Claude entry points: the `dual-agent` skill (`.claude/skills/dual-agent/SKILL.md`) and the fallback
  reviewer subagent (`.claude/agents/dual-agent-reviewer.md`).
