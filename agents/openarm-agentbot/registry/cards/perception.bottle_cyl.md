# perception.bottle_cyl
<!-- card:gen:header -->
Kind: perception

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| perception.bottle_cyl.v1 | candidate | True | — | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |
| pipeline.collect_pour_water.v1 | candidate |
| pipeline.pour_water.v4 | candidate |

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
<!-- /card:gen:evidence -->
