# M1-4: mug_on_table recovery (design)

Claude, 2026-11-21.

## Failure state
`inject_failure(kind="mug_on_table")`: the mug stays upright near its start, pushed 1–2.5 cm and turned ±15°.
This is a VLA pick that did not lift. The rng is `30000 + seed`.

## Prior evidence (all GT-gated, before R3-F/G and M1-3)
- v1 (VLA pick + VLA place): 16/20.
- v3 (code skill, GT check() gates): 25/30 on fresh 3300–3329, so rejected.
- v2 (skill_pick + skill_place) was never verified.

## Candidate
`recover.mug_on_table.v4` is the same program as `recover.mug_near_mat.v1`, the one M1-3 admitted at 49+49:
release → estimate → skill_pick → shake_check → skill_place → pour.

- skill_pick already targets the perceived mug pose, so nothing in it is specific to the mat.
- All decisions use `--deploy_verifiers` with every R3-F/G flag on, place_mode measure.

## Steps (ASPIRE: diagnose → attribute fixes → fresh-seed confirmation)
1. Smoke: seeds 3600–3603 with the base and R2 grasps. Check that the injection, video and verifier logs look sane.
2. Diagnose: 3600–3649, base and R2. Classify every failure by stage (estimate / pick / lift / place / pour). If a failure is a kinematic limit, label it and do not chase it.
3. Fix: one change per failure cause, each with a unit test, and rerun only the seeds it affects.
4. Confirm on fresh seeds 3650–3699, base and R2.
   - Gate: ≥45/50 for each grasp, with no GT read in any decision.
   - Admit v4 in the library only after the gate passes.
