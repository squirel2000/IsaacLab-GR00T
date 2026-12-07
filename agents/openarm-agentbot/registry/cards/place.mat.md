# place.mat
<!-- card:gen:header -->
Kind: place

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| place.mat_open.v1 | rejected | True | 3400-3449 | — |
| place.mat_measure.v1 | admitted | True | 3400-3499 | 3550-3599 |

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
| in | REQUIRES | recover.mug_near_mat | "skill_place" |
| in | REQUIRES | recover.mug_on_table | "skill_place" |
| out | COUPLED_WITH | grasp.mug | "in-hand pose (R3-A: R2 shifts it ~12 mm, 5 deg)" |
| out | REQUIRES | perception.sam3 | "measured mug-mat distance" |
| out | VERIFIED_BY | verifier.placed | "re-place threshold RETRY_DIST_MM" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
- Placed = verifier G5 (`verifier.placed_g5.v1`): the hand is open (grasp off, thumb gap below THUMB_GAP_RAD), the
  perceived mug is upright, and its xy centre is within PLACED_DIST_MM = 13.5 mm of the mat reference perceived at reset
  (verify/deploy_verifiers.py: `status`, PLACED_DIST_MM). Only camera and proprioception signals are read; the
  simulator's own success flag is used for scoring, never for this decision.
- Upright = G3 (`verifier.upright_g3.v1`, UPRIGHT_CIRCLE_FRACTION = 0.60).

## Flow
1. Input: the left hand holds the mug (G1 passed) and the mat pose comes from live perception (`perception.sam3`).
2. `skill_place`: the SKILLS place entry carries the mug to the place approach above the estimated mat and lowers it
   (`place_mode = "measure"`), then opens the hand.
3. The arm parks out of the camera's line of sight and the mug-mat offset is perceived again.
4. Upright and offset > RETRY_DIST_MM = 12 mm: one re-place with the measured offset compensated
   (verify/deploy_verifiers.py: RETRY_DIST_MM). Never more than one.
5. Output: G5's decision; the pour gate refuses to pour unless it passes.

## Verified parameters
<!-- card:gen:params -->
Version: place.mat_measure.v1

| Section | Key | Value |
| --- | --- | --- |
| config | place_mode | "measure" |
<!-- /card:gen:params -->

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| place.mat_open.v1 | rejected | Open-loop place skill. Rejected: coupled to the grasp's in-hand pose. |

CAN_RECOVER: —
<!-- /card:gen:history -->
- **Open-loop place breaks when the grasp changes.** The open-loop put-down assumes the base grasp's in-hand pose; the
  R2 residual grasp holds the mug about 12 mm / 5° away from it, and the same place fell from 44/50 to 34/50
  [ev:r3e_base_open] [ev:r3e_r2_open]. Fix: measure after placing and re-place once (`place.mat_measure.v1`).
  Rule: a place skill is COUPLED_WITH the grasp; a new grasp version needs a place rerun.
- **Blind after place.** With `perception.sam3.v1` the hand occluded the mug after release (blind after place 13/49),
  so the measured place reached only 43/50 [ev:r3e_r2_measure]. Fix: `perception.sam3.v2` ('black cup' fallback
  prompt + a second clear view): 50/50 on the dev seeds [ev:r3f_new_v2_base] [ev:r3f_new_v2_r2], then 49/50 per grasp
  on fresh seeds [ev:m13_dep_base] [ev:m13_dep_r2].
- A mug that ends tipped is not re-placed (G3 fails): recovery classifies it as `mug_tipped` and gives up
  (`recover.mug_tipped.v1`).

## Typical cost
- LLM tokens: 0 (scripted skill).
- Env steps and wall time per place: not recorded in the registry.

## Evidence
<!-- card:gen:evidence -->
### place.mat_open.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| r3e_base_open | dev | "3400-3449" | 44/50 | False | comparison (no admission gate); admission rule is >= 90 % on fresh seeds | agents/openarm-agentbot/var/runs/r3/diag/REPORT.md |
| r3e_r2_open | dev | "3400-3449" | 34/50 | False | comparison (no admission gate); admission rule is >= 90 % on fresh seeds | agents/openarm-agentbot/var/runs/r3/diag/REPORT.md |

### place.mat_measure.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| m13_dep_base | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| m13_dep_r2 | admission | "3550-3599" | 49/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md |
| r3e_r2_measure | dev | "3400-3449" | 43/50 | False | comparison (no admission gate); admission rule is >= 90 % on fresh seeds | agents/openarm-agentbot/var/runs/r3/diag/REPORT.md |
| r3f_new_v2_base | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
| r3f_new_v2_r2 | dev | "3450-3499" | 50/50 | True | >= 90 % on fresh seeds (M1 admission) | agents/openarm-agentbot/var/runs/r3/fix/REPORT.md |
<!-- /card:gen:evidence -->
