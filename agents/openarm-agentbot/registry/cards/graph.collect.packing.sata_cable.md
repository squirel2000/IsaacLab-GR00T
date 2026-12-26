# graph.collect.packing.sata_cable
<!-- card:gen:header -->
Kind: graph

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| graph.collect.packing.sata_cable.v1 | candidate | False | 2200-2219 | — |
| graph.collect.packing.sata_cable.v2 | admitted | True | 3600-3607, 3620-3621, 3630-3631, 3640-3641, 3650-3651, 3700-3707, 3720-3721, 3730-3731, 3740-3741, 3750-3751 | 9100-9299 |
| graph.collect.packing.sata_cable.v3 | admitted | True | 6030-6031, 6040-6043, 6050, 6130-6131, 6140-6143, 6150, 6230-6231, 6240-6243, 6250, 8110-8121 | 6300-6449, 9500-9649, 9800-9949 |
| graph.collect.packing.sata_cable.v4 | admitted | True | 8110-8121, 8130-8149, 8210-8213 | 6450-6549 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-26)

## Judging
Success = the bag ends in the tray (Chebyshev distance to the tray centre < 60.5 mm, 0-50 mm above the floor). Every node outcome is also scored against the simulator (analyze_perceived.py): a hold 'held' is wrong if the bag did not rise, 'lost' is wrong while the bag is still on the table. Admission gate: >= 48/50 per pouch on fresh seeds with frozen code AND every decision right; round 1 met the rate (SATA 49/50) but not the decision clause [ev:packing_pouch_admission]; round 2 met both (49/50, every decision right) and its views replay with 0 changes under the later tray memory, so SATA keeps that admission [ev:packing_pouch_admission_r2] [ev:packing_pouch_s8r2_offline].

v3 (head + right wrist camera in the hold and carry checks, verifier.pouch_in_hand.v1): admitted on Isaac Lab 3.0 with 50/50, every decision right [ev:packing_v3_admission_r3]; on Isaac Lab 3.1, with the tray gap in the pick, 50/50, every decision right [ev:packing_v3_admission_lab31].

v4 = v3 with pick.pouch.sata_cable.v3 (closure 0.53): the bag stays in the closed hand until the release. Fresh seeds 6450-6499 on Isaac Lab 3.1: 50/50, all with the first pick, every decision right, max slide in the hand 4.1 mm [ev:packing_v4_admission_lab31]. Fault seeds: 11 of 12 with the admission code (8121 lost) [ev:packing_v4_faults_lab31]; 31 of 32 with the height of a leaning bag (8146: the bag fell onto the tie bag and was not found, known limit of perception.pouch_sam3), which leaves the plans of the 50 admission picks unchanged [ev:packing_sata_lean_sim] [ev:packing_sata_lean_offline].

## Flow
plan (one head-camera look, perception.pouch_sam3.v2 -> pouch + tray poses) -> if no bag: relook (open hand, home pose (0.10, -0.32, 0.85), look again; still none -> end_lost) -> pick (pick.pouch.sata_cable.v2) -> hold_check (is the bag still lying where it was, also as a piece cut short by the hand: missed -> re-pick) -> carry (dropped = seen lying on the table in two looks in a row) -> place (place.tray.sata_cable.v1) -> home -> tray_gate (in_tray -> done; outside -> re-pick). Recovery: up to 3 picks and 2 places; a drop into the tray ends done; a bag not found ends lost. Only the head camera's RGB-D and its nominal pose are inputs; the simulator poses are logged for scoring only [ev:packing_pouch_s7].

## Verified parameters
<!-- card:gen:params -->
Version: graph.collect.packing.sata_cable.v4

| Section | Key | Value |
| --- | --- | --- |
| artifact | graph | "registry/graph_collect_packing_sata_cable_v4.json" |
| artifact | md5 | "6d1aefb214a28f0397201f9c77e6d99d" |
<!-- /card:gen:params -->
14 nodes, 23 edges (graph v2 + relook). Budget MAX_PICK_ATTEMPTS 3, MAX_PLACE_ATTEMPTS 2, max 2400 env steps. Runner flags: --pick_hover --pinch_dwell --motion_select --paced --place_clearance --place_carry --perception sam3 (SAM3 server :8114).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- Place 15 cm off beside / onto the Q-Latch: the bag was discarded as the Q-Latch -> repick lost (S7 3650 / 3651); fixed by the larger-than-other rule, both re-picked and placed in round 2 [ev:packing_pouch_s7_offline] [ev:packing_pouch_s7_r2].
- Bag lying <= ~11 cm in front of the tray inside its y span: the index / middle fingers land on the tray's near wall and miss (S8 9109; 1 of 238 SATA / tie picks). The hold check now reads the hand-cut bag as missed and the budget runs out with every decision right; fixed in the pick: the fingertips keep 5 mm from the tray wall, the grasp moves along the bag [ev:packing_pouch_admission] [ev:packing_pouch_s8_confirm] [ev:packing_tray_gap_offline] [ev:packing_tray_gap_sim].
- A drop or miss under the moving arm reads carried / held; the tray gate catches it (one wasted place) [ev:packing_pouch_s7]. v3 on Isaac Lab 3.1: a hand opened in the carry is not seen by the carry check (the arm hides the bag, the wrist is unsure), the tray gate finds the bag outside and it is picked again [ev:packing_tray_gap_sim].
- v3: 4 of 50 bags left the closed hand while it was lowered over the tray (6366, 6378, 6382, 6387); all landed in it [ev:packing_v3_admission_lab31]. Fixed in v4 by the pick (cause and fix: pick.pouch.sata_cable): 0 of 50 [ev:packing_v4_admission_lab31].
- v4: a dropped bag that leaned on the tray wall was re-picked by its lower edge and fell outside the tray; the third pick was not reached, the budget of 2 places was used up (8121) [ev:packing_v4_faults_lab31]. Fixed in the perceived height (cause and fix: pick.pouch.sata_cable) [ev:packing_sata_lean_sim].

## Typical cost
S8 round 1 SATA: wall median 181 s per nominal episode, 644-809 env steps for first-time successes; with recovery 1149-1508 steps; SAM3 ~0.4 s per look; no LLM tokens [ev:packing_pouch_admission].

## Evidence
<!-- card:gen:evidence -->
### graph.collect.packing.sata_cable.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_s4 | dev | "2200-2219" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |

### graph.collect.packing.sata_cable.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_pouch_admission | admission | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 98/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/SUMMARY.md |
| packing_pouch_admission_r2 | admission | [9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 99/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/SUMMARY.md |
| packing_pouch_s7 | dev | [3600, 3601, 3602, 3603, 3604, 3605, 3606, 3607, 3620, 3621, 3630, 3631, 3640, 3641, 3650, 3651, 3700, 3701, 3702, 3703, 3704, 3705, 3706, 3707, 3720, 3721, 3730, 3731, 3740, 3741, 3750, 3751] | 28/32 | False | every fault recovered, nominal all | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/SUMMARY.md |
| packing_pouch_s7_offline | dev | "2200-2219, 2300-2319, 3200-3481, 3600-3751" | 1759/1759 | True | reproduces the S7 failures, then fixes them with no other decision or plan pose change | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/relook_check.py |
| packing_pouch_s7_r2 | dev | [3650, 3651, 3701, 3750, 3751] | 4/5 | False | every round-1 failure recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/round2/SUMMARY.md |
| packing_pouch_s8_confirm | rerun | [9109, 9211] | 1/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/confirm/SUMMARY.md |
| packing_pouch_s8_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 3603/3603 | True | reproduces the round-1 wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_pouch_s8r2_confirm | rerun | [9277, 9294] | 2/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/confirm/SUMMARY.md |
| packing_pouch_s8r2_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 4790/4790 | True | reproduces 9294's wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |

### graph.collect.packing.sata_cable.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_in_hand_confirm | rerun | [6041, 6042, 6043, 6050, 6140, 6141, 6143, 6150, 6240, 6242, 6243, 6250] | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_in_hand_loop2 | dev | [6030, 6031, 6040, 6041, 6042, 6043, 6050, 6130, 6131, 6140, 6141, 6142, 6143, 6150, 6230, 6231, 6240, 6241, 6242, 6243, 6250] | 19/21 | False | every fault recovered, no wrong wrist answer | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_tray_gap_sim | dev | "8110-8121" | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_v3_admission | admission | "9500-9649" | 150/150 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |

### graph.collect.packing.sata_cable.v4

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_sata_lean_sim | dev | "8110-8121,8130-8149" | 31/32 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_v4_admission_lab31 | admission | "6450-6549" | 100/100 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v4/SUMMARY.md |
| packing_v4_faults_lab31 | dev | "8110-8121,8210-8213" | 15/16 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
<!-- /card:gen:evidence -->
