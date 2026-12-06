# OpenArm + LinkerHand O6 Pour-Water skill system: overview

> **Current stage: M5 complete. Deployed: `graph.pour_water.v3` / `pipeline.pour_water.v3` (chosen by the user
> 2026-11-23 18:28).** v4 (pour targets from live perception instead of simulator poses) is complete offline and its
> perception gates pass; its admission waits for new VLA weights, because the deployed 150k checkpoint was deleted on
> 2026-12-04 and has to be retrained on Pegasus. The next milestone, M6 "demonstration → skill", has not started.
>
> Full HTML report of the deployed version (flow charts, skill library, scripts, lessons):
> https://claude.ai/artifact/PZ5DPTCAwo8Qcg7H2vUU68 (source `reports/report_deploy/index.html`, built from the registry
> by `build.py` in the same folder).

## 1. What this is

In the Isaac Sim 5.1 Pour-Water task, an OpenArm dual arm with LinkerHand O6 dexterous hands picks a mug, carries it
to a mug mat, places it and pours from a bottle. The work is split into three layers:

| Layer | Does | Run-time checks |
|---|---|---|
| **Skills** (0 tokens) | approach, carry, retract, pour, recovery after a failure | G1 holding, G3 upright, G5 placed (perception and proprioception only) |
| **VLA** (GR00T N1.7 150k, FluxVLA server) | the last centimetres of grasp and place | stop rule: thumb blocked + hand raised 20 mm |
| **LLM agent** (Codex, only when needed) | tuning, repairing failures, **proposing execution-graph edits** | gate: structure + registry, handler contract, offline kinematics |

**The deployed normal path uses 0 tokens.** Every run-time decision reads only signals a real robot has (ZED 2i +
SAM3 perception, joint proprioception); simulator truth is used only for scoring.

## 2. Results (DR on, GUI recording, fresh seeds)

| Version | Fresh seeds | Impact reruns | Status |
|---|---|---|---|
| v1 (M3, straight approach) | 4150–4199: 48/50 | — | admitted |
| v2 (M4, by hand: 3 cm above + straight fallback) | 4200–4249: 50/50 | 4100–4149: 48/50; 0–49: 50/50 | admitted (alternative) |
| **v3 (M5, LLM proposal: 1 cm above, no fallback)** | **4250–4299: 50/50** | **4100–4149: 49/50; 0–49: 50/50** | **admitted, deployed** |
| v4 (v3 + perceived pour targets) | not run (4300–4349 reserved) | not run | candidate: bottle capture 20/20 within 4.4 mm xy; pour waypoints within 4.6 mm of the ground-truth ones |

- v3's only failure on 4100–4149, seed 4127, is a **kinematic limit**: a joint is at its hard limit and no approach
  path can reach. Such seeds are labeled "not tested" but stay in the denominator.
- Registry (2026-12-06): 43 nodes (28 admitted, 7 rejected, 3 retired, 5 candidates) and 44 edges; 18 skill cards.
- Offline tests: 444 passed; `offline-check` and `skill-lint` pass.

## 3. Document map

| Document | Content |
|---|---|
| [`../README.md`](../README.md) | **Run it:** prerequisites, launching a deployed run, outputs, exit codes, checks without the simulator, run-time traps |
| [`SKILL_LIBRARY_RUNBOOK.md`](SKILL_LIBRARY_RUNBOOK.md) | **Build and change it:** architecture, registry model, naming, reference rules, procedures (add / version / retire skills and policies, recovery, graph edits, prompts), seed splits, GT leak check, `skill-lint`, lessons |
| [`../openarm_agent/README.md`](../openarm_agent/README.md) | **Code:** entry point, call chain of a deployed episode ([`img/call_chain.svg`](img/call_chain.svg)), packages, SAM3 server |
| [`API.md`](API.md) | Call catalog of `RoboAPI` and the repair tools (generated) |
| [`../registry/cards/`](../registry/cards/) | One skill card per registry slot |
| [`COLLECT.md`](COLLECT.md) | Skill-based data collection (`python -m openarm_agent collect`) |
| [`RESIDUAL_RL_PLAN.md`](RESIDUAL_RL_PLAN.md) | Residual-RL grasp plan and gates |
| [`milestones/`](milestones/) | `DESIGN.md` and `REPORT.md` per milestone; [`milestones/m5_asl/HANDOFF.md`](milestones/m5_asl/HANDOFF.md) is the state at the end of M5 |

## 4. Not done yet

Milestones (start only with the user's approval):

| Milestone | Needs | Acceptance gate |
|---|---|---|
| M6 demonstration → skill | one pouring demonstration (ZED 2i + Manus glove + PICO) → V2D → skill SOP | DR on, fresh seeds 90–95 % |
| M7 human correction → skill | teleoperated corrections of failures recovery could not fix (also usable for DAgger) | new failure states ≥ 90 % |
| M8 RL at scale | Pegasus headless rules, spot checks with GUI recordings | matches the local GUI version |
| M9 real-robot residual fine-tuning | real measurement interface, safety limits | to be defined |

Open items:
- Retrain the VLA (150k) on Pegasus → `policy.vla_n17_150k.v2` → v3 baseline rerun → v4 admission
  (runbook 4.3).
- Data collection: 2-seed smoke and the 20-vs-20 equivalence test against `data_collect_agent.py` (`COLLECT.md`).
- Repair prompt `.deploy` variants before enabling `--repair` in deploy mode (runbook section 6).
- Review the 18 draft skill cards; fill the 15 `_TODO_` sections.
- Contact-geometry validation (held-out seeds or real collision meshes).
- The look-back to idle occasionally pushes the mug (M3 4151, M4 4218): residual, unchanged since v1.

## 5. Reports

| Report | Link |
|---|---|
| Deployed version | https://claude.ai/artifact/PZ5DPTCAwo8Qcg7H2vUU68 |
| Progress overview | https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd |
| Flow player (videos + clickable timeline) | https://claude.ai/artifact/Wnw258mjeKxqpHcZ3d1Rxb |
| M1 closed-loop quality | https://claude.ai/artifact/ExZjMPP2R8dBUMJwggwbmz |
| M2 skill registry | https://claude.ai/artifact/GoF8gKxzVtCGCWpX3Xojnu |
| M3 deployable execution graph | https://claude.ai/artifact/LzdYDSpH3rpZmyKYdpPaZp |
| M4 approach path without knocking the mug | https://claude.ai/artifact/1g5UdgsDK4nkuTcraMnsjg |
| M5 LLM graph edits | https://claude.ai/artifact/Bd99j1BZ6iju9jmxVNMcK9 |
| Slides | `reports/report/deck/v2/build_deck_v8.js` builds `OpenArm_O6_SkillSystem_v8_20261204.pptx` (pptx and media are not in git) |
