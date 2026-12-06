# stop.vla
<!-- card:gen:header -->
Kind: stop

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| stop.vla_gt.v0 | admitted | False | 0-49 | — |
| stop.vla_proprio.v1 | admitted | True | 0-49 | 4100-4149 |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.pour_water.v0 | admitted |
| pipeline.pour_water.v1 | admitted |
| pipeline.pour_water.v2 | admitted |
| pipeline.pour_water.v3 | admitted |
| pipeline.pour_water.v4 | candidate |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | REQUIRES | pipeline.pour_water | — |
| out | COUPLED_WITH | policy.vla_n17_150k | "the policy's grip and release timing" |
| out | COUPLED_WITH | verifier.holding | "shared thumb gap threshold" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
The pick stop needs a sustained thumb gap and a measured hand lift. The place stop waits for a policy re-grip followed by an open hand. [ev:m15_fresh]

## Flow
Pass the pick or release predicate to vla_act; update it on each step from hand commands and measured proprioception.

## Verified parameters
<!-- card:gen:params -->
Version: stop.vla_proprio.v1

| Section | Key | Value |
| --- | --- | --- |
| config | vla_stops | {"pick": {"close_steps": 3, "gap_rad": 0.0445, "lift_m": 0.02, "open_steps": 3}, "place": {"close_steps": 3, "gap_rad": 0.0445, "open_steps": 3}} |
| artifact | code | "openarm_agent/vla/stops.py" |
| artifact | md5 | "0fd43d5f" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A transient gap or an initial open hand does not indicate a completed segment. Check holding or placement after the stop. [ev:m15_fresh]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### stop.vla_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m15_gt | dev | "0-49" | 50/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |

### stop.vla_proprio.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m15_dep | dev | "0-49" | 50/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |
| m15_fresh | admission | "4100-4149" | 48/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m1_5/REPORT.md |
| m4_imp_c_v2 | rerun | "4100-4149" | 48/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |
| m5_imp_c_llm | rerun | "4100-4149" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
<!-- /card:gen:evidence -->
