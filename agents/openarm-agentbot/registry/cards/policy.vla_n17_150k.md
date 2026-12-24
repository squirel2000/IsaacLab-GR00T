# policy.vla_n17_150k
<!-- card:gen:header -->
Kind: policy

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| policy.vla_n17_150k.v1 | admitted | True | 0-49 | — |
| policy.vla_n17_150k.v2 | admitted | True | — | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.pour_water.v0 | admitted |
| pipeline.pour_water.v1 | admitted |
| pipeline.pour_water.v2 | admitted |
| pipeline.pour_water.v3 | admitted |
| pipeline.pour_water.v4 | admitted |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | COUPLED_WITH | stop.vla | "the policy's grip and release timing" |
| in | REQUIRES | pipeline.pour_water | — |
| out | COUPLED_WITH | motion.approach | "M4: VLA start state at the pick handoff (arrival path)" |
| out | COUPLED_WITH | motion.skills | "handoff poses at the VLA segment starts" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
The pick and place outcomes are determined by the proprioceptive stops and checked by G1 and G5.

## Flow
Call vla_act after the scripted approach. The policy acts from camera observations and the hybrid holds the right arm during the segment.

## Verified parameters
<!-- card:gen:params -->
Version: policy.vla_n17_150k.v2

| Section | Key | Value |
| --- | --- | --- |
| config | vla_hold | "right" |
| config | vla_hybrid | true |
| config | vla_segment_steps | 400 |
| artifact | checkpoint | "artifacts/checkpoints/fluxvla/gr00t_n17/retrain_1205/N1_7_fluxvla_pourwater_sim0519_150k_b32x1_resume30k_4090_1207/checkpoints/step-150000-epoch-04-loss=0.0028.safetensors" |
| artifact | md5 | "36054e1e5c0aa5b9606e4e0ef5443900" |
| artifact | server | "192.168.32.185:3333" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A weak grasp can release the mug during pick; a timed-out or off-centre placement should route through the graph's failure handling. [ev:m5_imp_c_llm]

## Typical cost
The configured segment cap is 400 env steps. Typical steps, wall time, and LLM tokens are not recorded. [ev:m5_imp_b_llm]

## Evidence
<!-- card:gen:evidence -->
### policy.vla_n17_150k.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m15_gt | dev | "0-49" | 50/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |
| m4_imp_b_v2 | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |
| m5_imp_b_llm | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
| p32 | dev | "0-49" | 49/50 | True | >= P3 baseline | — |

### policy.vla_n17_150k.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r1216_v3_fresh | rerun | "4250-4299" | 50/50 | True | >= v3 with policy v1 (50/50) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v3_imp_b | rerun | "0-49" | 50/50 | True | >= v3 with policy v1 (50/50) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v3_imp_c | rerun | "4100-4149" | 49/50 | True | >= v3 with policy v1 (49/50) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
<!-- /card:gen:evidence -->
