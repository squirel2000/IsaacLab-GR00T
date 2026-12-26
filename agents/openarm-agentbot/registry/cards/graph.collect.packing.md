# graph.collect.packing
<!-- card:gen:header -->
Kind: graph

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| graph.collect.packing.v1 | candidate | False | 3020-3039, 3100-3135, 3200-3233 | — |
| graph.collect.packing.v2 | admitted | True | 3400-3432, 3450-3481 | 9000-9049 |
| graph.collect.packing.v3 | admitted | True | 6030-6031, 6040-6043, 6050, 6130-6131, 6140-6143, 6150, 6230-6231, 6240-6243, 6250, 8010-8013, 8210-8213 | 6300-6449, 9500-9649, 9800-9949 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-25)

## Judging
Success = the pouch ends in the tray with the wrist home (task_done) and the graph reaches `end`. M3a: nominal 20/20 with no check firing [ev:packing_r10_nominal]; every injected fault detected by its own check and recovered, 15/15 [ev:packing_r10b].

v3 (head + right wrist camera in the hold and carry checks, verifier.pouch_in_hand.v1): admitted on Isaac Lab 3.0 with 50/50, every decision right [ev:packing_v3_admission_r3]; on Isaac Lab 3.1, with the tray gap in the pick, 50/50, every decision right [ev:packing_v3_admission_lab31].

## Flow
plan -> pick (approach, pre-target, open arrival, pinch, lift to +5 cm) -> hold_check -> carry (carry point, hold; drop monitor) -> place (descent, release, leave) -> tray_gate -> home -> end. missed -> regrasp (open in place, re-plan from the wrist); dropped -> recover_drop (in the tray -> home, on the table -> re-pick, off the table -> end_lost); outside -> repick. The nominal path plays the M2.3 runner's actions unchanged.

## Verified parameters
<!-- card:gen:params -->
Version: graph.collect.packing.v3

| Section | Key | Value |
| --- | --- | --- |
| artifact | graph | "registry/graph_collect_packing_v3.json" |
| artifact | md5 | "f53313497682afd0f28cc3f99f4e854a" |
<!-- /card:gen:params -->
3 picks / 2 places per episode; 2400 env steps; injected drops open at the release speed (30 steps). Checks: verifier.pouch_lift_gt / pouch_carry_gt / pouch_in_tray_gt (simulator poses).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
An instant full-open injection threw the pouch off the table (2 of 4 drops) and once made the FEM diverge [ev:packing_r10a]: injections now open at the release speed, a pouch off the table ends the episode, a simulator error fails only that episode. Not deployable (v1): graph.collect.packing.v2 runs the same skills on the head camera (M3b), v3 adds the wrist camera.

v3 on Isaac Lab 3.1: a hand opened in the carry is not seen by the carry check (the arm hides the bag, the wrist is unsure), the tray gate finds the bag outside and it is picked again [ev:packing_v3_faults_lab31].

## Typical cost
Recovery costs 136-420 extra env steps (5-14 s); a drop into the tray saves 57-166 [ev:packing_r10b].

## Evidence
<!-- card:gen:evidence -->
### graph.collect.packing.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_r10_nominal | dev | "3020-3039" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10a | dev | "3100-3135" | 10/12 | False | every fault detected by its check and recovered | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10b | dev | "3200-3233" | 15/15 | True | every fault detected by its check and recovered | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |

### graph.collect.packing.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3b_admission | admission | "9000-9049" | 50/50 | True | >= 48/50 per pouch (Packing M3 admission) | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/admission/SUMMARY.md |
| packing_r11 | dev | "3400-3432" | 18/19 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r12_confirm | dev | "3420,3480" | 2/2 | True | both recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/confirm1/SUMMARY.md |
| packing_r12_round2 | dev | "3450-3481" | 9/10 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/round2/SUMMARY.md |

### graph.collect.packing.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_in_hand_confirm | rerun | [6041, 6042, 6043, 6050, 6140, 6141, 6143, 6150, 6240, 6242, 6243, 6250] | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_in_hand_loop2 | dev | [6030, 6031, 6040, 6041, 6042, 6043, 6050, 6130, 6131, 6140, 6141, 6142, 6143, 6150, 6230, 6231, 6240, 6241, 6242, 6243, 6250] | 19/21 | False | every fault recovered, no wrong wrist answer | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_v3_admission | admission | "9500-9649" | 150/150 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_faults_lab31 | dev | "8010-8013,8210-8213" | 8/8 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/lab31_official/README.md |
<!-- /card:gen:evidence -->
