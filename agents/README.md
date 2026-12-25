# agents/ — the control plane (one agent per role)

Every action in this workspace is launched by an agent in this directory. An agent is a
role: a `README.md` (runbook), a `charter.md` (mission and boundaries), a `config.yaml`
(machine-readable settings), an optional `harness/` (the code it executes), and a `var/`
(runtime outputs, gitignored). Heavy repos are **engines** (`../engines/`, shared by
multiple agents) — agents reference them through the root [`workspace.yaml`](../workspace.yaml)
keys, never hardcoded paths.

### Robot skills — one agent per robot, built with the Agentic Skill to Policy flow

| Agent | Role | Shape |
|---|---|---|
| [`openarm-agentbot/`](openarm-agentbot/) | OpenArm: pour-water and packing skills (Isaac Lab / Newton) | skill package + registry |
| [`marvin-agentbot/`](marvin-agentbot/) | Tianji Marvin Pro M6: HDMI insert and unplug (Isaac Lab 3.1); environment ready, skill not started. **Real-to-Sim calibration is required before real-robot tests** | environment + task card |
| [`tactilebot/`](tactilebot/) | HDMI insertion skill v5.1 with visuotactile fingers (UniVTAC / Isaac Sim 5.1) | skill package + registry |

### Orchestration and robot operation

| Agent | Role | Shape |
|---|---|---|
| [`agentbot/`](agentbot/) | **Orchestrator** — Brain→Skill→VLA execution; wakes/monitors the whole sim/real stack via `python -m agentbot.stack` | executable package (own repo) |
| [`rosbot/`](rosbot/) | OpenArm ROS2 bring-up (sim / RViz / controllers) | charter + runbook |
| [`teleopbot/`](teleopbot/) | Teleoperation + demonstration data collection | charter + runbook |

### Model training

| Agent | Role | Shape |
|---|---|---|
| [`vla-trainbot/`](vla-trainbot/) | VLA model training (GR00T N1.x / starVLA) — automated H100 train→eval→deploy | charter + harness |
| [`vlm-trainbot/`](vlm-trainbot/) | VLM training (Cosmos-R2 VQA LoRA → merge → swap) | charter + runbook |
| [`rldx-trainbot/`](rldx-trainbot/) | Research evaluation of RLWRLD RLDX-1 vs the GR00T N1.7 baseline (**non-commercial weights** — see its charter) | charter + harness |
| [`dm05-trainbot/`](dm05-trainbot/) | Research evaluation of Dexmal DM0.5 vs the GR00T N1.7 baseline on pour-water | charter + harness |

### Evaluation

| Agent | Role | Shape |
|---|---|---|
| [`evalbot/`](evalbot/) | Post-training closed-loop evaluation in IsaacLab | charter + harness |
| [`robodojo-evalbot/`](robodojo-evalbot/) | RoboDojo/XPolicyLab evaluation of existing GR00T-N1.7 / OpenDM checkpoints on RoboDojo's own benchmark | charter + harness |

## Shared resources

Reusable methods, facts and tools live in [`shared/`](shared/). Workspace-level
documentation lives in [`docs/agents/`](../docs/agents/).

## Upgrade paths (per agent, when needed)

1. **agentbot-managed service** — turn an agent into a process the orchestrator wakes and
   monitors (like the stack supervisor manages the VLM/GR00T/sim services); events go on
   the redis bus, status shows on the dashboard. No LLM involved.
2. **Claude Code subagent** — drop a definition in `.claude/agents/<name>.md` (system
   prompt ≈ the charter) so an LLM operator can be dispatched to drive the harness.

The charters are written to double as the spec for both forms.
