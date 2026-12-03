# M5 (candidate topic 2): ASL-style graph editing from failure evidence

Claude, 2026-11-22. Status: approved 2026-11-22; implemented, see `REPORT.md`.
No sim until the offline check below passes.

## Goal
An agent reads failure evidence of a deployable graph and proposes a **graph edit** (a new graph version as data).
The edit is admitted only through the existing gates, never by the proposer:
`proposal → check_graph(edit, registry) → Registry.impact(new/changed nodes, BOM) → rerun jobs → admission rule`.

M4 is the worked example done by hand: evidence (4111/4151/4180 knocked over before the VLA) → edit (approach_pick
gets `clear_m` + component `motion.approach_clear.v1`, new `missed` outcome → `approach_pick_direct`) → check_graph →
impact → bench + fresh runs. M5 makes the first three steps a program.

## Pieces
1. **Failure digest** (`openarm_agent/graph/edit/digest.py`): episodes.jsonl → per-episode record of the graph trace
   (node, outcome), the end reason, the segment diagnostics, labels from the registry evidence (`labeled`). GT fields are
   allowed here for *diagnosis* (they are logged as `diag_gt`), never as an edge input of a proposed graph.
   Output is small (one JSON line per failed episode), so the LLM never reads raw logs.
2. **Edit language** (`graph/edit/ops.py`): a closed set of typed operations on graph JSON:
   `set_arg(node, key, value)`, `add_component(node, id)`, `add_outcome(node, label)`,
   `insert_node(node, after_edge)`, `redirect(edge, dst)`, `add_edge(src, on, dst, verifier)`.
   `apply(graph, ops) -> graph` is pure; every op is validated (unknown node/edge → error). No free-form JSON edits.
3. **Proposer** (`graph/edit/propose.py`): LLM (Codex CLI, as recovery/repair.py does) gets the digest, the graph, the registry
   nodes/edges of the graph's BOM and the op schema; returns `{"diagnosis", "ops", "new_components": [registry node
   stubs, status candidate], "expected_effect"}`. Capped calls/tokens as in recovery/repair.py.
4. **Gate** (`graph/edit/gate.py`, no LLM): `apply` → `check_graph(edit, registry + stubs)` must have no structural issue
   and no GT edge; issues allowed are only "candidate" / "uncovered" for the new stubs. Then `Registry.impact` for each
   new/changed component gives the rerun job list and episode cost; the gate writes `proposal.json` (ops, graph, checks,
   jobs, cost) and stops. **The gate never launches runs.** I (or the user) decide which proposals to run.
5. **Registry write-back** after runs: existing admission code path (evidence entry pinning the BOM; admitted or rejected).

## Offline check (required before anything runs in sim)
`tests/test_graph_edit.py` + `runs/m5_asl/offline_check.py`, CPU only:
- **Reproduce**: digest of M3 `m3_fresh_g5v1` + M1-5 `m15_fresh` flags 4180 / 4111 as "mug tilted > 30° at the VLA pick
  handoff" and v1 graph has no edge that can act before `vla_pick`.
- **Clear**: replaying the M4 hand edit as ops through `apply` gives exactly `graph_pour_water_v2.json` (byte-equal after
  canonical JSON), `check_graph` passes, and `impact` gives the same jobs as M4 (`policy`, `stop`, `pipeline v2`).
- **Reject**: ops that add a GT edge to a deployable graph, point an outcome at two edges, or orphan a node are refused
  by the gate (one test each).
- The LLM proposer is tested with a recorded response (fixture), not live.

## Done for M5
The gate reproduces the M4 edit from ops and refuses the bad edits offline; then one live proposer call on the M4
evidence produces a proposal that passes the gate. Whether it matches M4's edit is reported, not required.
A sim run of an LLM-proposed edit happens only on the user's OK, with its own fresh seeds.
