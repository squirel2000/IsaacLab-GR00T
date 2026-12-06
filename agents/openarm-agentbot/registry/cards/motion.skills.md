# motion.skills
<!-- card:gen:header -->
Kind: motion

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| motion.skills.v1 | admitted | True | 0-49 | — |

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
| in | COUPLED_WITH | policy.vla_n17_150k | "handoff poses at the VLA segment starts" |
| in | REQUIRES | grasp.mug | "base pick constants" |
| in | REQUIRES | motion.approach | "M4: approach pose from SKILLS" |
| in | REQUIRES | pipeline.pour_water | — |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
Approach arrival can be checked from measured hand pose. G5 verifies placement before the right-hand pour.

## Flow
Give run_skills a collector flow and the available target poses. It plays the approach, carry, retract, or pour waypoints and returns waypoint and step counts.

## Verified parameters
<!-- card:gen:params -->
Version: motion.skills.v1

| Section | Key | Value |
| --- | --- | --- |
| config | gr00t_script | "gr00t_script_a9d39203" |
| config | skills_override_md5 | — |
| artifact | snapshot | "~/Gits/openarm_agent_snapshot/gr00t_script_a9d39203" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
The open-loop pour can lose the bottle. The reported failure reached the pour after the mug was already placed. [ev:m14_fresh_r2]

## Typical cost
Typical env steps, wall time, and LLM tokens are not recorded.

## Evidence
<!-- card:gen:evidence -->
### motion.skills.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| p32 | dev | "0-49" | 49/50 | True | >= P3 baseline | — |
<!-- /card:gen:evidence -->
