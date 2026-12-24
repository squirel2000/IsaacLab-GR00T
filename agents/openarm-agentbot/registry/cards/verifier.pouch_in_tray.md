# verifier.pouch_in_tray
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_in_tray.v1 | admitted | True | 3400-3432, 3450-3481 | 9000-9049 |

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
In the tray when the lying target bag is inside the perceived tray opening, seen from the home pose [ev:packing_r11].

## Flow
tray_gate of graph.collect.packing.v2 after home; a second look 15 steps later if nothing is found; outside -> repick.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_in_tray.v1

| Section | Key | Value |
| --- | --- | --- |
| config | rule | "in the tray when the bag lies inside the perceived tray opening; looked at from home" |
<!-- /card:gen:params -->
TRAY_INNER_HALF_M 0.0605.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A bag squeezed narrow in the tray failed the strict size test and read as outside (3420) [ev:packing_r11]: loose fallback added.

## Typical cost
One or two looks.

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_in_tray.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3b_admission | admission | "9000-9049" | 50/50 | True | >= 48/50 per pouch (Packing M3 admission) | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/admission/SUMMARY.md |
| packing_r11 | dev | "3400-3432" | 18/19 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r12_confirm | dev | "3420,3480" | 2/2 | True | both recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/confirm1/SUMMARY.md |
| packing_r12_round2 | dev | "3450-3481" | 9/10 | False | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/round2/SUMMARY.md |
<!-- /card:gen:evidence -->
