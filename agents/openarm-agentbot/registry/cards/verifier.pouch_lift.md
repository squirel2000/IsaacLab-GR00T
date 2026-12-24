# verifier.pouch_lift
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_lift.v1 | admitted | True | 3400-3432, 3450-3481 | 9000-9049 |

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
Missed when the target bag still lies within 5 cm of where it was planned; held otherwise [ev:packing_r11].

## Flow
hold_check of graph.collect.packing.v2 at wrist +5 cm.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_lift.v1

| Section | Key | Value |
| --- | --- | --- |
| config | rule | "missed when the bag still lies within 5 cm of where it was planned" |
<!-- /card:gen:params -->
HOLD_NEAR_M 0.05.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A missed bag hidden under the hand reads as held (1 of 4 misses); the carry check then saw it on the table and the re-pick succeeded [ev:packing_r11].

## Typical cost
One look.

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_lift.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3b_admission | admission | "9000-9049" | 50/50 | True | >= 48/50 per pouch (Packing M3 admission) | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/admission/SUMMARY.md |
| packing_r11 | dev | "3400-3432" | 18/19 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r12_round2 | dev | "3450-3481" | 9/10 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/round2/SUMMARY.md |
<!-- /card:gen:evidence -->
