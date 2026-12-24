# place.tray.tie_bag
<!-- card:gen:header -->
Kind: place

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| place.tray.tie_bag.v1 | admitted | True | 1200-1219, 2300-2319 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| out | COUPLED_WITH | pick.pouch.tie_bag | "in-hand pouch pose: the film bag sags around the pinch and lands up to 42 mm off centre" |
| out | VERIFIED_BY | verifier.pouch_carry_gt | "M3a drop monitor during the carry" |
| out | VERIFIED_BY | verifier.pouch_in_tray_gt | "M3a tray gate after the place leave" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-10)

## Judging
Success is the pouch inside the tray: pouch-centre Chebyshev distance to the tray centre <= 60.5 mm at the end. The cable-tie bag is a 73 x 109 mm film (3.5 mm thick) that sags around the pinch; it lands up to 42.1 mm from the centre (S1), the closest of the three pouches to the 60.5 mm limit, and the tray check reads <= 41.1 mm after the place leave [ev:packing_tie_s1] [ev:packing_pouch_signals_s1].

## Flow
Q-Latch's place unchanged (place.tray): carry at >= 8 cm above the place target with a 30-step hold, vertical descent to the target (pinch midpoint about 3 cm above the tray floor), open to the release pattern (pinch t 0.17), leave 15 cm up; paced at <= 5 mm and 3 deg per step [ev:packing_tie_s1].

## Verified parameters
<!-- card:gen:params -->
Version: place.tray.tie_bag.v1

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.05 |
| config | approach_min_dz_m | 0.04 |
| config | carry_hold_steps | 30 |
| config | carry_min_dz_m | 0.08 |
| config | leave_dz_m | 0.15 |
| config | pace | {"max_step_deg": 3.0, "max_step_m": 0.005} |
| config | phase | "right_tray_tie_bag_place (gr00t_script SKILLS)" |
| config | pouch | "tie_bag" |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry" |
| config | target_rel_pose_plate | {"euler_xyz_deg": [-104.858, 37.741, -9.369], "pos_m": [-0.0804, 0.0061, 0.1826]} |
<!-- /card:gen:params -->
Only the target pose and the release pattern differ from place.tray (gr00t_script SKILLS right_tray_tie_bag_place).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- No failure so far. The film's carry signal is the largest of the three pouches (wrist-pouch height growth up to 23.8 mm while held, threshold 30 mm): the hanging film stretches; watch false drops in the carry check [ev:packing_pouch_signals_s1].

## Typical cost
Part of the pick-and-place episode: about 613 env steps median (max 724) and about 159 s wall per episode on the RTX 4090. No LLM tokens.

## Evidence
<!-- card:gen:evidence -->
### place.tray.tie_bag.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_tie_s1 | dev | "1200-1219" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/SUMMARY.md |
| packing_tie_s4 | dev | "2300-2319" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |
<!-- /card:gen:evidence -->
