# grasp.mug
<!-- card:gen:header -->
Kind: grasp

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| grasp.mug_base.v1 | retired | True | 7000-7029 | — |
| grasp.mug_r2.v1 | retired | True | 7000-7029 | — |
| grasp.mug_base.v2 | admitted | True | 3450-3499 | 3500-3599 |
| grasp.mug_r2.v2 | admitted | True | 3450-3499 | 3500-3599 |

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
| in | COUPLED_WITH | place.mat | "in-hand pose (R3-A: R2 shifts it ~12 mm, 5 deg)" |
| in | COUPLED_WITH | recover.mug_near_mat | "shake_check and placement after the pick" |
| in | COUPLED_WITH | recover.mug_on_table | "shake_check and placement after the pick" |
| in | REQUIRES | pipeline.pour_water | — |
| in | REQUIRES | recover.mug_near_mat | "skill_pick" |
| in | REQUIRES | recover.mug_on_table | "skill_pick" |
| out | COUPLED_WITH | perception.sam3 | "perceived mug pose (residual observation)" |
| out | REQUIRES | motion.skills | "base pick constants" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
G1 checks the thumb command gap and completion of the proprioceptive lift.

## Flow
Run skill_pick from an estimated mug pose. The residual modifies the grasp and the reach guard checks the pre-closure target.

## Verified parameters
<!-- card:gen:params -->
Version: grasp.mug_r2.v2

| Section | Key | Value |
| --- | --- | --- |
| config | grasp_residual_md5 | "a37f91949652692de3a9efd5b1560d8e" |
| config | proprio_lift | true |
| config | reach_guard | true |
| config | residual_in_hand_mm | — |
| artifact | ckpt | "runs/rrl/r2_perceived/model_99.pt" |
| artifact | md5 | "a37f91949652692de3a9efd5b1560d8e" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| grasp.mug_base.v1 | retired | Base pick skill alone (R0). Retired by v2 (R3-F/G lift and reach fixes). |
| grasp.mug_r2.v1 | retired | Base pick + PPO residual (perceived obs, ckpt 99). Holds the mug at a different in-hand pose: median (148.8,-102.4,11.3) mm vs base (157.4,-106.1,3.9), about 12 mm and 5 deg. |

CAN_RECOVER: —
<!-- /card:gen:history -->
If pre-closure tracking is rejected, open and back off before trying the rotated approach from the measured joint seed. Report failure if that approach is also rejected.

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### grasp.mug_base.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r0_bench | dev | "7000-7029" | 61/90 | False | R2 gate (RESIDUAL_RL_PLAN §4) | agents/openarm-agentbot/docs/RESIDUAL_RL_PLAN.md |

### grasp.mug_r2.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r2_bench | dev | "7000-7029" | 83/90 | True | RESIDUAL_RL_PLAN §4 | agents/openarm-agentbot/docs/RESIDUAL_RL_PLAN.md |

### grasp.mug_base.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| r3f_fresh_base | admission | "3500-3549" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
| r3f_new_v2_base | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |

### grasp.mug_r2.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| r3f_fresh_r2 | admission | "3500-3549" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
| r3f_new_v2_r2 | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
<!-- /card:gen:evidence -->
