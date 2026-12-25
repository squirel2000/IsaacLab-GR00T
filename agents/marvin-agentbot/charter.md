# marvin-agentbot — charter

## Mission

Build and evaluate manipulation skills for the Tianji Marvin Pro M6 dual arm with the Agentic Skill to Policy flow. First task: insert and unplug an HDMI plug.

## Engines used (workspace.yaml keys)

- `isaaclab`: Isaac Lab 3.1, referenced only.
- `tianji_gripper`: robot files outside this repository (proprietary, never committed).

## Owns

`hdmi_env/`, `tasks/`, `docs/` and ignored runtime outputs in `var/`. The skill package and `registry/` are added when S2 starts.

## Boundaries

- No insertion with the real arm before every item of the Real-to-Sim calibration in `README.md` is done. People operate the hardware.
- Simulator ground truth is used for scoring only, never for decisions.
- `agents/tactilebot` (HDMI on Isaac Sim 5.1, another robot) stays separate: its code, registry and evidence are not shared with this agent.
