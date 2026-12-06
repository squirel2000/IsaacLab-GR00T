# openarm_agent — Pour-Water skill system on OpenArm + O6

How to launch a deployed run, its prerequisites and outputs: [`../README.md`](../README.md). This file is the code map.

## Entry point

Every command goes through one CLI: `python -m openarm_agent <command> [args...]`, with `agents/openarm-agentbot` on
`PYTHONPATH`. `python -m openarm_agent --help` lists the commands; `<command> --help` shows each command's options.
Imports inside the package are package-absolute (`from openarm_agent.graph import exec_graph`), so the package works
from any checkout as long as that folder is on `PYTHONPATH`.

Simulator commands (`run`, `collect`, `bench-grasp`, `train-rrl`, `bench-rrl`) start Isaac Sim with its GUI (`--headless` is
refused), need the Isaac Python, and must run from the Isaac Lab checkout (`engines/sim/IsaacLab`, for
`local_models/*.usd`). Set `OPENARM_GR00T_SCRIPT_ROOT` and `OPENARM_EVALBOT_HARNESS` to the snapshot copies the
registry was admitted with (`tools/chain_local.sh` does this for deployed runs; without them the package falls back to
the workspace copies, which have drifted).

| Command | Runs | Use |
|---|---|---|
| `run` | `runtime/runner.py` | Pour-Water episodes: skills, VLA segments, execution graph, registry check, recovery. Deployed runs go through `tools/chain_local.sh`, which adds the common flags |
| `collect` | `runtime/runner.py` | Record Pour-Water with live perception and scripted skills. Requires `--live_perception`, `--dataset_dir`, `--dataset_name` and `--num_success`. The target counts clean successes already in the dataset. See `tools/arms_collect.txt` for a chain example |
| `bench-grasp` | `bench/grasp_bench.py` | grasp robustness benchmark, SOP step ④: per seed and pose error (default seeds 7000–7029 × 0 / 3 / 10 mm), pick, lift, then a 6-DoF perturbation test |
| `train-rrl` / `bench-rrl` | `rl_grasp/train.py` / `rl_grasp/bench_residual.py` | residual RL grasp: PPO training; benchmark (no checkpoint = R0 base skill). Both need `--run_dir` |
| `calibrate` | `diag/m1_3_calib.py` | verifier threshold calibration from recorded runs: `calibrate RUN_ROOT --out RUN_ROOT/analysis` (ground truth read offline only) |
| `build-registry` | `tools/build_registry.py` | rebuild `registry/registry.json` from the recorded evidence under `var/runs/` |
| `build-graphs` | `tools/build_graphs.py` | Generate v2, the approach benches and the v4 candidate from deployed v3. |
| `propose` / `offline-check` | `tools/live_propose.py` / `tools/offline_check.py` | M5: one bounded LLM graph-edit proposal through the gate (`--cards` adds the BOM's skill cards); CPU acceptance check |
| `build-cards` / `build-api-doc` | `tools/build_cards.py` / `tools/build_api_doc.py` | regenerate the skill cards' generated blocks (`registry/cards/`) and `docs/API.md`; `--check` fails when stale |
| `leak-check` / `seed-ledger` | `tools/leak_check.py` / `tools/seed_ledger.py` | ground-truth leak check of cards, prompts and deployable graphs; used / reserved seed ranges and the next free admission block |
| `skill-lint` | `tools/skill_lint.py` | all skill-library checks in one run (`--admit NODE_ID` before an admission); see [`../docs/SKILL_LIBRARY_RUNBOOK.md`](../docs/SKILL_LIBRARY_RUNBOOK.md) |

`tools/chain_local.sh` invokes the CLI once per line of the arms file. A `collect` token after the seed list selects
collection. Set `PRINT=1` to preview the invocation.
`tools/arms_v4_admit.txt` previews three admission arms for the v4 candidate.

## Call chain of a deployed episode

![Call chain](../docs/img/call_chain.svg)

1. `tools/chain_local.sh` starts the SAM3 server, then runs `python -m openarm_agent run` per arm.
2. `__main__.py` maps `run` to `runtime/runner.py`.
3. `runner.main()`, once per arm: builds the Isaac Lab env, `runtime/sim_backend` and `runtime/robo_api`; checks the
   run against the admitted pipeline (`registry/skill_registry` `check_run`; `--registry_strict` exits on a mismatch);
   loads and checks the graph (`graph/exec_graph.check_graph`); connects the VLA (`vla/client`) and live perception
   (`perception/live` → SAM3); opens the recovery library (`open_library`).
4. Per seed: reset with domain randomization, move the left hand out of view, estimate the mug and mat poses (no pose →
   the episode ends `pose_estimate_failed`).
5. `runner.graph_handlers()` binds each graph op to the robot API, the VLA and `recovery/repair.RepairTools`;
   `run_graph_episode()` walks `registry/graph_pour_water_v3.json` with `exec_graph.run`:
   `approach_pick` → `vla_pick` (stop rule `vla/stops.PickStop`) → `grasp_carry` → `approach_place` → `vla_place`
   (`ReleaseStop`) → `open_hand` → `retract` → `pour_gate` (G5: perceived mug–mat ≤ 13.5 mm, upright, hand open → pour).
   `vla_pick` with no stop goes to `recover_pick`; a refused pour goes to `recover_place`.
   Deployed v3 reads bottle, mat and cabinet targets from the simulator.
   Candidate v4 uses the perceived bottle and mat and the fixed tabletop frame.
   See [Object poses in the pour](../docs/COLLECT.md#object-poses-in-the-pour).
6. A recover node calls `runner.run_recovery()`: `RepairTools.check()` (G1 holding, G3 upright, G5 placed), a fresh
   estimate if the mug is neither held nor placed, `recovery/library.classify` → the admitted skill for that failure type
   (0 tokens). The LLM repair (`recovery/repair.repair`, L3) runs only with `--repair`, which the deployed arm does not set.
7. The episode is scored from the simulator for the log only (`end` node, `harness`); no edge of a deployable graph
   reads simulator truth (`check_graph` rejects GT edges). `runtime/run_log` writes `episodes.jsonl` and the video.

## Packages

| Package | Contents |
|---|---|
| `runtime/` | `runner` (entry, episode loop, graph handlers, recovery call), `robo_api` (skills, VLA, checks), `results` (`CallResult`, `@api_call` catalog), `errors` (typed failures), `dry_run` (CPU kinematic preview), `recorder` (collect), `sim_backend` (Isaac Lab env), `action_coord`, `reset_pose`, `run_log` |
| `graph/` | `exec_graph` (M3: load, `check_graph`, `run`); `edit/` (M5): `digest` → `propose` (LLM) → `gate` (`ops` typed edits + `kinematics` offline Pink IK) |
| `registry/` | `skill_registry` (M2): versions, admission evidence (with `split`), couplings, `check_run`, `impact`, `bom_check`, `open_library`; `cards` (skill cards), `seeds` (split checks, ledger), `leak_check` (GT leak rules). Data: `../registry/` |
| `verify/` | `deploy_verifiers` (G1 / G3 / G5, perception + proprio), `grasp_verify` (6-DoF perturbation test), `calibration` (verifier logs) |
| `vla/` | `client` (FluxVLA GR00T N1.7 over :3333), `stops` (per-step stop rules, signal log) |
| `perception/` | `pose` (SAM3 client + depth pose), `live` (in-episode estimates), `zed2i` (camera model), `sam3_server` (HTTP :8114, own venv) |
| `recovery/` | `library` (failure type → recovery skill, 0 tokens), `repair` (`RepairTools` + L3 LLM repair), `r3_fixes` |
| `llm/` | `agent_runner` (Claude / Codex CLI cell loop), `prompt_modules` (compose role modules and variants), `prompts/repair/` |
| `rl_grasp/` | residual RL grasp: env, rewards, PPO, train, benchmark, deploy ([README](rl_grasp/README.md)) |
| `bench/` | `grasp_bench` |
| `diag/` | opt-in diagnosis (`diagnostics`, `analyze`, `sam3_sweep`, `report`, `r3f_report`) and calibration (`m1_3_calib`, `m1_3_calib_a2`); never fed back to the controller |
| `tests/` | offline tests with a fake backend |
| `workspace.py` | resolves engine paths through the repository's `workspace.yaml` |

## SAM3 server

`perception/sam3_server.py` runs in its own venv and imports nothing from the package. It serves `POST /call` with
`{"method": "sam3.segment", "kwargs": {"image_base64", "text_prompt", "min_score"}}` and returns the best instance
(score, box, PNG mask). It keeps fp32 weights with bf16 autocast, as the verifier thresholds were calibrated. To keep the
whole chain near 21 GB, the deploy prompts (`black mug`, `brown octagon`, `cylinder`, `black cup`) are
encoded on the GPU at start and the text encoder then moves to the CPU (peak 4.4 GB instead of 6.3 GB); other prompts
are encoded on the CPU. Build the venv once (the sam3 commit is the one the thresholds were calibrated with; PyPI
`sam3` 0.1.4 lacks the BPE vocabulary file):

```bash
V=~/Gits/openarm_agent_snapshot/venv-sam3
uv venv -p 3.12 $V
uv pip install -p $V/bin/python torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install -p $V/bin/python "sam3 @ git+https://github.com/facebookresearch/sam3@c1f6b1e83967c912f675d8975d437ccdc41e17d8" pillow psutil numpy==1.26.4
```

The weights (`sam3.pt`) come from the gated Hugging Face repo `facebook/sam3`. Then check the server against recorded
calls before any simulation (PASS: every found / not-found agrees and the median mask IoU is ≥ 0.9):

```bash
tools/servers.sh sam3                                              # prints "sam3 pid N"
~/miniforge3/envs/env_isaaclab/bin/python tools/sam3_parity.py     # needs var/runs/**/debug_perception
kill N
```

## Tests

See [`../README.md`](../README.md#checks-without-the-simulator): offline tests with a fake backend, about 10 s, run
from `agents/openarm-agentbot` with the two snapshot variables set. Recorded runs they replay are copied to
`tests/fixtures/replay/`; the robot URDF of the graph-edit gate is `../assets/openarm_linkerhand_o6.urdf`.
