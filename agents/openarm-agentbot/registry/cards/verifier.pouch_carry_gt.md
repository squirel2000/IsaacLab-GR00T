# verifier.pouch_carry_gt
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_carry_gt.v0 | candidate | False | 1100-1119, 1200-1219, 2000-2139, 2220-2239, 3020-3039, 3200-3233 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | VERIFIED_BY | place.tray | "M3a drop monitor during the carry" |
| in | VERIFIED_BY | place.tray.sata_cable | "M3a drop monitor during the carry" |
| in | VERIFIED_BY | place.tray.tie_bag | "M3a drop monitor during the carry" |
| out | REQUIRES | perception.pouch_sim_gt | "pouch pose" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
Dropped when the wrist-pouch height difference has grown > 30 mm since the hold check for 3 consecutive steps, between the hold check and the end of the carry hold [ev:packing_m3a_offline].

## Flow
Graph node carry: monitored every step while the arm lifts, moves to the carry point and holds there. dropped -> recover_drop: open the hand, look where the pouch landed; in the tray -> home, on the table -> re-plan the pick, off the table -> end (lost).

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_carry_gt.v0

| Section | Key | Value |
| --- | --- | --- |
| config | growth_m | 0.03 |
| config | pose | "perception.pouch_sim_gt.v0" |
| config | steps | 3 |
| config | window | "hold check -> end of the carry hold (descent excluded)" |
<!-- /card:gen:params -->
growth_m 0.030, steps 3. Successes peak at 11.6 mm in this window; R6's six carry drops passed 30 mm 6-95 steps after the hold check [ev:packing_m3a_offline].

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
The descent to the place target is not monitored: the hanging pouch meets the tray floor there and the height difference grows by design (R7 2092: +47 mm during a successful place).

## Typical cost
Per-step pose read during the carry; detection within 3 steps of the separation.

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_carry_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3a_offline | dev | "2000-2139" | 243/243 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m3_skills/m3a_graph/offline/check_signals.py |
| packing_pouch_signals_s1 | dev | [1100, 1101, 1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109, 1110, 1111, 1112, 1113, 1114, 1115, 1116, 1117, 1118, 1119, 1200, 1201, 1202, 1203, 1204, 1205, 1206, 1207, 1208, 1209, 1210, 1211, 1212, 1213, 1214, 1215, 1216, 1217, 1218, 1219, 1112, 1115, 2220, 2221, 2222, 2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2232, 2233, 2234, 2235, 2236, 2237, 2238, 2239] | 62/62 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/check_signals.py |
| packing_r10_nominal | dev | "3020-3039" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10b | dev | "3200-3233" | 15/15 | True | every fault detected by its check and recovered | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
<!-- /card:gen:evidence -->
