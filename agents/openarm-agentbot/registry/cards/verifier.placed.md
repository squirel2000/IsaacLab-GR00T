# verifier.placed
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.placed_gt.v0 | admitted | False | — | — |
| verifier.placed_g5.v1 | admitted | True | — | 3550-3599 |
| verifier.placed_g5.v2 | rejected | True | — | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.collect_pour_water.v1 | candidate |
| pipeline.pour_water.v0 | admitted |
| pipeline.pour_water.v1 | admitted |
| pipeline.pour_water.v2 | admitted |
| pipeline.pour_water.v3 | admitted |
| pipeline.pour_water.v4 | candidate |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | REQUIRES | pipeline.pour_water | "pour gate" |
| in | VERIFIED_BY | pipeline.pour_water | "pour gate after the VLA place" |
| in | VERIFIED_BY | place.mat | "re-place threshold RETRY_DIST_MM" |
| in | VERIFIED_BY | recover.mug_near_mat | "pour gate" |
| in | VERIFIED_BY | recover.mug_on_table | "pour gate" |
| out | COUPLED_WITH | perception.sam3 | "mug centre and reset-frozen mat reference" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
G5 combines perceived mug-to-mat distance, G3 upright status, and an open hand. (deploy_verifiers.py: PLACED_DIST_MM)

## Flow
Call status() with mug XY, the reset-frozen mat reference, rim inlier fraction, and hand command and gap.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.placed_g5.v1

| Section | Key | Value |
| --- | --- | --- |
| config | PLACED_DIST_MM | 13.5 |
| config | RETRY_DIST_MM | 12.0 |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| verifier.placed_g5.v2 | rejected | M3 candidate: G5 tightened after the 4109 false accept. Rejected: no false accept to remove in 100 M3 pipeline episodes, and one false reject that failed an episode (3690). |

CAN_RECOVER: —
<!-- /card:gen:history -->
A biased or obscured rim fit can change the decision. Recheck from a clear view and use the separate retry threshold for a measured re-place. (deploy_verifiers.py: RETRY_DIST_MM)

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### verifier.placed_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |

### verifier.placed_g5.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_a2_calib | calibration | "calib" | —/— | True | reference error <= .37 mm; margin below the simulator's 16 mm | agents/openarm-agentbot/var/runs/m1_3/REPORT_A2.md |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |

### verifier.placed_g5.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m3_fresh_g5v2 | rerun | "4150-4199" | 46/50 | False | no worse than G5 v1 on the same seeds (48/50) | agents/openarm-agentbot/var/runs/m3/REPORT.md |
| m3_inj_nearmat_g5v2 | rerun | "3550-3599" | 49/50 | True | >= 90 % | agents/openarm-agentbot/var/runs/m3/REPORT.md |
| m3_inj_ontable_g5v2 | rerun | "3650-3699" | 48/50 | False | no worse than G5 v1 on the same states | agents/openarm-agentbot/var/runs/m3/REPORT.md |
<!-- /card:gen:evidence -->
