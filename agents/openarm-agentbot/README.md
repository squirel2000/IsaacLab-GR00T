# openarm-agentbot: how to run it

OpenArm + LinkerHand O6 Pour-Water skill system in Isaac Lab: an execution graph of skills and VLA segments, a versioned
skill registry, deployable verifiers (perception + proprioception only) and recovery skills. The Python package is
`openarm_agent`; its code map and the call-chain diagram of a deployed episode are in
[`openarm_agent/README.md`](openarm_agent/README.md#call-chain-of-a-deployed-episode). Overview, current status,
results and roadmap: [`docs/README.md`](docs/README.md). How to build and change the skill library (architecture,
procedures, checks): [`docs/SKILL_LIBRARY_RUNBOOK.md`](docs/SKILL_LIBRARY_RUNBOOK.md). This file covers running it.

## Prerequisites

One machine with an NVIDIA RTX GPU (Isaac Sim needs RT cores) and a desktop session: Isaac Sim runs with its GUI
(`--headless` is refused).

| Item | Default location | Override |
|---|---|---|
| Repository root (holds `engines/`, `artifacts/`, `workspace.yaml`) | two levels above this folder | `WORKSPACE` |
| Isaac Lab checkout (the episode runs from here; `local_models/*.usd`) | `$WORKSPACE/engines/sim/IsaacLab` | `ISAACLAB_DIR` |
| Isaac Python | `~/miniforge3/envs/env_isaaclab/bin/python` | `ISAAC_PY` |
| Frozen snapshot: `gr00t_script_a9d39203/`, `evalbot_harness/`, `pydeps/`, `venv-sam3/` | `~/Gits/openarm_agent_snapshot` | `OPENARM_SNAPSHOT` |
| SAM3 server venv (setup in [`openarm_agent/README.md`](openarm_agent/README.md#sam3-server)) | `$OPENARM_SNAPSHOT/venv-sam3` | `SAM3_PY` |
| SAM3 weights | `~/.cache/huggingface/hub/models--facebook--sam3/snapshots/*/sam3.pt` | `SAM3_CHECKPOINT_PATH` |
| FluxVLA env and code | `~/miniforge3/envs/fluxvla`, `$WORKSPACE/engines/vla/FluxVLA`, `$WORKSPACE/engines/vla/fluxvla_openarm` | `FLUXVLA_PY` |
| FluxVLA GR00T N1.7 checkpoint (150k, bf16) | `$WORKSPACE/artifacts/checkpoints/fluxvla/gr00t_n17/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925/` | `VLA_CKPT` |

`assets/` (in git) holds the files the admitted registry pins by md5 — the perception calibration
`cal_sim640.json` and the residual-RL grasp checkpoint `rrl_r2_perceived_model_99.pt` — and the robot URDF used by
the offline graph-edit gate. `--registry_strict` stops a run whose files differ from the admitted ones. `var/` (not in
git) only receives run outputs. `config.yaml` lists paths for reference; the scripts do not read it.

GPU memory during a deployed run: Isaac Sim about 7 GB, FluxVLA about 10 GB, SAM3 about 4.4 GB at its peak (21.3 GB
measured for the whole chain). Check the free memory with `nvidia-smi` before starting, including other users'
processes on the same GPU.

## Launch a deployed run

From this folder (`agents/openarm-agentbot`); the scripts themselves work from any directory:

```bash
tools/servers.sh vla                       # starts FluxVLA on :3333, prints "fluxvla pid N"; wait until the port is open
cp tools/arms_v3_deploy.txt /tmp/arms.txt  # one arm per line: NAME SEEDS ARGS... ; edit NAME / SEEDS
R=var/runs/my_run tools/chain_local.sh /tmp/arms.txt
kill N                                     # stop FluxVLA when the chain is done
```

The program is `python -m openarm_agent run`; `tools/chain_local.sh` is the wrapper that runs it the way the registry
admitted it. For each arm line it runs `python -m openarm_agent run` from the Isaac Lab folder, with the snapshot
environment variables and display, the common deploy flags (domain randomization, live perception with the
`assets/` calibration, deploy verifiers, the `assets/` residual grasp, measured place, the registry as recovery
library) and then the arm's own arguments. Around the arms it takes a lock, refuses to start while another
Pour-Water sim or SAM3 server runs, starts and stops the SAM3 server, and checks every episode line and video.
`$AGENT` and `$R` inside an arms file are expanded. The deployed arm (`tools/arms_v3_deploy.txt`) runs
`registry/graph_pour_water_v3.json` against `pipeline.pour_water.v3` with `--registry_strict`;
`registry/DEPLOYED.json` records which graph is deployed and why.

To run `python -m openarm_agent run` by hand (one seed while debugging, other flags):
`PRINT=1 tools/chain_local.sh /tmp/arms.txt` prints the exact command of each arm (folder, environment, flags) without
starting anything; start SAM3 with `tools/servers.sh sam3` and run that command. Every run writes the flags it used to
`<run_dir>/run_meta.json`; `python -m openarm_agent run --help` lists all options.

An arms line whose third word is `collect` runs `python -m openarm_agent collect` instead (skill-based data
collection, no VLA; see [`docs/COLLECT.md`](docs/COLLECT.md) and `tools/arms_collect.txt`).

Running from a second git worktree: its `engines/` submodules may be empty; set `WORKSPACE` and `ISAACLAB_DIR` to a
checkout that has them.

## Outputs and exit codes

Under `$R` (default `var/runs/chain`):

| File | Content |
|---|---|
| `<arm>/episodes.jsonl` | one line per seed: `success`, `reason`, `mug_placed`, `llm_calls`, `tokens`, `wall_s`; `checks` holds the graph trace, pour-gate and recovery results |
| `<arm>/videos/<seed>.mp4` | the episode recording |
| `<arm>/run_meta.json` | all run flags, registry check and graph check results |
| `<arm>.out`, `sam3.log` | runner and SAM3 server logs |
| `<arm>.signals.jsonl` | per-step VLA stop signals (`--vla_signal_log`, set by the deployed arm) |
| `chain.log`, `HEARTBEAT` | start / end of the chain and of each arm |
| `reg_<arm>.json` | the registry copy used as recovery library |

`chain_local.sh` exit codes: 91 another chain holds the lock in `$R`; 92 a Pour-Water sim or SAM3 server is already
running; 95 `<arm>/episodes.jsonl` already exists (never overwritten); 96 FluxVLA not reachable on `$VLA_HOST:3333`; 97
SAM3 server did not come up (see `sam3.log`); 94 an episode line or video is missing; any other code is the runner's.

## Checks without the simulator

```bash
cd agents/openarm-agentbot   # from the repository root
export OPENARM_GR00T_SCRIPT_ROOT=~/Gits/openarm_agent_snapshot/gr00t_script_a9d39203
export OPENARM_EVALBOT_HARNESS=~/Gits/openarm_agent_snapshot/evalbot_harness
~/miniforge3/envs/env_isaaclab/bin/python -m pytest -q -p no:cacheprovider openarm_agent/tests   # ~10 s
~/miniforge3/envs/env_isaaclab/bin/python -m openarm_agent offline-check                        # M5 acceptance, CPU
PYTHONPATH=. ~/miniforge3/envs/env_isaaclab/bin/python -m openarm_agent skill-lint             # registry, cards, leaks, seeds, API doc
```

All three are self-contained: the recorded runs they replay are under `openarm_agent/tests/fixtures/replay/`. After
rebuilding the SAM3 venv, run `tools/servers.sh sam3` and `tools/sam3_parity.py` before any simulation; the parity
check needs recorded perception calls (`var/runs/**/debug_perception`) from a machine that ran live perception.

## Traps when running

- A Python exception would hang in `simulation_app.close()`; the runner prints the traceback and calls `os._exit(1)`.
- Started with `setsid -f`, the PID `pgrep` sees at first is a short-lived wrapper: wait on the `chain_local.sh` PID.
- `sam3_up` changes the working directory, so arms files must use absolute paths (or `$AGENT` / `$R`).
- Tests and runs need the snapshot variables `OPENARM_GR00T_SCRIPT_ROOT` and `OPENARM_EVALBOT_HARNESS` (and the
  snapshot's `pydeps` on `PYTHONPATH` for the simulator); see `config.yaml`. Without `OPENARM_EVALBOT_HARNESS`,
  4 tests in `test_vla.py` fail.
- Decide whether the GPU is free with `nvidia-smi --query-compute-apps`, never by process names: `pgrep -f` matched an
  old shell whose command line contained the same words, and `pkill -f` can kill the calling shell itself.
- Before any disk cleanup, list the artifact paths in `registry/registry.json` and `DEPLOYED.json` and keep them
  (the deployed VLA checkpoint was lost on 2026-12-04 this way).
