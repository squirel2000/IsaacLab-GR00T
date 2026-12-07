# perception.sam3
<!-- card:gen:header -->
Kind: perception

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| perception.sam3.v1 | retired | True | 0-49, 3400-3449 | — |
| perception.sam3.v2 | admitted | True | 3450-3499 | — |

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
| in | COUPLED_WITH | grasp.mug | "perceived mug pose (residual observation)" |
| in | COUPLED_WITH | motion.approach | "M4: the approach targets the perceived mug" |
| in | COUPLED_WITH | verifier.placed | "mug centre and reset-frozen mat reference" |
| in | COUPLED_WITH | verifier.upright | "rim circle-fit inlier fraction" |
| in | REQUIRES | perception.bottle_cyl | "SAM3 cylinder mask" |
| in | REQUIRES | pipeline.pour_water | — |
| in | REQUIRES | place.mat | "measured mug-mat distance" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
A usable mug estimate supplies the pose and rim geometry needed by G3 and G5. Missing upright evidence remains unconfirmed.

## Flow
Estimate mug and mat from the camera; retain the reset mat reference and re-estimate the mug after moving it.

## Verified parameters
<!-- card:gen:params -->
Version: perception.sam3.v2

| Section | Key | Value |
| --- | --- | --- |
| config | clear_view_v2 | true |
| config | live_perception | true |
| config | mug_prompt_fallback | true |
| config | perception_cal_md5 | "c4263fc1f90f68d48cadf20fb67b4227" |
| artifact | cal | "runs/p4b/cal_sim640.json" |
| artifact | md5 | "c4263fc1f90f68d48cadf20fb67b4227" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| perception.sam3.v1 | retired | ZED 2i RGB-D + SAM3 'black mug'. Retired: blind after place under hand occlusion (R3-E). |

CAN_RECOVER: —
<!-- /card:gen:history -->
Try the black-cup prompt if the primary mug prompt misses. Clear the arm from the view and look again if the post-place rim fit is obscured.

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### perception.sam3.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| p21 | dev | "0-49" | 50/50 | True | mug p95 <= 1 mm | — |
| r3e_r2_measure | dev | "3400-3449" | 43/50 | False | comparison (no admission gate); admission rule is >= 90 % on fresh seeds | agents/openarm-agentbot/var/runs/r3/diag/REPORT.md |

### perception.sam3.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r3f_new_v2_base | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
| r3f_new_v2_r2 | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
<!-- /card:gen:evidence -->
