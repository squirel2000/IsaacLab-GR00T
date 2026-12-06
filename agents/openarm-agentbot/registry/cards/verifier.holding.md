# verifier.holding
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.holding_gt.v0 | admitted | False | — | — |
| verifier.holding_g1.v1 | admitted | True | — | 3550-3599 |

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
| in | COUPLED_WITH | stop.vla | "shared thumb gap threshold" |
| in | REQUIRES | pipeline.pour_water | — |
| in | VERIFIED_BY | recover.mug_near_mat | "shake_check / holding" |
| in | VERIFIED_BY | recover.mug_on_table | "shake_check / holding" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
G1 accepts when the commanded grasp is active, the measured gap meets THUMB_GAP_RAD, and the FK lift completed. (deploy_verifiers.py: THUMB_GAP_RAD)

## Flow
Pass the commanded grasp state, thumb gap, and lift completion to holding() through the repair status check.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.holding_g1.v1

| Section | Key | Value |
| --- | --- | --- |
| config | THUMB_GAP_RAD | 0.0445 |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
Closing beside the mug or falling short of the lift leaves the check false. Send the failed grasp to recovery.

## Typical cost
The check uses existing measurements. Typical wall time and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### verifier.holding_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |

### verifier.holding_g1.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_a2_calib | calibration | "calib" | —/— | True | separating cutoff .044483 rad, margin .026421 | agents/openarm-agentbot/var/runs/m1_3/REPORT_A2.md |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
<!-- /card:gen:evidence -->
