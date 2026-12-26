# pick.pouch.sata_cable
<!-- card:gen:header -->
Kind: grasp

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| pick.pouch.sata_cable.v1 | retired | True | 1100-1119 | — |
| pick.pouch.sata_cable.v2 | admitted | True | 1100-1119, 2200-2239, 8110-8121 | 6300-6449 |
| pick.pouch.sata_cable.v3 | admitted | True | 8110-8121, 8130-8149, 8210-8213 | 6450-6549 |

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

Review: reviewed (Ting-Ying, 2026-12-26)

## Judging
Success is the pouch ending in the tray (Chebyshev distance to the tray centre <= 60.5 mm). For the pick: the bag rises with the hand (hold-check rise >= 10 mm; S1 / S3 successes >= 45.5 mm [ev:packing_pouch_signals_s1], S4 under pose error >= 34.8 mm [ev:packing_sata_s4]) and stays in the tripod through the carry (wrist-pouch height growth < 30 mm; successes <= 10.2 mm) [ev:packing_pouch_signals_s1]. The deciding quantity is the finger-pad side clearance on the open-hand descent: the inner edge of each env pad box (index, middle, thumb; the only bodies that touch a pouch) minus the pouch half width (20.5 mm), while the pad bottom is below the pouch top + 5 mm. S1: the two failures -11.8 / +0.8 mm, successes >= 4.8 mm [ev:packing_sata_s1]. With the hover the descent is vertical, and a pad landing on the edge still pinches (S4: -1.7..-0.1 mm, all lifted) [ev:packing_sata_s4]; the S1 failures were a lagging rotated descent sweeping a pad over the 13.5 mm bag.

## Flow
From the pouch pose (x = short axis = pinch axis): approach 12 cm above the target, hover 3 cm above the target and hold 30 steps so the wrist catches up, descend slowly with the open tripod (t 0.30), close index + middle against the thumb (t 0.53; v2 0.565) with the pinch dwell, leave 8 cm up, hand over to place.tray.sata_cable. motion_select previews grasp yaw +-30 deg x path offline (Pink IK) and keeps only grasps whose pads clear the pouch side by >= 3 mm (verify/pad_clearance.py: URDF hand FK on the commanded arm and hand joints) [ev:packing_sata_s2_offline] [ev:packing_sata_s3]. Beside the tray the five fingertips must also stay >= 5 mm from the perceived tray wall over the descent and the pinch. When the plain grasp does not, motion_select moves it along the bag in 4 mm steps up to 28 mm, then turns it 10 deg and moves it; larger turns come unmoved, and moved only when nothing else keeps 2 mm. The place moves back by the same shift, so the bag lands on the same spot [ev:packing_tray_gap_offline] [ev:packing_sata_shift_sweep]. A dropped bag with one end on the tray wall is higher and sloped: the hand goes to the perceived height, and a grasp moved along the bag follows the slope [ev:packing_sata_lean_offline].

## Verified parameters
<!-- card:gen:params -->
Version: pick.pouch.sata_cable.v3

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.12 |
| config | lean | "bag leaning on the tray wall: the hand goes to the perceived height (perception.pouch_sam3.v2), a grasp moved along the bag follows its slope; the place is unchanged (runtime/motion_variants.py)" |
| config | leave_dz_m | 0.08 |
| config | open_t | 0.3 |
| config | pad_gate | "motion_select keeps a grasp only when every finger pad's inner edge stays >= 3 mm outside the pouch's short side while the pad is below the pouch top + 5 mm (verify/pad_clearance.py)" |
| config | phase | "right_sata_cable_tripod (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)" |
| config | pick_hover | "hover + 30-step hold 3 cm above max(pre-target, target), then the slow descent" |
| config | pinch | "pouch_tripod(t): index / middle t, ring / pinky 1.6, thumb pitch 0.4 t, thumb yaw 1.27; open pattern t 0.30 (open_t; collector 0.38)" |
| config | pinch_t | 0.53 |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry --pick_hover" |
| config | target_rel_pose | {"euler_xyz_deg": [-90.862, 35.855, -9.245], "pos_m": [-0.0972, 0.00628, 0.14847]} |
| config | tray_gate | "motion_select keeps the five fingertips >= 5 mm from the perceived tray wall over descent and pinch; else it moves the grasp along the bag in 4 mm steps, up to 28 mm, then turns it by 10 deg and moves it (larger turns are moved only when nothing else keeps 2 mm); the place moves back by the same shift (verify/packing_reach.py, runtime/motion_variants.py)" |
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
- Re-pick beside the tray slips: a fingertip comes down on the 20 mm tray wall or sweeps into it while closing, the hand is pushed 2-4 mm and the tripod closes off its place. 9 of 10 bad re-picks touched the wall. On Isaac Lab 3.0 the same grasps held, on 3.1 5 of 13 went bad. Fix: the tray gap over descent AND pinch (the descent alone misses the sweep); no plan on the wall in 88 re-planned picks (21 before) [ev:packing_tray_gap_offline], 12/12 with every fault recovered [ev:packing_tray_gap_sim].
- A grasp turned >= 20 deg and moved >= 16 mm pivots the bag in the hand (17-107 deg, 9 of 9 over 15 deg; 8116 fell out): the thumb no longer faces the two fingers. Moved only, or turned 10 deg and moved, it turns 4-26 deg [ev:packing_sata_shift_sweep]. Known limit: some spots leave only that grasp (6366 was one, and held) [ev:packing_v3_admission_lab31].
- The lift is not checked: with the grasp turned -10 deg and moved -24 mm (8113) the index tip brushes the top of the tray wall about 10 mm up; the bag slid about 20 mm in the hand and held in 3 of 3 runs.
- v2: bags left the closed hand while it was lowered over the tray (6366, 6378, 6382, 6387: 4 of 50, slides 29-65 mm; all landed in it, unseen by any check) [ev:packing_v3_admission_lab31]. Cause: at t 0.565 the 59 mm of film between the pads is pushed into an arch; the thumb pad faces 29 deg upward, so the arch creeps up its face and jumps off the top. Not the motion: a slower carry or descent does not help. Fix in v3: t 0.53. All 50 picks replayed offline: max slide 39.6 -> 5.9 mm [ev:packing_sata_early_slide_offline]; the 8 worst seeds in simulation: 64.7 -> 5.9 mm [ev:packing_sata_early_slide_sim]; 50 fresh seeds: max 4.1 mm [ev:packing_v4_admission_lab31]. Keep t within 0.515-0.545: 0.555 still slides 37 mm, 0.495 up to 86 mm.
- A dropped bag can rest with one end on the tray wall, its middle about 15 mm higher than when it lies flat. Planned at the flat height the pinch holds only its lower edge; the bag turned 86 deg while it was lowered and fell outside the tray (8121) [ev:packing_v4_faults_lab31]. Fix: the height and slope from the perceived bag and tray (perception.pouch_sam3.v2); the hand went 8-14 mm higher in the 4 recorded cases, max slide 5.2 mm [ev:packing_sata_lean_offline]; in simulation 4 leaning bags with it, none lost, max slide 4.3 mm; 4 without it, one lost, 4.5-44 mm [ev:packing_sata_lean_sim].
- Never raise the hand "to be safe": on a flat bag 5 mm too high loses 2 of 20, 9 mm 15 of 20 [ev:packing_sata_lean_offline]. Known limit: when only the film end or the long side rests against the wall (middle 3-10 mm up) the bag is planned as flat; v3 held it all 8 times, max slide 16 mm (8141).
- The slide depends on the simulator's friction: with a tenfold smaller friction_epsilon both closures hold in the replay (50 picks, max 5.9 mm at 0.565, 2.9 mm at 0.53). Measure it again on the real hand.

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
| packing_sata_shift_sweep | dev | "8110,8112,8114,8115,8117-8119,8121" | 11/24 | False | comparison: the bag turns <= 15 deg in the hand from the lift to the release (no admission gate) | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_tray_gap_offline | dev | "8110-8121" | 88/88 | True | reproduces the fingertips on the tray wall, then no plan with a true gap under 2 mm | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_tray_gap_sim | dev | "8110-8121" | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |

### pick.pouch.sata_cable.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_early_slide_offline | rerun | "6350-6399" | 50/50 | True | reproduces the early slides, then no bag slides more than 15 mm before the release | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_sata_early_slide_sim | rerun | "6363,6366,6378,6381,6382,6387,6392,6398" | 8/8 | True | no bag slides more than 15 mm before the release | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_sata_lean_offline | dev | "8112,8118,8121" | 4/4 | True | reproduces 8121, then no bag slides more than 15 mm, also with the height 3 mm off | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_sata_lean_sim | dev | "8110-8121,8130-8149" | 31/32 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_v4_admission_lab31 | admission | "6450-6549" | 100/100 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v4/SUMMARY.md |
| packing_v4_faults_lab31 | dev | "8110-8121,8210-8213" | 15/16 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
<!-- /card:gen:evidence -->
