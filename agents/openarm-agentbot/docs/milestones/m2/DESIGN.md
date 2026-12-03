# M2: Skill Registry

Claude, 2026-11-22.

## Why
M1 ended with a working pipeline, but what it is made of lives in five places:
- the gr00t script snapshot (motion constants);
- the R2 checkpoint;
- `verify/deploy_verifiers.py` constants;
- the `--vla_stops` JSON;
- `lib_base_m15.json` (recovery skills).

Nothing records which combinations were actually verified. R3-A showed the cost of that. The R2 grasp holds the mug about 12 mm and 5° differently from the base grasp, and open-loop placement fell from 44 to 34/50 with no code change in the place skill. M1-5 left one more coupling open: the G5 placed threshold (13.5 mm) is shared by the pour gate and every recovery.

## What the registry is
One JSON file (`registry.json`) holding nodes and edges.

**Nodes.** One versioned record per component, with these fields:
- `id`, `name`, `version`, `kind`. The kind is one of perception, motion, grasp, place, policy, stop, verifier, recovery, pour or pipeline.
- `status`: candidate, admitted or rejected.
- `config`: the settings a run exposes, used to match a run against the registry.
- `artifact`: file, md5 and git ref.
- `evidence`: a list of verification results. Each entry gives the benchmark seeds, n/pass, the gate, a report path, and `pins`. The pins are the exact versions of the coupled nodes the result was measured with.
- `note`.

**Edges.**
- `REQUIRES`: A calls B.
- `COUPLED_WITH`: A's verified behaviour depends on how B behaves, through a named quantity. Examples: grasp ↔ place via the in-hand pose; VLA stop ↔ policy via grip timing; recovery ↔ G5 via the placed threshold.
- `VERIFIED_BY`: A's gate decision is made by verifier B.
- `CAN_RECOVER`: a recovery skill handles a failure type.

## Rules
1. **Coverage.** A configuration (bill of materials, BOM) is covered only if, for every `COUPLED_WITH` / `VERIFIED_BY` pair inside it, some admitted evidence entry pins exactly those two versions.
   - R2 grasp + open place is uncovered (rejected at 34/50).
   - R2 grasp + measured place is covered (R3-F 50/50, M1-3/4/5).
2. **Impact.** Changing a node (a new version, a new threshold) lists every node that depends on it, transitively, through `REQUIRES`, `COUPLED_WITH` and `VERIFIED_BY`. Each listed node comes with the benchmark that must be rerun, taken from its evidence: seeds and episode count. This is the re-verification job list.
3. **Recovery lookup.** Same semantics as `recovery_lib.Library.lookup`: the newest admitted skill per trigger. It additionally refuses a skill whose evidence does not cover the run's BOM. Learning (`add` / `record_abort` / `judge`) writes registry nodes, with pins taken from the run's BOM.
4. **Run check.** `runner --registry R --registry_pipeline P`:
   - derives the run's BOM from its arguments and artifact md5s, and compares it to pipeline node P;
   - writes the result to `meta.registry_check`;
   - with `--registry_strict`, refuses to start on a mismatch, an uncovered pair, or artifact drift.

## M2 acceptance
1. **Equivalence (offline).** For every failure type, registry lookup returns exactly the skill `Library.lookup` returns on `lib_base_m15.json`.
2. **The M1-5 configuration resolves.** The B/C arguments map to `pipeline.pour_water.m1_5`, which is all admitted and covered.
3. **History replay (offline).** The registry flags the real past couplings:
   - R2 + open place is uncovered (R3-A/E);
   - a 12 mm G5 candidate lists the place skill, both admitted recoveries and the pipeline for re-verification, with their episode counts.
4. **Sim smoke (GUI, DR on).** The M1-5 B configuration with `--recovery_lib registry.json --registry_strict` on seeds 0, 1, 7, 13 and 35 reproduces m15_dep's outcomes and recovery decisions. Seeds 7 and 35 are B's two recoveries.

## Out of scope (M3)
- Composing nodes into an executable graph: order, conditions, data flow.
- Deciding the G5 threshold. M2 only produces its re-verification cost.
