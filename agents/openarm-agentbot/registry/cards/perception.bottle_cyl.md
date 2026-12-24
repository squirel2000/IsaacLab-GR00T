# perception.bottle_cyl
<!-- card:gen:header -->
Kind: perception

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| perception.bottle_cyl.v1 | admitted | True | — | 4300-4349 |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.collect_pour_water.v1 | candidate |
| pipeline.pour_water.v4 | admitted |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| out | REQUIRES | perception.sam3 | "SAM3 cylinder mask" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
_TODO_

## Flow
_TODO_

## Verified parameters
<!-- card:gen:params -->
Version: perception.bottle_cyl.v1

| Section | Key | Value |
| --- | --- | --- |
| config | bottle_cyl | {"bias_xy_m": [0.0, 0.0], "fit": "circle", "prompt": "cylinder", "root_below_top_m": 0.075, "yaw_deg": 0.0} |
<!-- /card:gen:params -->
_TODO_

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
_TODO_

## Typical cost
_TODO_

## Evidence
<!-- card:gen:evidence -->
### perception.bottle_cyl.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r1216_pour_check | calibration | "20 capture seeds" | 20/20 | True | pick/pour/place waypoint error within the skill tolerance | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v4_fresh | admission | "4300-4349" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v4_imp_b | rerun | "0-49" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
| r1216_v4_imp_c | rerun | "4100-4149" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
<!-- /card:gen:evidence -->
