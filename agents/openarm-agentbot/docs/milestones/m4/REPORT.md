# M4: collision-free pick approach (graph v2)

Claude, 2026-11-22. Design: `DESIGN.md`. Diagnosis: `diag/DIAG.md`. All runs with GUI + recording, DR on;
FluxVLA N1.7 150k. Local copies of every arm: `data/*.episodes.jsonl`.

## Diagnosis (why topic 1a was re-scoped)
3 of the 4 "VLA dropped the mug mid-air" episodes were knocked over by the **skill moves before the VLA started**
(4111, 4151, 4180; mug yaw 39–45°). The open thumb swept across the rim on the straight line from the idle pose to the
approach pose (or on the look-back). Only 4185 is a VLA grasp failure. A proprio stop on VLA opening could not act on
the three. User chose: fix the approach path.

## Result: ADMITTED (2026-11-23 02:40) — fresh 50/50, impact reruns 48/50 and 50/50
| Arm | Seeds | Graph | Success | Notes |
|---|---|---|---:|---|
| `m4_fresh_v2` | 4200–4249 | v2 deployable | **50/50** | 5 seeds at yaw ≥ 39°, 8 at 30–39°: all succeed. 0 fallbacks. 4 recoveries, all recovered (4204, 4238, 4244 mug_near_mat; 4218 mug_on_table). Gate ≥ 90 %: PASS |
| `m4_imp_c_v2` | 4100–4149 | v2 deployable | **48/50** | impact rerun of the stop benchmark (M1-5 C: 47/50 deployable). 4111 (M1-5 knock-over) now succeeds. 4127 kinematic limit. **4115** new failure: VLA pick stop fired "lifted" with the mug only 4.7 mm up (weak grasp), the place timed out, recovery pick blocked by reach_guard (hard limit). Handoff was clean (no shift, tilt 1.3°); the arm posture at the handoff differs slightly from v1, so an indirect effect on the VLA cannot be excluded |
| `m4_imp_b_v2` | 0–49 | v2 deployable | **50/50** | impact rerun of the policy benchmark (M3 eq: 50/50). 49 used the fallback (missed from above, reached on the straight line) |

- **4218:** the mug was pushed 21 mm (upright) during the **look-back to idle** (frames 120–169), the part of the flow
  that v2 keeps unchanged from v1. The VLA then released; G5 refused the pour; `recover.mug_on_table.v4` succeeded.
  Same mechanism as M3 4151's knock-over. Labeled as a residual look-back risk (2 in ~350 episodes), not a v2 effect.

Registry (`runs/m2/build_registry.py` → `registry.json`): `motion.approach_clear.v1`, `graph.pour_water.v2`,
`pipeline.pour_water.v2` **admitted**; evidence `m4b_clear4`, `m4_fresh_v2`, `m4_imp_c_v2`, `m4_imp_b_v2` (pins the v2
BOM); the impact reruns are also recorded on `policy.vla_n17_150k.v1` and `stop.vla_proprio.v1`. `validate()` clean,
`bom_check` v1 and v2 clean, `check_graph(v2, registry)` clean.

## Approach bench (no VLA), 36 seeds with mug yaw ≥ 28°
| Path | Knock-over | Mug shift > 5 mm | Not reached | Fallback used |
|---|---:|---:|---|---|
| straight line (v1) `m4b_direct` | 1 (4111, 90°) | 2 (4180 pushed 63 mm, 4111) | 4127 | — |
| v2 final `m4b_clear4` | **0** | **0** | 4127 | 49 (reached on fallback), 4127 |

4127: joint 1 at its hard limit (1.396 rad) on both paths, 19 mm FK error: **kinematic limit (unreachable)**, labeled.

## How the path was found (4 iterations in sim; should have been an offline IK check first)
| Version | Path | Result |
|---|---|---|
| smoke 1 | no look-back; transit at max(look-away z, approach z + 0.12) | 0 knock, but 2/2 missed 17–33 mm: wrist turned at 0.90 m, arm in another IK branch |
| bench 1 | no look-back; vertical to approach z + 0.05 at the look-away xy, over, descend | 0 knock, 3/36 missed (joint1 limit) |
| bench 2 | look-back to idle + 0.10 m, over, descend | 0 knock, 10/36 missed (joint1 limit) |
| bench 3 | look-back to idle (v1), up to approach z + 0.05, over, descend | 0 knock, 2/36 missed (49, 4141) |
| sweep | same with +0.03 / turn wrist first | +0.03: 4141 fixed, 49 still misses; turn-first worse |
| **final** | look-back to idle, up to approach z + 0.03, over, descend; **proprio miss → v1 straight line from idle** | 0 knock, 0 shift, 35/36 reached (4127 limit) |

Cause of the misses: from the look-away pose (or above idle) the arm is already at joint1 0.5–1.4 rad (DiffIK keeps the
redundant posture); a transit higher than the straight line pushes it into the joint1 / joint6 limits. Per-leg joints
are logged in `segments[0].legs`. Geometry at the approach pose (link positions, `m4geo_direct`): the four fingers are
above the mug (z ≈ 0.71), the thumb distal is the lowest link (z ≈ 0.68) on the robot side.
Lesson recorded: CLAUDE.md rule 4 (offline geometry/IK check that reproduces the failure before any sim smoke).

## What was built
- `robo_api.clear_path` + `run_skill_to_approach(clear_m=)`: legs played one at a time, per-leg arm joints recorded.
- `runner.graph_handlers.skill_approach`: `clear_m`, `from_idle` (fallback), `missed` outcome from the proprio reach
  check; handoff `diag_gt` (mug state + hand link positions, diagnostic only).
- `graph.pour_water.v2` (12 nodes, 16 edges): v1 + `approach_pick {clear_m 0.03}` + `missed → approach_pick_direct`.
- Registry: slot `motion.approach` (`REQUIRES motion.skills`, `COUPLED_WITH perception.sam3`,
  `policy.vla_n17_150k COUPLED_WITH motion.approach`); candidates `motion.approach_clear.v1`, `graph.pour_water.v2`,
  `pipeline.pour_water.v2`. `Registry.impact` → reruns of the policy (M1-5 0–49) and stop (M1-5 4100–4149) benchmarks.
- Tests: 339 pass locally (new: clear_path, approach-from-above without a low sweep, graph v2 = v1 + edit,
  v2 call equivalence in 6 scenarios, fallback path).
