# recover.mug_on_table
<!-- card:gen:header -->
Kind: recovery

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| recover.mug_on_table.v1 | rejected | True | — | 3210-3229 |
| recover.mug_on_table.v2 | candidate | True | — | — |
| recover.mug_on_table.v3 | rejected | True | — | 3300-3329 |
| recover.mug_on_table.v4 | admitted | True | 3600-3649 | 3650-3699 |
| recover.mug_on_table.v5 | rejected | True | — | — |
| recover.mug_on_table.v6 | rejected | True | — | — |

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

CAN_RECOVER: mug_on_table
<!-- /card:gen:header -->

Review: draft

## Judging
G1 checks the scripted grasp and lift. G5 checks the upright placement before pouring.

## Flow
For an upright mug on the table, release, estimate, skill_pick, shake_check, skill_place, and pour. [ev:m14_fresh_r2]

## Verified parameters
<!-- card:gen:params -->
Version: recover.mug_on_table.v4

| Section | Key | Value |
| --- | --- | --- |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| recover.mug_on_table.v1 | rejected | Applies when the mug is upright on the table, not held or placed, and the bottle is upright; proceed to placement only after the grasp passes shake_check and pour only after successful placement. |
| recover.mug_on_table.v3 | rejected | revised from verification failures of v1 (python reply) |
| recover.mug_on_table.v5 | rejected | — |
| recover.mug_on_table.v6 | rejected | — |

CAN_RECOVER: mug_on_table
<!-- /card:gen:history -->
The pick can hit an arm limit at extreme mug yaw. With an obscured rim after place, park the arm and recheck upright. [ev:m14_fresh_r2]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### recover.mug_on_table.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| verify:recover.mug_on_table.v1 | admission | [3210, 3211, 3212, 3213, 3214, 3215, 3216, 3217, 3218, 3219, 3220, 3221, 3222, 3223, 3224, 3225, 3226, 3227, 3228, 3229] | 16/20 | False | >= 90 % | — |

### recover.mug_on_table.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |

### recover.mug_on_table.v3

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| verify:recover.mug_on_table.v3 | admission | [3300, 3301, 3302, 3303, 3304, 3305, 3306, 3307, 3308, 3309, 3310, 3311, 3312, 3313, 3314, 3315, 3316, 3317, 3318, 3319, 3320, 3321, 3322, 3323, 3324, 3325, 3326, 3327, 3328, 3329] | 25/30 | False | >= 90 % | — |

### recover.mug_on_table.v4

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m14_diag_base | dev | "3600-3649" | 50/50 | True | >= 45/50 per grasp | agents/openarm-agentbot/var/runs/m1_4/REPORT.md |
| m14_diag_r2 | dev | "3600-3649" | 50/50 | True | >= 45/50 per grasp | agents/openarm-agentbot/var/runs/m1_4/REPORT.md |
| m14_fresh_base | admission | "3650-3699" | 47/50 | True | >= 45/50 per grasp | agents/openarm-agentbot/var/runs/m1_4/REPORT.md |
| m14_fresh_r2 | admission | "3650-3699" | 48/50 | True | >= 45/50 per grasp | agents/openarm-agentbot/var/runs/m1_4/REPORT.md |

### recover.mug_on_table.v5

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |

### recover.mug_on_table.v6

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
<!-- /card:gen:evidence -->
