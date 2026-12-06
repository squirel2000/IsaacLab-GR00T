# M5: ASL-style graph editing — an LLM-proposed edit passed the gate and ran 50/50 in sim

Claude, 2026-11-23 00:00. Design: `DESIGN.md` (user-approved 2026-11-22 23:42).

## Built (offline, no sim)
`openarm_agent/graph/edit/`: `digest.py` (failure records < 1 kB, GT fields labeled), `ops.py` (7 typed ops, pure
`apply`), `gate.py` (check_graph + registry overlay + op/arg contract + `Registry.impact`; never launches runs),
`propose.py` (one bounded LLM call, strict JSON parsing). Tests: 411 pass after option A (72 new in `test_graph_edit.py`).

## Offline check (`offline_check.py`, output `offline_check.out`): PASS
- (a) reproduce: 4180 (84°) and 4111 (90°) flagged; v1 has nothing between approach_pick and vla_pick.
- (b) clear: ops replaying the M4 edit give graph v2 byte-equal; gate runnable; impact = policy, stop, pipeline v2
  (100 episodes) — the same jobs M4 ran.
- (c) reject: 7 bad edits refused (GT edge in deployable graph, duplicate outcome edge, unreachable node, stub
  shadowing a registry node, stub carrying evidence, stub in a slot with no registered couplings, unknown node op).
- (d) recorded proposer reply parsed and accepted.

## Review findings fixed
1. Stub could shadow an existing registry node (critical). 2. Stub could carry fabricated passed evidence and make a
coupling look covered (critical). 3. A new uncoupled slot was costed at 0 episodes. 4. Node ops / arg keys were not
checked (now an AST-derived contract from `runner.graph_handlers`; `run_skills.skills` listed as documentation-only).
5. (Claude) gate counted pre-existing registry validate errors as the edit's. 6. (Claude) proposer now sees all
registered couplings. 7. (Claude) the historical replay no longer depends on the M4 nodes staying candidates.

## Live proposer call (`live_propose.py`, `live/`): 29 s, gate verdict **rejected**
- Input: graph v1, registry without the M4 nodes, digests of M1-5 C + M3 fresh (9 records).
- Proposal: redirect `approach_pick -done-> recover_pick` (skip both VLA segments, use the skill pick).
- Gate: 8 nodes unreachable (the whole VLA branch would be dead code). Correct rejection. Not equal to M4's edit.
- Why the proposal went wrong: the digest only gives the mug tilt at the **VLA pick stop**, so "tilted before the
  stop" cannot be told apart from "knocked over by the approach before the VLA started". M4's diagnosis needed the
  tilt at VLA step 0 (signals) and the video. The proposer read it as a VLA failure.

## Option A (user OK 2026-11-23 00:05): onset evidence + one gate-feedback retry
- Digest gained `mug_yaw_deg`, `tilt_at_vla_start_deg` (signal log, VLA step 0), `tilt_at_handoff_deg` (M4-style
  approach `diag_gt`), `onset_evidence`, flag `tilted_before_vla_start`. 4111: 89.9° at VLA step 0 (flagged);
  4142: 1.3° (not flagged, its tilt came during the VLA grasp); M3 4180: onset unknown (no signal log).
- `propose_loop`: at most 2 LLM calls; a gate rejection or an invalid reply is sent back verbatim once.
- Prompt: full stub schema + handler contract (what each arg does). Gate: an edit that changes no op/arg/edge
  ("label only") is rejected.
- Offline check (a)–(f) PASS; 411 tests pass.

## Live runs (Codex CLI, medium effort)
| Run | Calls | Result | What it proposed |
|---|---:|---|---|
| `live/` (before A) | 1 | rejected | skip both VLA segments (8 unreachable nodes); read the knock-over as a VLA failure |
| `live2/` (A, before B) | 1 | crashed (invalid stub) | right diagnosis (4111 tipped before the VLA) and right idea (approach from above), but only a component label: no behaviour change |
| `live3/` (A + B) | 1 | **runnable** | `approach_pick.clear_m = 0.10` + new component in slot `motion.approach`; impact = VLA policy + stop benchmarks (100 episodes); 14 s, 17k input / 0.5k output tokens |

## What the gate cannot see
`live3` differs from M4's edit: `clear_m` 0.10 (M4: 0.03) and no `missed → approach_pick_direct` fallback. M4's sims
showed that a higher transit pushes the arm into the joint1 / joint6 limits (bench: +0.05 from idle missed 2/36,
idle +0.10 missed 10/36), so this proposal would likely miss the approach on some seeds. The gate checks graph
structure, the registry and the handler contract, not kinematics. Under CLAUDE.md rule 4 it must not go to sim before
an offline FK/IK check (same DiffIK + URDF on CPU) reproduces the M4 misses and clears the proposal.
Not run in sim (needs the user's OK and fresh seeds).

## Caveat on the replay
Not a clean pre-M4 world: the handler arg `clear_m` and the `motion.approach` couplings exist because of M4, and the
prompt's handler contract describes `clear_m` ("from above, avoiding a straight sweep"). The test shows the proposer
can pick and set an existing capability from evidence; it does not show it can invent M4's fix.

## Offline kinematic gate stage (user OK 2026-11-23 00:18; `runs/m5_kin/`)
CPU replica of the sim's arm control (Pink 3.1.0 / pinocchio 2.7.0, DAQP, dt 1/120 s, 4 solves per action, same
FrameTask costs/damping/gain, the sim's URDF md5 d0b521a5) driven by the unchanged RoboAPI / TrajectoryPlayer.
- **Validation on the 6 recorded M4 bench arms (186 episodes), one global parameter set:** reach-miss agreement
  100 / 100 / 94.4 / 100 / 100 / 100 %; every recorded miss reproduced (bench2 has 2 extra predicted misses, 4138 and
  4170: the replica fell into the joint1-limit branch, the sim did not). Handoff joint error median 0.004–0.022 rad.
- **Contact** (hand link spheres vs the perceived mug cylinder): reproduces 4111 and 4180 on the straight path and
  none on v2, plus one false positive (seed 11, 0.54 mm). The thumb radius was calibrated on these same arms and the
  margins are sub-millimetre (4180: 0.18 mm overlap), so contact is a calibration-set result, not an independent test.
- **Policy (Claude):** a seed the v1 straight approach cannot reach either is labeled "kinematic limit (unreachable)"
  and never counted against an edit (4127).
- **Gate results** (`runs/m5_kin/gate_results.md`, 36 bench seeds, 18.6 s CPU):
  | Graph | Predicted misses (beyond the limit seed 4127) | Predicted contacts | Gate with kinematics |
  |---|---|---|---|
  | live3 proposal (clear_m 0.10, no fallback) | 11 seeds (joint1/4/6/7 limits) | 0 | **rejected** |
  | graph v2 (M4: 0.03 + fallback) | 0 | 0 | passes |
  | graph v1 (straight) | 0 | 3 (11, 4111, 4180) | rejected (contact) |
  So the stage would have stopped the live proposal and M4's smoke-1 / bench-1 / bench-2 paths before any sim.
- Tests: 420 pass.

## Follow-up
Done above (offline kinematic stage). Open: contact geometry needs an independent check (held-out seeds or the
mug/thumb collision meshes) before it is trusted as a hard reject.

## The LLM's edit in sim (user OK 2026-11-23 09:15 / 09:23)
Gate with the kinematics stage, Codex CLI GPT-6.2-Sol, M4-replay context. Runner `live_propose_kin.py` (live4/, two
calls) and `live_propose_kin3.py` (live5/, third call with both earlier proposals + gate issues).
| Call | Proposal | Gate prediction (36 bench seeds) | Sim bench (no VLA, same 36 seeds) |
|---|---|---|---|
| 1 | clear_m 0.10, no fallback | 12 misses → rejected | 9 misses (33/36 agree, 0 missed by the gate, 3 extra: 11, 14, 4192), 0 contact |
| 2 | clear_m 0.03, no fallback | 49 + 4127 miss → rejected | 49 + 4127 (36/36), 0 contact |
| 3 | **clear_m 0.01, no fallback** | 4127 only (labeled unreachable), 0 contact → **runnable** | 4127 only (36/36), 0 contact, 0 shift, reach error ≤ 5.4 mm |
The kinematic prediction held on settings it was not calibrated on; the gate missed no real miss and was conservative
on 0.10. With feedback the model walked the clearance down 0.10 → 0.03 → 0.01 instead of adding M4's fallback edge.

**Full pipeline `m5_fresh_llm`, fresh seeds 4250–4299, graph = LLM edit (GUI + recording, DR on): 50/50.** 8 seeds at mug yaw ≥ 30°. All 50 approaches reached, 0 mug shift/tilt at the
handoff; 3 recoveries (4252, 4275, 4288: VLA placed off the mat → mug_near_mat), all recovered. Gate ≥ 90 %: PASS.

Registry: `motion.approach_clear.v2` (the LLM's component, renamed from `motion.approach.clear_path_10mm.v1` to fit the
registry's id/slot convention) and `graph.pour_water.v3` recorded as **candidates** with the bench + fresh evidence.
Not admitted yet: `Registry.impact(motion.approach_clear.v2)` asks for the policy (0–49) and stop (4100–4149) reruns,
100 episodes ≈ 3.5 h, as M4 did. Compared with M4's v2 (0.03 + fallback): both 50/50 on their fresh seeds and 35/36
on the bench; v3 has one node and two edges fewer and no fallback (the 0.01 transit stays in the arm's reachable branch).

## Impact reruns and admission (user OK 2026-11-23 14:14)
| Arm | Seeds | Graph | Success | vs M4 v2 on the same seeds |
|---|---|---|---:|---|
| `m5_imp_c_llm` | 4100–4149 | v3 (LLM) | **49/50** | v2 48/50. 4115 (VLA weak grasp, failed under v2) recovered this time; 4127 kinematic limit (unreachable) |
| `m5_imp_b_llm` | 0–49 | v3 (LLM) | **50/50** | v2 50/50 |

**Admitted 2026-11-23 17:25:** `motion.approach_clear.v2`, `graph.pour_water.v3`, `pipeline.pour_water.v3` (evidence
`m5b_llm001`, `m5_fresh_llm`, `m5_imp_c_llm`, `m5_imp_b_llm`; reruns also on `policy.vla_n17_150k.v1` and
`stop.vla_proprio.v1`). `validate`, `check_graph` and `bom_check` clean for v2 and v3.
Both approach versions are now admitted in slot `motion.approach` (v1 = M4: 0.03 + fallback; v2 = LLM: 0.01, no
fallback). Across the 150 VLA episodes each: v2-graph 148/150, v3-graph 149/150; the difference is one recovery
(4115), i.e. VLA variance, not the approach. Which one deploys is the user's choice.
