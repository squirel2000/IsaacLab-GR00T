# perception.pouch_sam3
<!-- card:gen:header -->
Kind: perception

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| perception.pouch_sam3.v1 | admitted | True | 3200-3481 | 6300-6449, 9000-9049, 9800-9949 |
| perception.pouch_sam3.v2 | admitted | True | 2200-2219, 2300-2319, 3600-3607, 3620-3621, 3630-3631, 3640-3641, 3650-3651, 3700-3707, 3720-3721, 3730-3731, 3740-3741, 3750-3751, 8110-8121, 8130-8149 | 6300-6449, 9000-9049, 9100-9299, 9400-9449, 9800-9949 |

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
Planning poses from the head camera: the target bag's centroid (table height prior) and short-axis yaw, the tray floor centre. First-plan planar error median 8.7, max 16.7 mm in the simulator [ev:packing_r11]; median 6.4, max 13.2 mm on the 50 admission seeds, every decision right [ev:packing_m3b_admission]; on recorded views median 6.1, max 16.5 mm [ev:packing_m3b_replay].

v2 (SATA cable bag, cable-tie bag only; Q-Latch keeps v1): first-plan pose error on the S4 views SATA dx <= 9.9 / dy <= 16.6 mm / yaw <= 5.5 deg, tie bag dx <= 13.7 / dy <= 9.2 mm / yaw <= 11.6 deg [ev:packing_pouch_perception_s4_offline]; S8 round 1 plans median 9.4, max 18.0 mm, two wrong decisions in 100 episodes, both fixed offline [ev:packing_pouch_admission] [ev:packing_pouch_s8_offline]; round 2 plans median 7.2, max 24.1 mm, SATA every decision right, tie bag two wrong (tray miss fixed by tray memory; a drop under the forearm is a known limit) [ev:packing_pouch_admission_r2] [ev:packing_pouch_s8r2_offline]; tie-bag round 3 plans median 7.6, max 14.2 mm, every decision right [ev:packing_pouch_admission_r3]. On Isaac Lab 3.1 first plans median 3.0 / 5.1 / 2.9, max 9.0 / 12.6 / 8.7 mm (Q-Latch / SATA / tie bag), every decision right [ev:packing_v3_admission_lab31].

## Flow
Each look: table-plane refit of the camera tilt / height -> SAM3 segment_all 'smallest plastic bag' -> back-projection -> size test (visible 50 x 81 mm), on the table top, and exclusion of the bags seen at the first look (unless that bag is seen elsewhere in the view) -> lying target; 'orange tray' -> tray centre.

v2 adds, per pouch: the extent centre (a bag cut by the image border or the fingers keeps its centre); at the first look a partly covered bag (short side up to 25 mm short); inside the tray opening a 40 mm height cap and confident leaning / bunched shapes; outside the carry check, an instance larger than a first-look bag is never that bag; in the hold check, the target cut short by the hand near where it lay = missed; in the home view and re-plan, a target-size bag resting on the tray wall or leaning on its outside (centre within half its length + 20 mm outside the opening: SATA 80, tie bag 75 mm; 40 mm cap) = outside [ev:packing_rim_band_offline]. A view with no tray mask uses the tray of the last plan look (the tray is a fixed fixture).

v2, height: a bag is planned at the height it has when it lies flat. Only for the SATA bag, whose cable coil stays straight: when the tray wall is under its long middle line within 59.5 mm of its centre, one end is on the wall (20 mm) and the other on the table, which gives its height and slope. The film of the other two bags bends over the wall [ev:packing_sata_lean_offline].

Both versions: a tray mask that does not measure 100-130 mm on each side is replaced by the plan look's tray, and the 40 mm height cap inside the tray holds for Q-Latch too [ev:packing_v3_tray_offline].

## Verified parameters
<!-- card:gen:params -->
Version: perception.pouch_sam3.v2

| Section | Key | Value |
| --- | --- | --- |
| config | base | "perception.pouch_sam3.v1" |
| config | centre | "extent centre (99th-percentile box) instead of the point mean: a bag cut by the image border or the fingers keeps its centre" |
| config | footprint_mm | {"sata_cable": "41 x 119 +-10 / 14", "tie_bag": "73 x 109 +-10 / 14"} |
| config | hold_cut | "hold check: a confident (>= 0.2) lying instance within 50 mm of where the bag lay that is the target cut short (one side matches, neither longer, long side >= 40 mm), not another bag, is the missed bag" |
| config | in_tray | "height cap 40 mm inside the tray opening; a confident (>= 0.2) 20-90 x 45-160 mm instance in the opening is the bag (leaning / bunched)" |
| config | lean | "SATA cable bag with the tray wall under its long middle line, within 59.5 mm of its centre (the coil's half length): the coil stays straight, wall top 20 mm, other end on the table -> height and slope of the bag; else the flat height" |
| config | loose_fallback | {"sata_cable": "25-55 x 85-155 mm", "tie_bag": "58-95 x 60-130 mm"} |
| config | others | "as v1, and outside the carry check an instance with a side > 15 mm longer than a first-look bag's is never that bag (a covered or cut bag only shrinks)" |
| config | partial_first_look | "no strict instance at the first look: long side passes, short side up to 25 mm short (SATA 16-51 x 105-133, tie bag 48-83 x 95-123 mm)" |
| config | pouches | ["sata_cable", "tie_bag"] |
| config | rim | "home view and re-plan: a target-size instance within half the bag's length + 20 mm (SATA 80, tie bag 75 mm) outside the tray opening has the 40 mm height cap (a bag resting on the tray wall or leaning on its outside); not in the hold / carry checks" |
| config | tray_memory | "no tray mask in a view, or one that does not measure 100-130 mm: the tray of the last plan look (a fixed fixture)" |
<!-- /card:gen:params -->
Size 50 x 81 mm +-10 / 14; loose fallback 25-70 x 45-110 mm (not in the carry check); other bags excluded within 6 cm unless seen elsewhere (footprint +-15 mm, score >= 0.2; never in the carry check); table top 0.5964 m, extent x 131-589 mm, |y| <= 890 mm.

v2: SATA 41 x 119 mm, tie bag 73 x 109 mm (+-10 / 14); loose SATA 25-55 x 85-155, tie bag 58-95 x 60-130 mm; partial first look SATA 16-51 x 105-133, tie bag 48-83 x 95-123 mm; in-tray 20-90 x 45-160 mm at score >= 0.2; hold cut: long side >= 40 mm within 50 mm; tray-wall band half the bag's length + 20 mm (SATA 80, tie bag 75 mm).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
Three similar bags: 'small plastic bag' alone took another bag once. A bag half under another bag was discarded as that bag (R12 3480); fixed by the seen-elsewhere test, re-picked from a 22.8 mm estimate [ev:packing_r12_round2] [ev:packing_r12_confirm]. A bag fully under another bag has no instance in any view and ends the episode (R11 3431) [ev:packing_r11]. Crumpled bags fail the strict size test (loose fallback). Bag-sized low-score instances off the table (R12) are dropped by the table extent. The table-plane fit took 6 s per look (full SVD); thin SVD gives the same estimate in 14 ms.

v2: a SATA bag leaning on the outside of the tray wall (centre 74 mm outside the opening, 13 mm up, seen 16-17 mm up) was not found: the band ended at 35 mm (8114) -> band of half the bag's length + 20 mm; 820 recorded views, 3 episodes change, none for the worse [ev:packing_rim_band_offline] [ev:packing_tray_gap_sim].

v2: the height was always the flat one; a SATA bag leaning on the tray wall lay 15 mm higher, was pinched by its lower edge and fell from the hand (8121) [ev:packing_v4_faults_lab31] -> height from the lever above; the height is 0.4 mm too low to 2.4 mm too high on 19 recorded leaning bags [ev:packing_sata_lean_offline] [ev:packing_sata_lean_sim]. Not covered: only the film end or the long side against the wall (3-10 mm up).

v2: a bag that lands beside / onto the Q-Latch made the Q-Latch look smaller, and the full-size bag was discarded as it (S7 3650 / 3651 / 3750) -> larger-than-other rule [ev:packing_pouch_s7_offline] [ev:packing_pouch_s7_r2]. A bag on top of another bag is one merged instance (S7 r2 3751, 95.4 x 107.8 mm; SATA on the tie bag 8146, 73 x 146 mm): known limit [ev:packing_pouch_s7_r2] [ev:packing_sata_lean_sim]. The hand at the hold point hid a missed SATA bag -> hold read held (S8 9109); a tie bag resting on the tray wall had its centroid 18.7 mm up outside the opening -> not found (S8 9211); both fixed, 5 of 3,603 cached views changed, all fixes [ev:packing_pouch_admission] [ev:packing_pouch_s8_offline] [ev:packing_pouch_s8_confirm]. SAM3 found no tray at a tray gate with the bag in the tray -> outside, repick lost (S8 r2 9294) -> tray memory, 4 of 4,790 views changed, all fixes [ev:packing_pouch_admission_r2] [ev:packing_pouch_s8r2_offline]. A bag that slips from the pinch and lands under the forearm is unseen for the rest of the carry (S8 r2 9277): the tray gate catches it from home; no carry rule on the present cameras [ev:packing_pouch_s8r2_offline].

Both versions: a bag lying across the tray splits its mask (SATA 9583: 58 x 118 mm, centre 26 mm off), a bag leaning on the wall stretches it (Q-Latch 9536: 113 x 137 mm, 17 mm off) -> a bag in the tray read as outside, once per pouch in 150 episodes -> whole-tray size test, 12 of 6,554 cached views changed, all fixes [ev:packing_v3_tray_offline]; the failed tray-gate views with 8 noise draws each: old rule 0 of 24 right, new rule 24 of 24. The three seeds run again passed, but the bags landed elsewhere and the old rule passes there too [ev:packing_v3_confirm].

## Typical cost
Two SAM3 calls per look (bags, tray, ~0.2 s each) + 14 ms table fit; ~10-15 looks per episode.

## Evidence
<!-- card:gen:evidence -->
### perception.pouch_sam3.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3b_admission | admission | "9000-9049" | 50/50 | True | >= 48/50 per pouch (Packing M3 admission) | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/admission/SUMMARY.md |
| packing_m3b_admission_replay | admission | "9000-9049" | 50/50 | True | every admission decision and plan pose unchanged | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/eval_rules.py |
| packing_m3b_replay | dev | "3200-3333" | 30/30 | True | planar error within the +-15 mm budget at the first plan | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/replay_perception.py |
| packing_m3b_rules_offline | dev | "3200-3481" | 890/890 | True | no decision or plan pose changes outside the 3480 failure | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/eval_rules.py |
| packing_r11 | dev | "3400-3432" | 18/19 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r12_confirm | dev | "3420,3480" | 2/2 | True | both recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/confirm1/SUMMARY.md |
| packing_r12_round2 | dev | "3450-3481" | 9/10 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/round2/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_tray_offline | rerun | "2200-2219,2300-2319,3200-3203,3210-3213,3220-3222,3230-3233,3300-3303,3310-3313,3320-3322,3330-3333,3400-3411,3420-3423,3430-3432,3450-3452,3460-3462,3470-3471,3480-3481,3600-3607,3620-3621,3630-3631,3640-3641,3650-3651,3700-3707,3720-3721,3730-3731,3740-3741,3750-3751,9000-9049,9100-9299,9500-9649" | 6554/6554 | True | reproduces the wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/replay_fix.sh |

### perception.pouch_sam3.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_pouch_admission | admission | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 98/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/SUMMARY.md |
| packing_pouch_admission_r2 | admission | [9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 99/100 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/SUMMARY.md |
| packing_pouch_admission_r3 | admission | [9400, 9401, 9402, 9403, 9404, 9405, 9406, 9407, 9408, 9409, 9410, 9411, 9412, 9413, 9414, 9415, 9416, 9417, 9418, 9419, 9420, 9421, 9422, 9423, 9424, 9425, 9426, 9427, 9428, 9429, 9430, 9431, 9432, 9433, 9434, 9435, 9436, 9437, 9438, 9439, 9440, 9441, 9442, 9443, 9444, 9445, 9446, 9447, 9448, 9449] | 50/50 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r3/SUMMARY.md |
| packing_pouch_perception_s4_offline | dev | [2200, 2201, 2202, 2203, 2204, 2205, 2206, 2207, 2208, 2209, 2210, 2211, 2212, 2213, 2214, 2215, 2216, 2217, 2218, 2219, 2300, 2301, 2302, 2303, 2304, 2305, 2306, 2307, 2308, 2309, 2310, 2311, 2312, 2313, 2314, 2315, 2316, 2317, 2318, 2319] | 40/40 | True | first plan found within the S4 planar budget; every home / carry decision right; Q-Latch unchanged | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_pouch_rules_qlatch_admission_replay | admission | "9000-9049" | 50/50 | True | every Q-Latch admission decision and plan pose unchanged | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_pouch_s7 | dev | [3600, 3601, 3602, 3603, 3604, 3605, 3606, 3607, 3620, 3621, 3630, 3631, 3640, 3641, 3650, 3651, 3700, 3701, 3702, 3703, 3704, 3705, 3706, 3707, 3720, 3721, 3730, 3731, 3740, 3741, 3750, 3751] | 28/32 | False | every fault recovered, nominal all | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/SUMMARY.md |
| packing_pouch_s7_offline | dev | "2200-2219, 2300-2319, 3200-3481, 3600-3751" | 1759/1759 | True | reproduces the S7 failures, then fixes them with no other decision or plan pose change | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/relook_check.py |
| packing_pouch_s7_r2 | dev | [3650, 3651, 3701, 3750, 3751] | 4/5 | False | every round-1 failure recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/round2/SUMMARY.md |
| packing_pouch_s8_confirm | rerun | [9109, 9211] | 1/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission/confirm/SUMMARY.md |
| packing_pouch_s8_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249] | 3603/3603 | True | reproduces the round-1 wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_pouch_s8r2_confirm | rerun | [9277, 9294] | 2/2 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_r2/confirm/SUMMARY.md |
| packing_pouch_s8r2_offline | rerun | [9100, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108, 9109, 9110, 9111, 9112, 9113, 9114, 9115, 9116, 9117, 9118, 9119, 9120, 9121, 9122, 9123, 9124, 9125, 9126, 9127, 9128, 9129, 9130, 9131, 9132, 9133, 9134, 9135, 9136, 9137, 9138, 9139, 9140, 9141, 9142, 9143, 9144, 9145, 9146, 9147, 9148, 9149, 9150, 9151, 9152, 9153, 9154, 9155, 9156, 9157, 9158, 9159, 9160, 9161, 9162, 9163, 9164, 9165, 9166, 9167, 9168, 9169, 9170, 9171, 9172, 9173, 9174, 9175, 9176, 9177, 9178, 9179, 9180, 9181, 9182, 9183, 9184, 9185, 9186, 9187, 9188, 9189, 9190, 9191, 9192, 9193, 9194, 9195, 9196, 9197, 9198, 9199, 9200, 9201, 9202, 9203, 9204, 9205, 9206, 9207, 9208, 9209, 9210, 9211, 9212, 9213, 9214, 9215, 9216, 9217, 9218, 9219, 9220, 9221, 9222, 9223, 9224, 9225, 9226, 9227, 9228, 9229, 9230, 9231, 9232, 9233, 9234, 9235, 9236, 9237, 9238, 9239, 9240, 9241, 9242, 9243, 9244, 9245, 9246, 9247, 9248, 9249, 9250, 9251, 9252, 9253, 9254, 9255, 9256, 9257, 9258, 9259, 9260, 9261, 9262, 9263, 9264, 9265, 9266, 9267, 9268, 9269, 9270, 9271, 9272, 9273, 9274, 9275, 9276, 9277, 9278, 9279, 9280, 9281, 9282, 9283, 9284, 9285, 9286, 9287, 9288, 9289, 9290, 9291, 9292, 9293, 9294, 9295, 9296, 9297, 9298, 9299] | 4790/4790 | True | reproduces 9294's wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/decisions_dump.py |
| packing_rim_band_offline | rerun | "5100-5103,5110-5113,5120-5121,5200-5203,5210-5213,5220-5221,6130-6131,6140-6143,6150,6230-6231,6240-6243,6250,8110-8121,8210-8213,9550-9649,9850-9949" | 820/820 | True | 8114 found, no right decision lost | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_sata_lean_offline | dev | "8112,8118,8121" | 4/4 | True | reproduces 8121, then no bag slides more than 15 mm, also with the height 3 mm off | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_sata_lean_sim | dev | "8110-8121,8130-8149" | 31/32 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_early/README.md |
| packing_tray_gap_sim | dev | "8110-8121" | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_tray_offline | rerun | "2200-2219,2300-2319,3200-3203,3210-3213,3220-3222,3230-3233,3300-3303,3310-3313,3320-3322,3330-3333,3400-3411,3420-3423,3430-3432,3450-3452,3460-3462,3470-3471,3480-3481,3600-3607,3620-3621,3630-3631,3640-3641,3650-3651,3700-3707,3720-3721,3730-3731,3740-3741,3750-3751,9000-9049,9100-9299,9500-9649" | 6554/6554 | True | reproduces the wrong decisions, then fixes them with no other change | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/replay_fix.sh |
<!-- /card:gen:evidence -->
