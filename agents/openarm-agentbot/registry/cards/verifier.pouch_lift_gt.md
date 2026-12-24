# verifier.pouch_lift_gt
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_lift_gt.v0 | candidate | False | 1100-1119, 1200-1219, 2000-2139, 2220-2239, 3020-3039, 3200-3233 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | VERIFIED_BY | pick.pouch.m2_qlatch | "M3a hold check (pouch rise at wrist +5 cm)" |
| in | VERIFIED_BY | pick.pouch.sata_cable | "M3a hold check (pouch rise at wrist +5 cm)" |
| in | VERIFIED_BY | pick.pouch.tie_bag | "M3a hold check (pouch rise at wrist +5 cm)" |
| out | REQUIRES | perception.pouch_sim_gt | "pouch pose" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
Held when the pouch centroid has risen >= 10 mm by the time the wrist is 5 cm above its height at the close plateau; otherwise missed -> regrasp. Reads the simulator pose (M3a); M3b needs a perceived equivalent [ev:packing_m3a_offline].

## Flow
Graph node hold_check of graph.collect.packing.v1, right after pick (approach, pre-target, open arrival, pinch, lift to +5 cm). missed -> regrasp: open in place, look again, re-plan the pick from the wrist's pose.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_lift_gt.v0

| Section | Key | Value |
| --- | --- | --- |
| config | min_pouch_rise_m | 0.01 |
| config | pose | "perception.pouch_sim_gt.v0" |
| config | wrist_rise_m | 0.05 |
<!-- /card:gen:params -->
wrist_rise_m 0.05, min_pouch_rise_m 0.010. On the 260 M2.3c-R9 traces every success rose >= 18.5 mm and every no-lift -7.4..0 mm [ev:packing_m3a_offline].

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
Finger flexion is not a hold signal in simulation: the joints track the command within ~1e-3 rad whether the pouch is held or not (soft FEM pouch). A pouch dropped later in the carry passes this check (it rose 19-40 mm first): the carry check catches it [ev:packing_m3a_offline].

## Typical cost
One pose read at the hold point; no extra motion.

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_lift_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m3a_offline | dev | "2000-2139" | 260/260 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m3_skills/m3a_graph/offline/check_signals.py |
| packing_pouch_signals_s1 | dev | [1100, 1101, 1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109, 1110, 1111, 1112, 1113, 1114, 1115, 1116, 1117, 1118, 1119, 1200, 1201, 1202, 1203, 1204, 1205, 1206, 1207, 1208, 1209, 1210, 1211, 1212, 1213, 1214, 1215, 1216, 1217, 1218, 1219, 1112, 1115, 2220, 2221, 2222, 2223, 2224, 2225, 2226, 2227, 2228, 2229, 2230, 2231, 2232, 2233, 2234, 2235, 2236, 2237, 2238, 2239] | 62/62 | True | offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check | agents/openarm-agentbot/var/runs/packing/m2_sim_prior/transfer_baseline/check_signals.py |
| packing_r10_nominal | dev | "3020-3039" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10b | dev | "3200-3233" | 15/15 | True | every fault detected by its check and recovered | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
<!-- /card:gen:evidence -->
