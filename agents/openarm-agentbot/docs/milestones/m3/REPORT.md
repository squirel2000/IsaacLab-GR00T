# M3: Execution graph

Claude, 2026-11-22. Design: `DESIGN.md`.

## Result: PASS. G5 stays at 13.5 mm (v2 rejected)
| Arm (GUI, DR on) | Seeds | Graph / G5 | Success | Notes |
|---|---|---|---:|---|
| `m3_eq_v0` | 0–49 | v0 (M1-5 as data) / 13.5 | **50/50** | 47/50 identical decision paths vs M1-5 B; 32, 37, 46 differ in the VLA segments only, all recovered |
| `m3_fresh_g5v1` | 4150–4199 | v1 deployable / 13.5 | **48/50** | 4180 VLA released mid-air → tipped → abort; 4183 kinematic limit. Gate ≥ 95.8 %: PASS |
| `m3_fresh_g5v2` | 4150–4199 | v1 deployable / 12 | 46/50 | 4180, 4183 as above; 4151, 4185: VLA released mid-air in the pick segment (before any G5 decision) |
| `m3_inj_nearmat_g5v2` | 3550–3599 | inject near_mat / 12 | 49/50 | 3569 kinematic limit (as M1-3) |
| `m3_inj_ontable_g5v2` | 3650–3699 | inject on_table / 12 | 48/50 | 3685 kinematic limit; **3690 false reject**: perceived 12.07 mm, truth placed (13.9 mm), pour refused |

- **Deployable.** Graph v1 has no GT edge. Every decision is perception or proprio; the score is the harness `task_done`.
- **4183.** Joint 1 is at its hard limit (1.396 rad = 80°) with a 21.8 mm FK error; both approaches were rejected. Labeled kinematic limit, not chased.
- **4180, 4151, 4185.** The VLA let go of the mug in the air (like M1-5 4111). These are the policy's failures; the graph caught them as mug_tipped and aborted safely.

## G5 decision: keep v1 (13.5 / re-place 12 mm), reject v2 (12 / 10.5 mm)
Evidence over 150 deploy pipeline episodes with G5 v1 (M1-5 B, C, M3 fresh), plus 100 injected recovery episodes with v2:
- **v1 false accepts: 1/150** (C 4109 at 13.498 mm).
- **v2 would remove that one.** It would also have refused 2 episodes that v1 accepted and that succeeded, in the 12–13.5 mm band (figure `report_m3/v/img/m3_g5.png`).
- **v2 caused a failure.** In the injected on_table run, 3690 ended at a perceived 12.07 mm while truth was placed. v2 refused the pour; under v1 it would have succeeded.
- **v2 added recoveries.** In the paired fresh arm, v2 refused 4166 (13.0 mm) and 4191 (12.6 mm). Both recovered.
- **No failure in the v2 fresh arm is attributable to G5.** Its two extra failures are VLA drops in the pick segment.

Conclusion: tightening trades one false accept for at least as many false rejects, with no measured gain. `verifier.placed_g5.v2` is recorded as rejected with this evidence.

## What was built
- `openarm_agent/graph/exec_graph.py`:
  - `run`: the walker. It refuses an outcome without an edge and has a step budget.
  - `check_graph`: every outcome has one edge, every node is reachable, every path reaches an end node, a deployable graph has no GT edge; with a registry, the component BOM must be admitted and covered and every edge verifier must be in the BOM.
  - `bom_of`.
- `runtime/runner.py`:
  - `graph_handlers` + `run_graph_episode` make the same calls as `run_hybrid_deploy` plus main's recovery.
  - `--exec_graph` runs the episode from a graph and checks it at startup (strict with `--registry_strict`).
  - `--g5_mm` overrides the G5 constants for candidate runs.
- Graphs in `agents/openarm-agentbot/registry/`, written by `runs/m3/build_graphs.py`:
  - `graph_pour_water_v0.json`: 13 nodes, 17 edges, two `gt` edges, not deployable.
  - `graph_pour_water_v1.json`: 11 nodes, 14 edges, deployable.
  - plus `_g5v2` variants.
- Registry (`runs/m2/build_registry.py`): 33 nodes.
  - Graph nodes `graph.pour_water.v0/v1` with evidence and graph-file md5s.
  - `verifier.placed_g5.v2` rejected.
  - Pipeline evidence `m3_fresh_g5v1`.
  - M1-5 C 4109 labeled as a GT-triggered recovery.
- Tests: `tests/test_exec_graph.py` (17). It includes call-for-call equivalence of graph v0 with `run_hybrid_deploy` + recovery in 6 scenarios; this test caught one argument difference (`continuation`), which is fixed. 329 tests pass locally.

## Correction found while drawing the graph
- In M1-5, main started recovery when the harness `task_done` was false after the pour. That is simulator truth.
- C 4109 was saved that way. Under the deployable rule, M1-5 C is **47/50**. B is unaffected.
- The M1 report (v6) and `runs/m1_5/REPORT.md` carry the correction.
- Graph v0 marks the two edges `gt: true`. Graph v1 ends after the pour.

## Provenance
- `var/runs/m3/`: `chain_m3.sh`, `arms_smoke.txt` (4/4) and `arms_main.txt`, run 11:38–19:29.
- Local copies: `data/*.episodes.jsonl`.
