# M2: Skill Registry

Claude, 2026-11-22. Design: `DESIGN.md`.

## Result: PASS
| Acceptance | Result |
|---|---|
| 1. Lookup equals `Library.lookup` on `lib_base_m15.json`, all 7 failure types, with and without BOM | 7/7, all 10 legacy records kept unchanged |
| 2. M1-5 deploy configuration resolves | `pipeline.pour_water.v1` (13 components) admitted and covered, no issues; R2 and calibration md5s equal the admitted ones |
| 3. History replay | R2 + open place: `uncovered COUPLED_WITH place.mat_open.v1 - grasp.mug_r2.v2`; G5 12 mm candidate gives 4 jobs, 150 episodes |
| 4. Sim smoke (GUI, DR on, `--registry_strict`), seeds 0, 1, 7, 13, 35 | 5/5, run check ok (14 nodes, 0 issues), every recovery `recover.mug_near_mat.v1` |

### Smoke versus M1-5 B
| Seed | M1-5 B | M2 smoke |
|---:|---|---|
| 0 | direct | direct, 4.6 mm |
| 1 | direct | direct, 5.6 mm |
| 7 | G5 refused 15.7 mm → near_mat.v1 | G5 refused 16.0 mm → near_mat.v1 |
| 13 | direct, 4.5 mm | G5 refused 28.7 mm → near_mat.v1 |
| 35 | G5 refused 16.5 mm → near_mat.v1 | G5 refused 17.6 mm → near_mat.v1 |

- Seed 13 differs before the registry is involved: the VLA place left the mug 28.7 mm off. The registry only does the startup check and the recovery lookup. M1-5 A seed 13 was saved by the same skill.
- 87 logged decisions, all `perception_proprio_only`.
- The run left the registry copy unchanged (md5 `05ea6e83` before and after).

## What was built
- `openarm_agent/registry/skill_registry.py`:
  - `Registry`: `validate`, `bom_check` (coverage), `dependents`, `impact`, `match_config`, `check_run`.
  - `run_config(args, deploy_verifiers, GR00T_SCRIPT_ROOT)`.
  - `RegistryLibrary`: the `recovery_lib.Library` interface; lookup is BOM-aware; learning writes nodes pinned to the BOM.
  - `open_library`.
- `runtime/runner.py`:
  - `--recovery_lib` accepts a registry.
  - `--registry`, `--registry_pipeline` and `--registry_strict` run the startup check and write `meta.registry_check`. Strict mode refuses on any issue.
- `runs/m2/build_registry.py` writes `agents/openarm-agentbot/registry/registry.json`:
  - 30 nodes and 40 edges.
  - Every number is copied from the report named in its evidence entry.
- `tests/test_skill_registry.py`: 31 tests. 312 pass locally.

## Registry contents (M1-5 deploy BOM)
- `perception.sam3.v2`
- `motion.skills.v1` (snapshot a9d39203)
- `grasp.mug_r2.v2`
- `place.mat_measure.v1`
- `verifier.holding_g1.v1`, `verifier.upright_g3.v1`, `verifier.placed_g5.v1`
- `policy.vla_n17_150k.v1`
- `stop.vla_proprio.v1`
- `recover.mug_near_mat.v1`, `recover.mug_on_table.v4`, two aborts

Alternatives are kept with their status:
- `grasp.mug_base.v2` is admitted.
- r2.v1 / base.v1 and `perception.sam3.v1` are retired.
- `place.mat_open.v1` is rejected (R2 34/50, base 44/50).
- The GT verifiers, the GT stop and `pipeline.pour_water.v0` are admitted but not deployable.

## Impact example: G5 13.5 → 12 mm
| Job | Rerun | n |
|---|---|---:|
| place.mat_measure.v1 | m13_dep_r2 (3550–3599) | 50 |
| recover.mug_near_mat.v1 | m13_dep_r2 (same run) | – |
| recover.mug_on_table.v4 | m14_fresh_r2 (3650–3699) | 50 |
| pipeline.pour_water.v1 | m15_fresh (4100–4149) | 50 |

That is 150 episodes, about 5 h. The G5 decision is still open. Recommendation: keep 13.5 mm for M3 and decide together with M3's verification runs.

## Notes
- The registry copy used by the smoke (`runs/m2/registry.json`, md5 `05ea6e83`) differs from the final one (`e0ec9c8d`) in one diagnostic field. `perception.sam3.v1`'s R3-E blind count was corrected from 16/49 to 13/49 (R2 arm). No config, status or pin changed.
- Runs: `var/runs/m2/` (`chain_m2.sh`, `arms_smoke.txt`, `m2_smoke/`); local copies in `data/`.
