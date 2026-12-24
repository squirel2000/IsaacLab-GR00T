# place.tray.sata_cable
<!-- card:gen:header -->
Kind: place

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| place.tray.sata_cable.v1 | admitted | True | 1100-1119, 2200-2239 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| out | COUPLED_WITH | pick.pouch.sata_cable | "in-hand pouch pose: the tripod holds the 41 mm side; the bag hangs 119 mm long" |
| out | VERIFIED_BY | verifier.pouch_carry_gt | "M3a drop monitor during the carry" |
| out | VERIFIED_BY | verifier.pouch_in_tray_gt | "M3a tray gate after the place leave" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-10)

## Judging
Success is the pouch inside the tray: pouch-centre Chebyshev distance to the tray centre <= 60.5 mm at the end. The SATA bag (41 x 119 x 13.5 mm) hangs from the tripod by its short side, so it crosses the wall long side down; the S1 / S3 successes end <= 23.8 mm from the centre and the tray check reads <= 20.7 mm after the place leave [ev:packing_sata_s3] [ev:packing_pouch_signals_s1].

## Flow
Q-Latch's place unchanged (place.tray): after the pick's leave, carry at >= 8 cm above the place target and hold 30 steps, descend vertically to the target (tripod midpoint about 2.2 cm above the tray floor), open to the release pattern (tripod t 0.30) and leave 15 cm up; paced at <= 5 mm and 3 deg per step [ev:packing_sata_s3].

## Verified parameters
<!-- card:gen:params -->
Version: place.tray.sata_cable.v1

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.05 |
| config | approach_min_dz_m | 0.04 |
| config | carry_hold_steps | 30 |
| config | carry_min_dz_m | 0.08 |
| config | leave_dz_m | 0.15 |
| config | pace | {"max_step_deg": 3.0, "max_step_m": 0.005} |
| config | phase | "right_tray_sata_cable_place (gr00t_script SKILLS)" |
| config | pouch | "sata_cable" |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry --pick_hover" |
| config | target_rel_pose_plate | {"euler_xyz_deg": [-90.862, 35.855, -9.245], "pos_m": [-0.09415, 0.00458, 0.17549]} |
<!-- /card:gen:params -->
Only the target pose and the release pattern differ from place.tray (gr00t_script SKILLS right_tray_sata_cable_place). Both S1 failures were pick failures (dropped in the carry), not place failures [ev:packing_sata_s1].

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- No place failure so far. The two S1 drops in the carry came from a pad-on-pouch pick (pick.pouch.sata_cable v1) and were flagged by the carry check [ev:packing_sata_s1] [ev:packing_pouch_signals_s1].

## Typical cost
Part of the pick-and-place episode: about 674 env steps median (max 833 of the 900-step limit) and about 172 s wall per episode on the RTX 4090 (one env, cameras on). No LLM tokens.

## Evidence
<!-- card:gen:evidence -->
### place.tray.sata_cable.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_s1 | dev | "1100-1119" | 18/20 | False | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/SUMMARY.md |
| packing_sata_s3 | dev | [1112, 1115, 2220, 2221, 2222, 2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2232, 2233, 2234, 2235, 2236, 2237, 2238, 2239] | 22/22 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/sata_fix/SUMMARY.md |
| packing_sata_s4 | dev | "2200-2219" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |
<!-- /card:gen:evidence -->
