# pick.pouch.tie_bag
<!-- card:gen:header -->
Kind: grasp

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| pick.pouch.tie_bag.v1 | admitted | True | 1200-1219, 2300-2319 | 6300-6449 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | COUPLED_WITH | place.tray.tie_bag | "in-hand pouch pose: the film bag sags around the pinch and lands up to 42 mm off centre" |
| out | VERIFIED_BY | verifier.pouch_lift_gt | "M3a hold check (pouch rise at wrist +5 cm)" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-25)

## Judging
Success is the pouch ending in the tray (Chebyshev distance to the tray centre <= 60.5 mm). For the pick: the bag rises with the hand (hold-check rise >= 10 mm; tie-bag successes >= 39.2 mm) and stays pinched through the carry (wrist-pouch height growth < 30 mm; successes <= 23.8 mm, the film stretches as it hangs) [ev:packing_pouch_signals_s1]. The bag is a 73 x 109 mm film, 3.5 mm thick: unlike the SATA bag, a finger pad landing on it does not push it away (true pad side clearance down to -12.8 mm in S4, all lifted) [ev:packing_tie_s4].

## Flow
From the pouch pose (node centroid, planar-PCA yaw, x along the short axis): approach 12 cm above the target, pre-target 1.5 cm above it with the open pattern (pinch t 0.17), descend, close (t 0.532, the collector value) with the pinch dwell, leave 8 cm up, hand over to place.tray.tie_bag. motion_select previews grasp yaw +-30 deg x path per episode (Q-Latch M2.3c flags, no pouch-specific change) [ev:packing_tie_s1]. Beside the tray the five fingertips must also stay >= 5 mm from the perceived tray wall over the descent and the pinch. When the plain grasp does not, motion_select moves it along the bag in 4 mm steps up to 16 mm, then turns it 10 deg and moves it; larger turns come unmoved, and moved only when nothing else keeps 2 mm. The place moves back by the same shift, so the bag lands on the same spot [ev:packing_tray_gap_offline] [ev:packing_sata_shift_sweep]. The tie-bag limit comes from the +-15 mm pose tolerance [ev:packing_tie_s4]; the shift itself has not run on this bag.

## Verified parameters
<!-- card:gen:params -->
Version: pick.pouch.tie_bag.v1

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.12 |
| config | leave_dz_m | 0.08 |
| config | phase | "right_tie_bag_pinch (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)" |
| config | pinch | "pouch_pinch(t): index 1.6 t, middle / ring / pinky 1.6, thumb pitch 0.58 t, thumb yaw 1.0; open pattern t 0.17" |
| config | pinch_t | 0.532 |
| config | pre_target_dz_m | 0.015 |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry" |
| config | target_rel_pose | {"euler_xyz_deg": [-104.858, 37.741, -9.369], "pos_m": [-0.08782, 0.00654, 0.15217]} |
| config | tray_gate | "motion_select keeps the five fingertips >= 5 mm from the perceived tray wall over descent and pinch; else it moves the grasp along the bag in 4 mm steps, up to 16 mm, then turns it by 10 deg and moves it (larger turns are moved only when nothing else keeps 2 mm); the place moves back by the same shift (verify/packing_reach.py, runtime/motion_variants.py)" |
<!-- /card:gen:params -->
Planar perceived-pose tolerance: dx, dy +-15 mm and yaw +-10 deg, 20/20 with the first pick, no check fired [ev:packing_tie_s4]. No pad-clearance gate: the film tolerates pads on it.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- No failure in S1 (20/20) or S4 (20/20) [ev:packing_tie_s1] [ev:packing_tie_s4].
- The carry signal is the closest of the three pouches to its threshold (23.8 of 30 mm): if a carry false drop appears, check the stretched-film growth first [ev:packing_pouch_signals_s1]. On Isaac Lab 3.1 the largest growth of a placed bag was 31.2 mm (6447), above the threshold; it landed 13 mm from the tray centre [ev:packing_v3_admission_lab31].
- Bags that leave the closed hand while it is lowered over the tray (6409, 6429, 6432, 6447: 4 of 50, slides 36-44 mm): the slide starts in the carry and lets go in the descent; all landed in the tray, unseen by any check [ev:packing_v3_admission_lab31]. Not fixed; a slower start of the descent or a deeper pinch is untested.
- M1.4 raw collector (2/4: a joint1 limit and a carry drop) is fixed by the Q-Latch motion (motion select, paced carry with hold).

## Typical cost
About 613 env steps median (max 724 of the 900-step limit; S4 558-658) and about 160 s wall per episode on the RTX 4090 (one env, cameras on). No LLM tokens.

## Evidence
<!-- card:gen:evidence -->
### pick.pouch.tie_bag.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_tie_s1 | dev | "1200-1219" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/SUMMARY.md |
| packing_tie_s4 | dev | "2300-2319" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
<!-- /card:gen:evidence -->
