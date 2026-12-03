# OpenArm Pour-Water agent: handoff after M4–M5 (for the next milestone)

State after M5 (2026-11-23). Run setup and traps: `docs/README.md`; per-milestone details: `docs/milestones/`.

## Deployed flow (user choice 2026-11-23 18:28)
`agents/openarm-agentbot/registry/DEPLOYED.json` is the single pointer: **graph.pour_water.v3 / pipeline.pour_water.v3**.
- v3 = v1 + `approach_pick.clear_m = 0.01` (approach from above, no fallback). Proposed by the LLM (M5), passed the
  gate with offline kinematics, admitted with fresh 4250–4299 50/50 and impact reruns 4100–4149 49/50, 0–49 50/50.
- Run with the strict registry check (verified offline with the chain flags):
  `--exec_graph graph_pour_water_v3.json --registry registry.json --registry_pipeline pipeline.pour_water.v3 --registry_strict`
  plus the `tools/chain_local.sh` common flags and `--vla <host>:3333 --vla_hybrid --vla_hold right --vla_stops <STOPS>`.
- Alternative kept admitted: graph/pipeline v2 (M4: clear_m 0.03 + `missed → approach_pick_direct` fallback).

## Results
- M4 report https://claude.ai/artifact/1g5UdgsDK4nkuTcraMnsjg (`agents/openarm-agentbot/var/runs/m4/REPORT.md`).
- M5 report https://claude.ai/artifact/Bd99j1BZ6iju9jmxVNMcK9 (`agents/openarm-agentbot/var/runs/m5_asl/REPORT.md`, `runs/m5_kin/`).
- Status https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd.

## New interfaces
- `robo_api.clear_path`, `run_skill_to_approach(clear_m=)` (legs played separately; per-leg arm joints in the result).
- `runner.graph_handlers.skill_approach`: args `clear_m`, `from_idle`; outcome `missed` from the proprio reach check;
  handoff `diag_gt` (diagnostic only).
- `openarm_agent/graph/edit/`: `digest` (onset evidence), `ops` (7 typed ops), `gate.evaluate(..., kinematics=)`,
  `propose` / `propose_loop`, `kinematics` (CPU Pink-IK replica; `approach_check` for the gate).
  Runner: `tools/live_propose.py`; offline acceptance: `tools/offline_check.py`.
- Tests: `tests/test_graph_edit.py`, `test_graph_edit_kinematics.py`.

## Rules learned
- Offline check before sim: the kinematics replay reproduces reach misses (94–100 % vs sim, 0 false
  negatives on 3 held-out LLM settings). Its contact model is calibrated on the M4 benches (sub-mm margins): a warning,
  not yet a hard reject.
- Kinematic-limit seeds (4127) are labeled, never held against an edit.

## Open
- Contact-geometry validation (held-out seeds or real collision meshes).
- Look-back to idle occasionally pushes the mug (M3 4151, M4 4218): residual, unchanged since v1.
- VLA weak grasp (4115) is policy variance.
