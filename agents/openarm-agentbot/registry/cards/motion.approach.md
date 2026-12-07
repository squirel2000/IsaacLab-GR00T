# motion.approach
<!-- card:gen:header -->
Kind: motion

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| motion.approach_clear.v1 | admitted | True | — | 4200-4249 |
| motion.approach_clear.v2 | admitted | True | — | 4250-4299 |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.pour_water.v2 | admitted |
| pipeline.pour_water.v3 | admitted |
| pipeline.pour_water.v4 | candidate |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | COUPLED_WITH | policy.vla_n17_150k | "M4: VLA start state at the pick handoff (arrival path)" |
| out | COUPLED_WITH | perception.sam3 | "M4: the approach targets the perceived mug" |
| out | REQUIRES | motion.skills | "M4: approach pose from SKILLS" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
Compare measured and commanded hand poses at arrival; bench evidence checks arrival without sweeping the mug.

## Flow
Call run_skill_to_approach with the estimated mug and clear-path setting. Approach from above before descending to the handoff pose. [ev:m5b_llm001]

## Verified parameters
<!-- card:gen:params -->
Version: motion.approach_clear.v2

| Section | Key | Value |
| --- | --- | --- |
| artifact | code | "openarm_agent/runtime/robo_api.py clear_path" |
| artifact | graph_args | {"clear_m": 0.01} |
| artifact | proposal | "runs/m5_asl/live5/proposal.json" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
A direct low sweep can tip the mug before the VLA takes over. The admitted clear path inserts overhead legs. [ev:m5b_llm001]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### motion.approach_clear.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m4_fresh_v2 | admission | "4200-4249" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |
| m4b_clear4 | dev | "36 seeds (REPORT.md)" | 35/36 | True | 0 knock-over / 0 shift > 5 mm; reach except kinematic-limit seeds | agents/openarm-agentbot/var/runs/m4/REPORT.md |

### motion.approach_clear.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m5_fresh_llm | admission | "4250-4299" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
| m5b_llm001 | dev | "36 seeds (m4 REPORT.md)" | 35/36 | True | 0 knock-over / 0 shift; reach except kinematic-limit seeds; = gate prediction | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |
<!-- /card:gen:evidence -->
