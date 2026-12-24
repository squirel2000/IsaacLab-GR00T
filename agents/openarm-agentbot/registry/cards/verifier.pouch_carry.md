# verifier.pouch_carry
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_carry.v1 | admitted | True | 3200-3481 | 9000-9049 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-10)

## Judging
Dropped when the target bag is seen lying on the table outside the tray in 2 looks 15 steps apart; strict size only [ev:packing_m3b_replay].

## Flow
carry of graph.collect.packing.v2 until the end of the carry hold.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_carry.v1

| Section | Key | Value |
| --- | --- | --- |
| config | rule | "dropped when the bag lies on the table outside the tray in 2 looks 15 steps apart (strict size only)" |
<!-- /card:gen:params -->
SNAP_CARRY_EVERY 15, CARRY_PERSIST 2.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
Low-score 'bags' on the tray floor under the carried bag were false drops: the tray region is ignored (0 / 128 false drops after) [ev:packing_m3b_replay]. Misses 2 of 3 table drops: a crumpled bag (49 x 60 mm) fails the strict size, a bag under the arm stays hidden; the tray gate then sees it outside and the graph re-picks (+~300 steps) [ev:packing_r12_round2]. A loose size here gave false drops on recorded in-hand views, so it stays strict [ev:packing_m3b_admission_replay].

## Typical cost
A look every 15 steps.

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_carry.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3b_admission | admission | "9000-9049" | 50/50 | True | >= 48/50 per pouch (Packing M3 admission) | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/admission/SUMMARY.md |
| packing_m3b_admission_replay | admission | "9000-9049" | 50/50 | True | every admission decision and plan pose unchanged | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/eval_rules.py |
| packing_m3b_replay | dev | "3200-3333" | 30/30 | True | planar error within the +-15 mm budget at the first plan | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/replay_perception.py |
| packing_m3b_rules_offline | dev | "3200-3481" | 890/890 | True | no decision or plan pose changes outside the 3480 failure | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/eval_rules.py |
| packing_r11 | dev | "3400-3432" | 18/19 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r12_round2 | dev | "3450-3481" | 9/10 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/round2/SUMMARY.md |
<!-- /card:gen:evidence -->
