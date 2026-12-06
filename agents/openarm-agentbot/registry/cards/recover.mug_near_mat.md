# recover.mug_near_mat
<!-- card:gen:header -->
Kind: recovery

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| recover.mug_near_mat.v1 | admitted | True | 3450-3499 | 3110-3129, 3550-3599 |
| recover.mug_near_mat.v2 | rejected | True | — | 3130-3149 |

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
| out | COUPLED_WITH | grasp.mug | "shake_check and placement after the pick" |
| out | REQUIRES | grasp.mug | "skill_pick" |
| out | REQUIRES | place.mat | "skill_place" |
| out | VERIFIED_BY | verifier.holding | "shake_check / holding" |
| out | VERIFIED_BY | verifier.placed | "pour gate" |
| out | VERIFIED_BY | verifier.upright | "pour gate" |

CAN_RECOVER: mug_near_mat
<!-- /card:gen:header -->

Review: draft

## Judging
Use the grasp verification status before carrying the mug and G5 before pouring.

## Flow
For an upright unheld mug near the mat, release, estimate, skill_pick, shake_check, skill_place, and pour.

## Verified parameters
<!-- card:gen:params -->
Version: recover.mug_near_mat.v1

| Section | Key | Value |
| --- | --- | --- |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| recover.mug_near_mat.v2 | rejected | For mug_near_mat, skip unnecessary grasps, verify grip strength, re-estimate before re-picking, and retry within the two-call limits. |

CAN_RECOVER: mug_near_mat
<!-- /card:gen:history -->
A shallow lift or poor placement can fail recovery. Verify lift from proprioception and remeasure the placed mug before pouring. [ev:m13_dep_r2]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### recover.mug_near_mat.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| p4b_verify | admission | "3110-3129" | 16/20 | False | >= 90 % | — |
| r3f_new_v2_base | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
| r3f_new_v2_r2 | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |

### recover.mug_near_mat.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| verify:recover.mug_near_mat.v2 | admission | [3130, 3131, 3132, 3133, 3134, 3135, 3136, 3137, 3138, 3139, 3140, 3141, 3142, 3143, 3144, 3145, 3146, 3147, 3148, 3149] | 17/20 | False | >= 90 % | — |
<!-- /card:gen:evidence -->
