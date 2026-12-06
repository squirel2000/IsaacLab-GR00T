# M1-4: mug_on_table recovery

Claude, 2026-11-21.

## Result
`recover.mug_on_table.v4` reuses the M1-3 program unchanged (release → estimate → skill_pick → shake_check → skill_place → pour).
Settings: `--deploy_verifiers` with all R3-F/G flags, place_mode measure, DR on, GUI and recording.

| Arm | Seeds | Success /50 | Mug–mat median / max (mm) | Failures |
|---|---|---:|---|---|
| Diagnose, base grasp | 3600–3649 | **50** | 6.0 / 13.8 | none |
| Diagnose, R2 grasp | 3600–3649 | **50** | 7.8 / 13.8 | none |
| Fresh, base grasp | 3650–3699 | **47** | 6.0 / — | 3659 pour stage, 3678 base-grasp range, 3685 kinematic limit |
| Fresh, R2 grasp | 3650–3699 | **48** (47 on first run) | 8.1 / — | 3659 pour stage, 3685 kinematic limit |

- Gate (≥45/50 per grasp on fresh seeds, no GT in any decision): **PASS**.
- All 4,416 verifier decisions in the 200 episodes were `perception_proprio_only`.
- Because the diagnosis set had no failures, v4 was taken unchanged to the fresh seeds.

## Failures on the fresh seeds (each classified)
| Seed | Grasp | Stage | Cause | Action |
|---|---|---|---|---|
| 3685 | both | pick | **Kinematic limit.** Mug yaw −44°. Left joint1 sits at its hard limit (80°) at the pre-approach seed, the approach is 29–31 mm off, and the reseed is refused. | Labeled, not chased. |
| 3659 | both | pour | The mug recovery succeeded (GT 3.6 mm from the mat, perceived placed) and pour() ran, but the task did not complete. pour() still uses GT bottle and cabinet poses. | Outside M1-4. Recorded for M1-5. |
| 3674 | R2 | verify | After place, the forearm still covered the mug. An upright mug fit a circle fraction of 0.49, then 0.55 after the 4 cm extra step. So no retry ran; the mug was 24 mm off and the pour gate correctly refused. | **Fixed** (below). |
| 3678 | base | pick | Mug yaw 40.6°. The base grasp closed beside the mug (rise 0). A re-pick at the same pose missed again (v5). In a v6 rerun, the first grasp held but tilted the mug 22° in hand, and it landed 56–65 mm off and leaning 28°. Perception refused to pour, which is the correct and safe outcome. The R2 grasp succeeds on this seed twice. | **Range limit of the base grasp at extreme yaw.** The R2 grasp is the one to deploy. v5 and v6 were rejected and the rotated-grasp code was removed (its branch never ran, so it is unverified). |

## Fix: park for the second upright look (recovery/repair.py `_park_view`)
- When G3-post upright is not confirmed, the second look no longer uses the 4 cm clearance step. Instead the hand runs `safe_backoff` to above the pre-approach (reset) hand position, then drops to it. This is where the reset estimate saw the mug unobstructed.
- Without a recorded seed (reach_guard off), it falls back to the old extra step.
- Test: `test_unconfirmed_upright_parks_at_reach_seed`. 275 tests pass locally.
- Rerun of 3674 R2: parked, upright confirmed, retry from 22 mm to 7.7 mm, **success** (v5 run). Repeated with v4 and the final recovery/repair.py (`m14final_fix3674_r2`): parked, retry 22 → 7.7 mm, **success**.
- Scope: the rule runs only when G3-post upright is unconfirmed. Across all 239 G3-post decisions in the four arms, that was only 3674. The lowest confirmed fraction elsewhere was 0.70. No other episode changes.

## What M1-4 adds to M1
mug_on_table is now recovered with the same perception-gated program as mug_near_mat. There are no new thresholds, only the parked second look.

Remaining GT dependencies, unchanged from M1-3:
- the VLA stop conditions (M1-5);
- the pour() bottle and cabinet poses;
- the harness metrics.

## Provenance
- Runs: `var/runs/m1_4/`: `m14_{base,r2}` (diagnose), `m14f_{base,r2}` (fresh), `m14v5_fix3674_r2`, `m14v5_fix3678_base`, `m14v6_fix3678_{base,r2}`, `m14final_fix3674_r2`.
- Local copies without videos: `diag/`.
- Source hashes:
  - `source_sha256.txt` covers the diagnose and fresh runs (pre-fix recovery/repair.py 033d7330…).
  - `final_source_sha256.txt` covers the final recovery/repair.py (ab451c4f…).
- Library: `lib_base_m14.json`. v4 is admitted; v5 and v6 are rejected.
