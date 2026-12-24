# verifier.pouch_in_tray_gt
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_in_tray_gt.v0 | candidate | False | 1100-1119, 1200-1219, 2000-2139, 2220-2239, 3020-3039, 3200-3233 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | VERIFIED_BY | place.tray | "M3a tray gate after the place leave" |
| in | VERIFIED_BY | place.tray.sata_cable | "M3a tray gate after the place leave" |
| in | VERIFIED_BY | place.tray.tie_bag | "M3a tray gate after the place leave" |
| out | REQUIRES | perception.pouch_sim_gt | "pouch and tray poses" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
In the tray when the settled pouch centroid is inside the opening (Chebyshev xy distance to the floor centre < 60.5 mm) and 0-50 mm above the floor, i.e. task_done's 'placed' terms [ev:packing_m3a_offline].

## Flow
Graph node tray_gate after place (descent, release, 15 cm leave); waits <= 30 steps for the pouch to settle. outside -> repick from where the pouch lies and place again (<= 2 places).

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_in_tray_gt.v0

| Section | Key | Value |
| --- | --- | --- |
| config | inner_half_m | 0.0605 |
| config | max_height_m | 0.05 |
| config | pose | "perception.pouch_sim_gt.v0" |
| config | settle | "< 1 mm over 5 steps, wait <= 30" |
<!-- /card:gen:params -->
inner_half_m 0.0605, max_height_m 0.05. Successes end <= 41.9 mm from the centre, failures >= 77.4 mm [ev:packing_m3a_offline].

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
M3b: from the place-leave pose the arm hides the tray; check from the home pose instead (perceived).

## Typical cost
One pose read after settling (0-30 steps).

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_in_tray_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3a_offline | dev | "2000-2139" | 260/260 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m3_skills/m3a_graph/offline/check_signals.py |
| packing_pouch_signals_s1 | dev | [1100, 1101, 1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109, 1110, 1111, 1112, 1113, 1114, 1115, 1116, 1117, 1118, 1119, 1200, 1201, 1202, 1203, 1204, 1205, 1206, 1207, 1208, 1209, 1210, 1211, 1212, 1213, 1214, 1215, 1216, 1217, 1218, 1219, 1112, 1115, 2220, 2221, 2222, 2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2232, 2233, 2234, 2235, 2236, 2237, 2238, 2239] | 62/62 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/check_signals.py |
| packing_r10_nominal | dev | "3020-3039" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10b | dev | "3200-3233" | 15/15 | True | every fault detected by its check and recovered | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
<!-- /card:gen:evidence -->
