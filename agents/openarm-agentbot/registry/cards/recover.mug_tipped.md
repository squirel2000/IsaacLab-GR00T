# recover.mug_tipped
<!-- card:gen:header -->
Kind: recovery

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| recover.mug_tipped.v1 | admitted | True | — | — |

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

CAN_RECOVER: mug_tipped
<!-- /card:gen:header -->

Review: draft

## Judging
A mug classified as tipped is an abort outcome. G3 can report the rim as not upright; the give-up evidence does not demonstrate a regrasp. [ev:give_ups]

## Flow
Use the classified mug-tipped failure to select the abort skill. It returns the abort outcome.

## Verified parameters
<!-- card:gen:params -->
Version: recover.mug_tipped.v1

| Section | Key | Value |
| --- | --- | --- |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: mug_tipped
<!-- /card:gen:history -->
No recovery program is recorded for a tipped mug. [ev:give_ups]

## Typical cost
Typical wall time and LLM tokens are not recorded. The abort skill does not issue motion.

## Evidence
<!-- card:gen:evidence -->
### recover.mug_tipped.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| give_ups | other | "hybrid:39,40" | 2/2 | True | >= 2 agreeing give-ups | — |
<!-- /card:gen:evidence -->
