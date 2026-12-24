# graph.pour_water
<!-- card:gen:header -->
Kind: graph

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| graph.pour_water.v0 | admitted | False | 0-49 | — |
| graph.pour_water.v1 | admitted | True | — | 4150-4199 |
| graph.pour_water.v2 | admitted | True | — | 4200-4249 |
| graph.pour_water.v3 | admitted | True | — | 4250-4299 |
| graph.pour_water.v4 | admitted | True | — | 4300-4349 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
_TODO_

## Flow
_TODO_

## Verified parameters
<!-- card:gen:params -->
Version: graph.pour_water.v4

| Section | Key | Value |
| --- | --- | --- |
| artifact | graph | "registry/graph_pour_water_v4.json" |
| artifact | md5 | "e27460196f464237e25620691df3e1ea" |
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
### graph.pour_water.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m3_eq_v0 | dev | "0-49" | 50/50 | True | >= 48/50, differences traced to VLA segments | agents/openarm-agentbot/var/runs/m3/REPORT.md |

### graph.pour_water.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m3_fresh_g5v1 | admission | "4150-4199" | 48/50 | True | >= P4.1 (95.8 %) | agents/openarm-agentbot/var/runs/m3/REPORT.md |

### graph.pour_water.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m4_fresh_v2 | admission | "4200-4249" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m4/REPORT.md |

### graph.pour_water.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m5_fresh_llm | admission | "4250-4299" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m5_asl/REPORT.md |

### graph.pour_water.v4

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r1216_v4_fresh | admission | "4300-4349" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/v4_admit_1216/REPORT.md |
<!-- /card:gen:evidence -->
