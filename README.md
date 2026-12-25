# IsaacLab-GR00T

Workspace (super-repo) for training, evaluating, and orchestrating VLA models
(GR00T N1.x / starVLA) on the OpenArm robot in IsaacLab — as pinned engine repos
driven by role-based agents. Locations are defined in [workspace.yaml](workspace.yaml)
(the single source of truth; scripts resolve paths through it — never hardcode).

## Layout — three planes

- [agents/](agents/) — **control plane**: every action launches from an agent here.
  See [agents/README.md](agents/README.md) for the agent model and the full table.
  Holds role agents and [agents/shared/](agents/shared/) (method kit, shared facts
  and shared tools). Workspace-level documentation lives in [docs/agents/](docs/agents/).
- [engines/](engines/) — **execution plane**: the heavy repos (gitlinks), grouped by
  domain: [vla/](engines/vla/) (`Isaac-GR00T`, `Isaac-GR00T_n1d7`, `starVLA`),
  [vlm/](engines/vlm/) (`Isaac-GR00T-VLM`), [sim/](engines/sim/) (`IsaacLab`),
  [robot/](engines/robot/) (`openarm_ros2`, `openarm_teleop`).
- `datasets/`, `artifacts/` — **data plane**: shared assets across backends.

## Quickstart — one entry point per agent

| Agent | Launch |
|---|---|
| [agentbot](agents/agentbot/) (orchestrator) | `cd agents/agentbot && uv run python -m agentbot.stack up` |
| [vla-trainbot](agents/vla-trainbot/) | `python agents/vla-trainbot/trainbot.py run` |
| [evalbot](agents/evalbot/) | `python agents/evalbot/harness/run_eval.py` |
| [marvin-agentbot](agents/marvin-agentbot/) (HDMI insert/unplug, Isaac Lab 3.1) | `bash agents/marvin-agentbot/hdmi_env/view.sh` |
| [vlm-trainbot](agents/vlm-trainbot/) | see its [runbook](agents/vlm-trainbot/README.md) |
| [rosbot](agents/rosbot/) / [teleopbot](agents/teleopbot/) | see their runbooks |

> **TODO before any real-robot HDMI test:** finish the [Real-to-Sim calibration](agents/marvin-agentbot/README.md#實機測試前必做real-to-sim-校正)
> (plug force curve, grip slip, GF220 markers, arm and cameras). The simulation still uses assumed values for these.

Each agent directory has a `README.md` (runbook), `charter.md` (role), and
`config.yaml`; runtime outputs land in its `var/` (gitignored).

## Shared storage conventions

All bulk data lives under two roots; nothing large lives anywhere else in the tree.

```
datasets/  -> /data/Datasets/IsaacLab-GR00T            (SATA SSD)
  <dataset_name>/                    # LeRobot / hdf5 / jsonl datasets
  engines/<engine>/                  # data an engine expects inside its own repo
artifacts/ -> /data/Datasets/IsaacLab-GR00T-artifacts  (same SATA SSD)
  checkpoints/<family>/<run_name>/   # gr00t | starvla | fluxvla | opendm | ...
  outputs/                           # exported results
  runs/<agent>/<run>/                # bulk run outputs of an agent (videos, hdf5, episodes)
  engines/<engine>/{output,logs}/    # outputs an engine writes inside its own repo
```

- `datasets/` and `artifacts/` are symlinks to the data disks; resolve them through
  `workspace.yaml` (`datasets`, `artifacts`, `runs`, `engine_data`, `engine_artifacts`).
- `agents/<agent>/var/` holds small run state only (logs, markers, small reports). Bulk outputs go to
  `artifacts/runs/<agent>/`. Older bulk folders under `var/` were moved there and are symlinks now, so
  recorded paths (registry evidence, reports) still resolve.
- Engine repos are not edited: a data folder an engine hardcodes (e.g. `engines/sim/IsaacLab/output`) is a
  symlink into `datasets/engines/` or `artifacts/engines/`.
- A dataset or checkpoint in active use may be copied to the NVMe for speed; the copy on the data disk stays
  the reference. Deployed checkpoints and finished datasets are also archived to the OneDrive folder
  `[Humanoid Robot] Artifacts and Datasets/{Artifacts,Datasets}` (rclone remote; credentials stay local).
- `/data/Artifacts` (2.5" HDD) has bad sectors (SMART long test failed 2026-12-21): never keep the only copy
  of anything there.

Override the roots with `VLA_DATASETS_ROOT` and `VLA_CHECKPOINTS_ROOT`.
