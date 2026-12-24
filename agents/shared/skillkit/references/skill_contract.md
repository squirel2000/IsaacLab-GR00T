# Skill contract: what every admitted node declares

A node (skill, verifier, perception, recovery, policy) is admitted with a contract. The contract is also the node's
runtime interface: the online executor, the monitor and the recovery loop read it, with required fields and the optional design-time field `applies_when`.
Numbers R1–R19 refer to the rules in the "Agentic skill library 規範參考" page
(https://claude.ai/artifact/Swin7M4Mx7Lgb8o6EDL9Pf; evidence and sources there).

## 0. Where the contract lives

The registry card is the only skill document (decision D3, 2026-12-15). Its `## Contract` section holds one ```yaml
block with `schema: skillkit/contract@1`, the fields below, plus `verb` (the failure-code family) and `agent_stepped`
(true only when an agent calls the node step by step). `openarm_agent.registry.cards` parses it; `skill-lint` checks
the schema, every outcome's status against `commons/recovery_taxonomy.yaml`, the budget, and that every symptom code
exists in `commons/failures/<verb>.yaml` (which names each code once with its status and default recovery class; the
skill-specific predicate and numbers stay in the card). `tools/build_cards.py --skill-views DIR` generates a SKILL.md
view only for `agent_stepped: true` contracts; nobody edits a view. First full template:
`registry/cards/pick.pouch.m2_qlatch.md` + `place.tray.md` (decision D2).

## 1. Contract fields

| Field | Content | Checked by | Rule |
|---|---|---|---|
| `inputs` / `outputs` | typed values with frame and unit (pose in the object frame, mm / deg) | `exec_graph.check_graph` types | R2 |
| `applies_when` (optional) | design-time applicability for transfer to another platform or object; list of {id, cond, check, src, ev}: unique snake_case id, one-sentence condition, deploy-allowed signal, node, tool or spec deciding it, Task Card src enum and evidence | skill-lint, S0 transfer | D6 |
| `pre` | preconditions on deploy-allowed signals; the node's own check returns `ready / not_ready / uncertain` | leak-check (source, not name) | R2, R11 |
| `post` | post-condition on deploy-allowed signals = the evidence for `reached` | S3 false-success injection | R2 |
| `outcomes` | domain labels (graph edges, e.g. `held / missed`), each mapped to one status of `commons/recovery_taxonomy.yaml` | skill-lint | R4 |
| `budget` | max env steps or seconds, retries, from rehearsal traces: p99 of the nominal duration × 1.5 | runner step cap | R2, R9 |
| `monitor` | what is checked while the node runs, how often (steps), and the outcome it raises | S5 traces | R9 |
| `requires` | models, servers, GPU memory, tools; a missing one makes the node `BLOCKED`, not failed | preflight | R2 |
| `embodiment`, `objects` | robot card id, object classes / ids the bindings were measured on | retrieval filter | R2, R19 |
| `binding` | per-object numbers from a calibration routine, each with its evidence id | registry | R3 |
| `couples` | thresholds inside the node that depend on a binding (change one, re-measure the other) | skill-lint | R3 |
| `coupled_with` | downstream nodes whose preconditions consume this node's effect, with the interface (variable, frame, unit, tolerance); a dataset or VLA node counts | `Registry.impact()` | R10 |
| `symptoms` | rows of failure code (from `commons/failures/<verb>.yaml`), deploy-signal predicate with numbers, resume precondition; status and recovery class come from the code unless the row overrides them | skill-lint | R3, R11 |
| `reports` | quantities the node returns for the next round's diagnosis (measured offsets, branch taken, retries) | round report | R14 |
| `tests` | offline tests (no simulator, no network) that run in CI | pytest | R1 |
| `safety` | node-specific limits (force, workspace, forbidden calls) asserted in code, not only written | code review | R1 |

## 2. Runtime behaviour the contract implies

- Nominal path: the admitted graph runs with no LLM call; the agent is called only on a failure status, an
  `uncertain` that R0 did not resolve, or an out-of-distribution input (R5).
- A recovery ends with the next node's precondition check and resumes only on `ready`; the same failure code on the
  same object twice in one episode escalates (R11).
- A VLA / policy node declares the start-state distribution it was trained on (proprio, object pose, approach
  clearance). An upstream change that moves that distribution is a `coupled_with` change: re-check the start states
  against the training data, re-collect if outside (R10). Example: approach clearance 0.10 → 0.01 m.

## 3. Graph generation order (R6)

1. Behaviour graph G_B: phases from the Task Card → top-level nodes with inputs / outputs, outcomes and the edge of
   every outcome (including error edges to recovery or abort). Reviewed before any code.
2. Static check: `exec_graph.check_graph(graph, registry)` returns no issue (every outcome has exactly one edge,
   nothing unreachable, a deployable graph has no GT edge, the BOM resolves in the registry).
3. Executable graph G: nodes bound to registry versions; only then rehearsal (S5).

## 4. Library layers (R7, R18, R19)

- Primitives and recovery nodes are admitted and frozen first; task nodes are composed on top of frozen
  primitives. A task round may not edit a primitive: it proposes a new primitive version, admitted on its own.
- Duplicates: the same id in one registry is an error; two nodes with the same input / output signature and the
  same verb are compared on a shared bench and only one stays canonical.
- Retrieval: the agent receives the nodes filtered by verb family, embodiment and the capabilities its Task Card
  declares, never the whole registry.

## 5. Feedback to the agent (R13, R14, R17)

Per executed node (perception and verifier nodes included), grouped by sub-graph, in the agent's own node names:
status and domain outcome, returned values, steps and seconds, errors, the object's state change written in its own
frame and parts (offset along its axes in mm, rotation in deg, contact events). Simulator truth (`_diag`), grader
results and held-out scores are never shown to the agent; they stay in the human's review files.


## 6. Portable package and environment interface

Flow, Common failures and fixes, reference code and the contract (except binding/couples) form the portable
package. State strategy in object-relative quantities. Verified parameters and contract.binding hold the
per-object and per-platform numbers. The platform side lives in an environment interface card
(`agents/shared/commons/environments/<id>.yaml`), with interface, conventions, limits and failure behaviour.
The optional applies_when describes design-time applicability independently of runtime pre.
Use the Task Card src enum: demo_video, demo_glove, demo_tracker, demo_depth, robot_traj, script, spec,
measured, prior, suggested, human. This split follows OpenSauce (arXiv 2612.17072).
