# verifier.upright
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.upright_gt.v0 | admitted | False | — | — |
| verifier.upright_g3.v1 | admitted | True | — | 3550-3599 |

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
| in | REQUIRES | pipeline.pour_water | — |
| in | VERIFIED_BY | recover.mug_near_mat | "pour gate" |
| in | VERIFIED_BY | recover.mug_on_table | "pour gate" |
| out | COUPLED_WITH | perception.sam3 | "rim circle-fit inlier fraction" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
G3 accepts a rim circle fit meeting UPRIGHT_CIRCLE_FRACTION. (deploy_verifiers.py: UPRIGHT_CIRCLE_FRACTION)

## Flow
Clear the camera view, fit the visible mug rim, and pass the inlier fraction to upright(). The output can be unconfirmed.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.upright_g3.v1

| Section | Key | Value |
| --- | --- | --- |
| config | UPRIGHT_CIRCLE_FRACTION | 0.6 |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
An arm blocking the rim can depress the inlier fraction; park and look again. [ev:m14_fresh_r2]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### verifier.upright_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |

### verifier.upright_g3.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_a2_calib | calibration | "calib" | —/— | True | cutoff .593 rounded to .60 | agents/openarm-agentbot/var/runs/m1_3/REPORT_A2.md |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | same outcomes as GT verifiers (49 = 49 per grasp) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
<!-- /card:gen:evidence -->
