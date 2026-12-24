# pick.pouch.sata_cable
<!-- card:gen:header -->
Kind: grasp

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| pick.pouch.sata_cable.v1 | retired | True | 1100-1119 | — |
| pick.pouch.sata_cable.v2 | admitted | True | 1100-1119, 2200-2239 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | COUPLED_WITH | place.tray.sata_cable | "in-hand pouch pose: the tripod holds the 41 mm side; the bag hangs 119 mm long" |
| out | VERIFIED_BY | verifier.pouch_lift_gt | "M3a hold check (pouch rise at wrist +5 cm)" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-10)

## Judging
Success is the pouch ending in the tray (Chebyshev distance to the tray centre <= 60.5 mm). For the pick: the bag rises with the hand (hold-check rise >= 10 mm; S1 / S3 successes >= 45.5 mm [ev:packing_pouch_signals_s1], S4 under pose error >= 34.8 mm [ev:packing_sata_s4]) and stays in the tripod through the carry (wrist-pouch height growth < 30 mm; successes <= 10.2 mm) [ev:packing_pouch_signals_s1]. The deciding quantity is the finger-pad side clearance on the open-hand descent: the inner edge of each env pad box (index, middle, thumb; the only bodies that touch a pouch) minus the pouch half width (20.5 mm), while the pad bottom is below the pouch top + 5 mm. S1: the two failures -11.8 / +0.8 mm, successes >= 4.8 mm [ev:packing_sata_s1]. With the hover the descent is vertical, and a pad landing on the edge still pinches (S4: -1.7..-0.1 mm, all lifted) [ev:packing_sata_s4]; the S1 failures were a lagging rotated descent sweeping a pad over the 13.5 mm bag.

## Flow
From the pouch pose (x = short axis = pinch axis): approach 12 cm above the target, hover 3 cm above the target and hold 30 steps so the wrist catches up, descend slowly with the open tripod (t 0.30), close index + middle against the thumb (t 0.565) with the pinch dwell, leave 8 cm up, hand over to place.tray.sata_cable. motion_select previews grasp yaw +-30 deg x path offline (Pink IK) and keeps only grasps whose pads clear the pouch side by >= 3 mm (verify/pad_clearance.py: URDF hand FK on the commanded arm and hand joints) [ev:packing_sata_s2_offline] [ev:packing_sata_s3].

## Verified parameters
<!-- card:gen:params -->
Version: pick.pouch.sata_cable.v2

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.12 |
| config | leave_dz_m | 0.08 |
| config | open_t | 0.3 |
| config | pad_gate | "motion_select keeps a grasp only when every finger pad's inner edge stays >= 3 mm outside the pouch's short side while the pad is below the pouch top + 5 mm (verify/pad_clearance.py)" |
| config | phase | "right_sata_cable_tripod (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)" |
| config | pick_hover | "hover + 30-step hold 3 cm above max(pre-target, target), then the slow descent" |
| config | pinch | "pouch_tripod(t): index / middle t, ring / pinky 1.6, thumb pitch 0.4 t, thumb yaw 1.27; open pattern t 0.30 (open_t; collector 0.38)" |
| config | pinch_t | 0.565 |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry --pick_hover" |
| config | target_rel_pose | {"euler_xyz_deg": [-90.862, 35.855, -9.245], "pos_m": [-0.0972, 0.00628, 0.14847]} |
<!-- /card:gen:params -->
Planar perceived-pose tolerance: dx, dy +-15 mm and yaw +-10 deg, 20/20 with the first pick, no check fired; the pad gate saw only the believed pose [ev:packing_sata_s4]. Offline the gate leaves 1 of 300 sampled layouts unreachable (joint1 margin 0.027 rad) [ev:packing_sata_s2_offline].

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| pick.pouch.sata_cable.v1 | retired | Collector tripod as on Q-Latch (M2.3c flags). Retired by v2: on far-right layouts the rotated grasp's descent swept a finger pad onto the thick pouch (S1 1112 / 1115). |

CAN_RECOVER: —
<!-- /card:gen:history -->
- Pad onto the bag on far-right layouts turned about +22 deg (S1 1112 / 1115): near the right joint1 lower limit motion_select chose a rotated grasp whose descent lagged up to 35 mm, and the index pad landed on the 13.5 mm bag (tipped it up) or scraped its side; both slipped out in the carry [ev:packing_sata_s1]. Fix: hover + open 0.30 + pad gate >= 3 mm; both succeed, fresh 20/20, sim pad clearance >= 7.6 mm [ev:packing_sata_s3].
- The offline gate is conservative: it predicted < 3 mm true clearance for |dx| >= 10.7 mm, yet the vertical descent pinched from -1.7 mm [ev:packing_sata_s4]. Keep the 3 mm gate for the planned (believed) pose only.

## Typical cost
About 674 env steps median (max 833 of the 900-step limit; the hover adds about 60) and about 172 s wall per episode on the RTX 4090 (one env, cameras on). The pad gate adds the hand FK to each offline preview (well under 1 s). No LLM tokens.

## Evidence
<!-- card:gen:evidence -->
### pick.pouch.sata_cable.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_s1 | dev | "1100-1119" | 18/20 | False | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/SUMMARY.md |

### pick.pouch.sata_cable.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_s2_offline | dev | "1100-1119" | 20/20 | True | reproduces both S1 failures, then clears every S1 layout | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/sata_descent/offline_gate.json |
| packing_sata_s3 | dev | [1112, 1115, 2220, 2221, 2222, 2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2232, 2233, 2234, 2235, 2236, 2237, 2238, 2239] | 22/22 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/sata_fix/SUMMARY.md |
| packing_sata_s4 | dev | "2200-2219" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |
<!-- /card:gen:evidence -->
