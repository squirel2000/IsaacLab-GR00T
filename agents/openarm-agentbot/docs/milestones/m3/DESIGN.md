# M3: Execution graph

Claude, 2026-11-22. M2 is the registry (`runs/m2`).

## Why
The order, branches and data flow of the pipeline are hard-coded in `runner.run_hybrid_deploy`, `run_recovery` and the episode loop in `main`. The registry (M2) knows what the components are and which combinations were verified. It does not know how they are wired.

Reading the code to draw the graph turned up one GT decision that M1-5 missed. After the pour, the episode loop reads the harness `task_done`. When it is false, the loop starts recovery. A real robot has no such signal.
- M1-5 C 4109: G5 accepted the mug at 13.498 mm, the pour ran, and the harness said "not done". Recovery then re-placed the mug and poured again.
- Under a strictly deployable rule (the episode ends after the pour), 4109 is a failure. C becomes 47/50 (94 %) instead of 48/50.
- B is unaffected: no episode took that path.
- P4.1 (46/48) had GT everywhere, including this edge, so the comparison in M1-5 was like-for-like. The deployable figure is still 47/50.

## What the graph is
A JSON file holding nodes and edges (`graph_pour_water.json`), referenced from a registry node of kind `graph`.

**Node fields**
- `id`;
- `op`, one of the handler names: skill_approach, vla_segment, set_grasp, open_hand, run_skills, pour_gate, recover, end;
- `component`, the registry ids this step uses;
- `args`;
- `outcomes`, the labels its handler can return.

**Edge fields**
- `src`, `on` (an outcome label) and `dst`;
- `verifier`, the registry id that decides that outcome, if any;
- `gt`: true when the outcome is decided from simulator truth. Such an edge is allowed only in a non-deployable graph.

**Executor.** `exec_graph.run(graph, handlers, ctx)` is pure Python:
- it starts at `start`, calls `handlers[op](node, ctx)`, and follows the edge for the returned outcome;
- it records a trace;
- it refuses an outcome that has no edge, and stops after a step budget.

**Static check.** `check_graph(graph, registry)`:
- every outcome has exactly one edge;
- every node is reachable;
- every path ends at an `end` node;
- in a deployable graph, no edge is `gt`;
- the component BOM is admitted and covered (`Registry.bom_check`);
- every edge verifier is in the BOM.

**Graphs**
- `pour_water.v0`: M1-5 as it ran, including the GT post-pour edge (deployable = false). This is the reference.
- `pour_water.v1`: deployable. The episode ends after the pour.

## Acceptance
1. Offline:
   - executor tests;
   - static checks on both graphs;
   - v0 is rejected as deployable, and the reason names the GT edge.
2. **Equivalence (sim, GUI, DR on).** `--exec_graph v0` on seeds 0–49. Success and decision paths are compared with m15_dep. VLA placement is not run-to-run deterministic (seed 13 in the M2 smoke), so the criterion is: success ≥ 48/50, and every difference traced to a VLA segment.
3. **M3 verification and the G5 decision, on fresh seeds 4150–4199.**
   - `--exec_graph v1` with G5 v1 (13.5 / re-place 12 mm), and with a candidate G5 v2 (12 / re-place 10.5 mm). Same seeds, so the comparison is paired.
   - The two injection jobs from the M2 impact list (place/near_mat on m13 R2, on_table on m14 fresh R2), run with G5 v2.
   - Gate: v1 deployable ≥ 46/48 (95.8 %) under the chosen G5. G5 v2 is admitted only if its injection jobs hold ≥ 90 %.

## Out of scope (M4+)
- Generating or editing graphs with an agent (ASL), and new tasks.
- A post-pour perception check. With G5 v2, it may not be needed.
