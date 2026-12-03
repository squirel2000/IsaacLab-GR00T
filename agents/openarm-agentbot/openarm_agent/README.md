# openarm_agent — Pour-Water skill system on OpenArm + O6

## Entry point

One command line for everything: `python -m openarm_agent <command> [args...]` (put `agents/openarm-agentbot` on `PYTHONPATH`).
Simulator commands start Isaac Sim (GUI only, no `--headless`) and must be run with the Isaac Python from `engines/sim/IsaacLab`.

| Command | Runs | Use |
|---|---|---|
| `run` | `runtime/runner.py` | Pour-Water episodes: skills, VLA segments, execution graph, registry checks. Deployed runs go through `tools/chain_local.sh`, which adds the common flags |
| `bench-grasp` | `bench/grasp_bench.py` | grasp robustness benchmark, SOP step ④ (seeds 7000–7029 × 0 / 3 / 10 mm pose error, then a 6-DoF shake test) |
| `train-rrl` / `bench-rrl` | `rl_grasp/train.py` / `rl_grasp/bench_residual.py` | residual RL grasp: train, benchmark (no checkpoint = R0 base skill) |
| `calibrate` | `diag/m1_3_calib.py` | verifier threshold calibration from recorded runs (ground truth read offline only) |
| `build-registry` / `build-graphs` | `tools/build_registry.py` / `tools/build_graphs.py` | rebuild `registry/registry.json`; write and check the execution graphs |
| `propose` / `offline-check` | `tools/live_propose.py` / `tools/offline_check.py` | M5: LLM graph-edit proposal through the gate; CPU acceptance check |

## Call chain of a deployed episode

```
tools/chain_local.sh <arms file>
  └─ python -m openarm_agent run …            runtime/runner.py
       ├─ runtime/sim_backend → runtime/robo_api      Isaac Lab env + robot API
       ├─ registry/skill_registry                     registry.json, strict run check
       ├─ graph/exec_graph.run(graph_handlers)        registry/graph_pour_water_v3.json, node by node
       │    ├─ robo_api.run_skills                    skills (Pink IK)
       │    ├─ vla/client + vla/stops                 VLA pick / place and its stop rules
       │    ├─ perception/live → perception/pose      ZED 2i stereo + SAM3 poses
       │    └─ verify/deploy_verifiers                G1 holding, G3 upright, G5 placed
       └─ on failure: recovery/library → recovery/repair (LLM, L3)
```

## Packages

| Package | Contents |
|---|---|
| `runtime/` | `runner` (entry), `robo_api`, `sim_backend`, `action_coord`, `reset_pose`, `run_log` |
| `graph/` | `exec_graph` (M3); `edit/`: `digest` → `propose` (LLM) → `gate` (`ops` typed edits + `kinematics` offline Pink IK) (M5) |
| `registry/` | `skill_registry` (M2): versions, admission evidence, couplings, `impact`, `bom_check` |
| `verify/` | `deploy_verifiers` (G1 / G3 / G5), `grasp_verify`, `calibration` |
| `vla/` | `client` (FluxVLA GR00T N1.7), `stops` (per-step stop rules) |
| `perception/` | `pose` (SAM3 + depth), `live` (in-episode), `zed2i` (camera model), `sam3_server` (HTTP :8114, own venv) |
| `recovery/` | `library` (failure type → recovery skill, 0 token), `repair` (L3 LLM), `r3_fixes` |
| `llm/` | `agent_runner` (Claude / Codex CLI cell loop), `prompts/p34_repair.md` |
| `rl_grasp/` | residual RL grasp: env, rewards, PPO config, train, benchmark, deploy |
| `bench/` | `grasp_bench` |
| `diag/` | opt-in diagnosis (`diagnostics`, `analyze`, `sam3_sweep`, `report`, `r3f_report`) and calibration; never fed back to the controller |
| `tests/` | offline tests with a fake backend |

SAM3 server environment (once; `tools/chain_local.sh` uses `$SAM3_PY`, default below). Pin the sam3 commit that the
verifier thresholds were calibrated with, then check it against recorded calls before any simulation:

```bash
V=~/Gits/openarm_agent_snapshot/venv-sam3
uv venv -p 3.12 $V
uv pip install -p $V/bin/python torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install -p $V/bin/python "sam3 @ git+https://github.com/facebookresearch/sam3@c1f6b1e" pillow psutil numpy==1.26.4
tools/servers.sh sam3        # then: python tools/sam3_parity.py   (PASS = all found/not-found agree, median mask IoU >= 0.9)
```

Offline tests (about 10 s; some tests read recorded runs under `var/runs/`):

```bash
~/miniforge3/envs/env_isaaclab/bin/python -m pytest -q -p no:cacheprovider agents/openarm-agentbot/openarm_agent/tests
```
