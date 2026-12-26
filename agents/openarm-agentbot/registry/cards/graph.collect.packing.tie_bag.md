# graph.collect.packing.tie_bag
<!-- card:gen:header -->
Kind: graph

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| graph.collect.packing.tie_bag.v1 | candidate | False | 2300-2319 | — |
| graph.collect.packing.tie_bag.v2 | admitted | True | 3600-3607, 3620-3621, 3630-3631, 3640-3641, 3650-3651, 3700-3707, 3720-3721, 3730-3731, 3740-3741, 3750-3751 | 9100-9299, 9400-9449 |
| graph.collect.packing.tie_bag.v3 | admitted | True | 6030-6031, 6040-6043, 6050, 6130-6131, 6140-6143, 6150, 6230-6231, 6240-6243, 6250, 8010-8013, 8210-8213 | 6300-6449, 9500-9649, 9800-9949 |
| graph.collect.packing.tie_bag.v4 | admitted | True | 8110-8121, 8210-8213 | 6450-6549 |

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
Success = the bag ends in the tray (Chebyshev distance to the tray centre < 60.5 mm, 0-50 mm above the floor). Every node outcome is also scored against the simulator (analyze_perceived.py): a hold 'held' is wrong if the bag did not rise, 'lost' is wrong while the bag is still on the table. Admission gate: >= 48/50 per pouch on fresh seeds with frozen code AND every decision right; round 1 met the rate (tie bag 49/50) but not the decision clause [ev:packing_pouch_admission]; round 2 50/50 with two wrong decisions [ev:packing_pouch_admission_r2]; round 3 after the tray memory met both: 50/50, every decision right [ev:packing_pouch_admission_r3].

v3 (head + right wrist camera in the hold and carry checks, verifier.pouch_in_hand.v1): admitted on Isaac Lab 3.0 with 49/50, every decision right (9933: far right at +28 deg, right joint1 at its limit) [ev:packing_v3_admission_r3]; on Isaac Lab 3.1, with the tray gap in the pick, 50/50, every decision right [ev:packing_v3_admission_lab31].

v4 = v3 with pick.pouch.tie_bag.v2 (hand 2 mm higher, rolled 8 deg): the bag stays in the closed hand until the release. Fresh seeds 6500-6549 on Isaac Lab 3.1: 50/50, all with the first pick, every decision right, max slide in the hand 20.7 mm [ev:packing_v4_admission_lab31]. Fault seeds 8210-8213: 4/4 [ev:packing_v4_faults_lab31].

## Flow
plan (one head-camera look, perception.pouch_sam3.v2 -> pouch + tray poses) -> if no bag: relook (open hand, home pose (0.10, -0.32, 0.85), look again; still none -> end_lost) -> pick (pick.pouch.tie_bag.v1) -> hold_check (is the bag still lying where it was, also as a piece cut short by the hand: missed -> re-pick) -> carry (dropped = seen lying on the table in two looks in a row) -> place (place.tray.tie_bag.v1) -> home -> tray_gate (in_tray -> done; outside -> re-pick). Recovery: up to 3 picks and 2 places; a drop into the tray ends done; a bag not found ends lost. Only the head camera's RGB-D and its nominal pose are inputs; the simulator poses are logged for scoring only [ev:packing_pouch_s7].

## Verified parameters
<!-- card:gen:params -->
Version: graph.collect.packing.tie_bag.v4

| Section | Key | Value |
| --- | --- | --- |
| artifact | graph | "registry/graph_collect_packing_tie_bag_v4.json" |
| artifact | md5 | "7c4a407b8f55d9fe80478189ebe03950" |
<!-- /card:gen:params -->
14 nodes, 23 edges (graph v2 + relook). Budget MAX_PICK_ATTEMPTS 3, MAX_PLACE_ATTEMPTS 2, max 2400 env steps. Runner flags: --pinch_dwell --motion_select --paced --place_clearance --place_carry --perception sam3 (SAM3 server :8114).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- Reset DR put the resting right hand over a near-right bag: first look lost (S7 3701); fixed by the relook from home, success in round 2 [ev:packing_pouch_s7] [ev:packing_pouch_s7_r2].
- Place 15 cm off onto the Q-Latch: SAM3 merged both bags into one 95.4 x 107.8 mm instance -> lost (S7 r2 3751); known limit of the injected place miss [ev:packing_pouch_s7_r2].
- The film bag turns in the pinch on long carries (S8 9211: ~70 deg over 316 mm) and can come down on the tray wall (61.1 mm from the centre); the tray-wall band now finds it for the re-pick [ev:packing_pouch_admission] [ev:packing_pouch_s8_offline]. S8 r3 9442: on the wall at 61.9 mm -> tray gate outside -> re-pick -> in the tray [ev:packing_pouch_admission_r3].
- The film bag slides in the pinch on the fast lateral move toward the tray: 6 of 152 S8 carries > 20 mm, one drop under the forearm (S8 r2 9277), unseen by the carry check; the tray gate catches it from home. [ev:packing_pouch_admission_r2] [ev:packing_pouch_s8r2_offline] [ev:packing_pouch_admission_r3]. On Isaac Lab 3.1 5 of 50 slid more than 25 mm in the closed hand (6409, 6429, 6430, 6432, 6447), all landed in it; 6442 lay 50.2 mm from the centre, the limit is 60.5 [ev:packing_v3_admission_lab31]. Fixed in v4 by the pick, not by a slower motion or a deeper pinch (cause: pick.pouch.tie_bag): 0 of 50 over 25 mm, farthest bag 27 mm from the centre [ev:packing_v4_admission_lab31].
- v3 on Isaac Lab 3.1: a hand opened in the carry is not seen by the carry check (the arm hides the bag, the wrist is unsure), the tray gate finds the bag outside and it is picked again [ev:packing_v3_faults_lab31].

## Typical cost
S8 round 1 tie bag: wall median 166 s per nominal episode, 589-748 env steps; round 3 wall median 164 s, 586-731 env steps for first-time successes, 1264 with one re-pick; SAM3 ~0.4 s per look; no LLM tokens [ev:packing_pouch_admission] [ev:packing_pouch_admission_r3].

## Evidence
<!-- card:gen:evidence -->
### graph.collect.packing.tie_bag.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_tie_s4 | dev | "2300-2319" | 20/20 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/planar_sweep/SUMMARY.md |

### graph.collect.packing.tie_bag.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_pouch_admission | admission | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 98/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/SUMMARY.md |
| packing_pouch_admission_r2 | admission | [9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 99/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/SUMMARY.md |
| packing_pouch_admission_r3 | admission | [9400, 9401, 9402, 9403, 9404, 9405, 9406, 9407, 9408, 9409, 9410, 9411, 9412, 9413, 9414, 9415, 9416, 9417, 9418, 9419, 9420, 9421, 9422, 9423, 9424, 9425, 9426, 9427, 9428, 9429, 9430, 9431, 9432, 9433, 9434, 9435, 9436, 9437, 9438, 9439, 9440, 9441, 9442, 9443, 9444, 9445, 9446, 9447, 9448, 9449] | 50/50 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r3/SUMMARY.md |
| packing_pouch_s7 | dev | [3600, 3601, 3602, 3603, 3604, 3605, 3606, 3607, 3620, 3621, 3630, 3631, 3640, 3641, 3650, 3651, 3700, 3701, 3702, 3703, 3704, 3705, 3706, 3707, 3720, 3721, 3730, 3731, 3740, 3741, 3750, 3751] | 28/32 | False | every fault recovered, nominal all | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/SUMMARY.md |
| packing_pouch_s7_offline | dev | "2200-2219, 2300-2319, 3200-3481, 3600-3751" | 1759/1759 | True | reproduces the S7 failures, then fixes them with no other decision or plan pose change | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/relook_check.py |
| packing_pouch_s7_r2 | dev | [3650, 3651, 3701, 3750, 3751] | 4/5 | False | every round-1 failure recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/round2/SUMMARY.md |
| packing_pouch_s8_confirm | rerun | [9109, 9211] | 1/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/confirm/SUMMARY.md |
| packing_pouch_s8_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 3603/3603 | True | reproduces the round-1 wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_pouch_s8r2_confirm | rerun | [9277, 9294] | 2/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/confirm/SUMMARY.md |
| packing_pouch_s8r2_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 4790/4790 | True | reproduces 9294's wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |

### graph.collect.packing.tie_bag.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_in_hand_confirm | rerun | [6041, 6042, 6043, 6050, 6140, 6141, 6143, 6150, 6240, 6242, 6243, 6250] | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_in_hand_loop2 | dev | [6030, 6031, 6040, 6041, 6042, 6043, 6050, 6130, 6131, 6140, 6141, 6142, 6143, 6150, 6230, 6231, 6240, 6241, 6242, 6243, 6250] | 19/21 | False | every fault recovered, no wrong wrist answer | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_v3_admission | admission | "9500-9649" | 150/150 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_faults_lab31 | dev | "8010-8013,8210-8213" | 8/8 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |

### graph.collect.packing.tie_bag.v4

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_v4_admission_lab31 | admission | "6450-6549" | 100/100 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v4/SUMMARY.md |
| packing_v4_faults_lab31 | dev | "8110-8121,8210-8213" | 15/16 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
<!-- /card:gen:evidence -->
