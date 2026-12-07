# recover.bottle_knocked
<!-- card:gen:header -->
Kind: recovery

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| recover.bottle_knocked.v1 | admitted | True | — | — |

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

CAN_RECOVER: bottle_knocked
<!-- /card:gen:header -->

Review: draft

## Judging
A bottle classified as knocked over is an abort outcome. The evidence records agent give-ups; a deploy-side recovery verifier is not recorded. [ev:give_ups]

## Flow
Use the classified bottle-knocked failure to select the abort skill. It returns the abort outcome.

## Verified parameters
<!-- card:gen:params -->
Version: recover.bottle_knocked.v1

| Section | Key | Value |
| --- | --- | --- |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: bottle_knocked
<!-- /card:gen:history -->
No recovery program is recorded for a knocked bottle. [ev:give_ups]

## Typical cost
Typical wall time and LLM tokens are not recorded. The abort skill does not issue motion.

## Evidence
<!-- card:gen:evidence -->
### recover.bottle_knocked.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| give_ups | other | "hybrid:15,21" | 2/2 | True | >= 2 agreeing give-ups | — |
<!-- /card:gen:evidence -->
