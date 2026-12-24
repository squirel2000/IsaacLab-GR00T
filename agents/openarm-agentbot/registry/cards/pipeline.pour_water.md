# pipeline.pour_water
<!-- card:gen:header -->
Kind: pipeline

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| pipeline.pour_water.v0 | admitted | False | 0-49 | — |
| pipeline.pour_water.v1 | admitted | True | 0-49 | 4100-4199 |
| pipeline.pour_water.v2 | admitted | True | — | 4200-4249 |
| pipeline.pour_water.v3 | admitted | True | — | 4250-4299 |
| pipeline.pour_water.v4 | admitted | True | — | 4300-4349 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| out | REQUIRES | grasp.mug | — |
| out | REQUIRES | motion.skills | — |
| out | REQUIRES | perception.sam3 | — |
| out | REQUIRES | place.mat | — |
| out | REQUIRES | policy.vla_n17_150k | — |
| out | REQUIRES | recover.bottle_knocked | — |
| out | REQUIRES | recover.mug_near_mat | — |
| out | REQUIRES | recover.mug_on_table | — |
| out | REQUIRES | recover.mug_tipped | — |
| out | REQUIRES | stop.vla | — |
| out | REQUIRES | verifier.holding | — |
| out | REQUIRES | verifier.placed | "pour gate" |
| out | REQUIRES | verifier.upright | — |
| out | VERIFIED_BY | verifier.placed | "pour gate after the VLA place" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
G5 checks that the released mug is upright and at the mat before pouring. The deploy path ends after the scripted pour returns.

## Flow
Given reset mug and mat estimates, run the clear approach, the VLA pick and place segments with proprioceptive stops, then the placement gate and scripted pour. Dispatch recovery from the observed failure.

## Verified parameters
<!-- card:gen:params -->
Version: pipeline.pour_water.v4

| Section | Key | Value |
| --- | --- | --- |
| config | deploy_verifiers | true |
| config | domain_rand | true |
| config | fixed_head_camera | true |
| config | look_away | "0,0.15,0.10" |
| config | reset_check | true |
| config | right_idle_shift | "-0.015,-0.03,0.015" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A weak VLA grasp or release off the mat can route to scripted recovery. Give up if the mug is tipped or the bottle is knocked over. [ev:m5_imp_c_llm]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded. The regular graph executes without LLM calls.

## Evidence
<!-- card:gen:evidence -->
### pipeline.pour_water.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m15_gt | dev | "0-49" | 50/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |

### pipeline.pour_water.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m15_dep | dev | "0-49" | 50/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |
| m15_fresh | admission | "4100-4149" | 48/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |
| m3_fresh_g5v1 | admission | "4150-4199" | 48/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m3/REPORT.md |

### pipeline.pour_water.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m4_fresh_v2 | admission | "4200-4249" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |
| m4_imp_b_v2 | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |
| m4_imp_c_v2 | rerun | "4100-4149" | 48/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |

### pipeline.pour_water.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m5_fresh_llm | admission | "4250-4299" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
| m5_imp_b_llm | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
| m5_imp_c_llm | rerun | "4100-4149" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |

### pipeline.pour_water.v4

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r1216_v4_fresh | admission | "4300-4349" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v4_imp_b | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v4_imp_c | rerun | "4100-4149" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
<!-- /card:gen:evidence -->
