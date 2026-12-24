# perception.pouch_sim_gt
<!-- card:gen:header -->
Kind: perception

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| perception.pouch_sim_gt.v0 | admitted | False | — | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | REQUIRES | verifier.pouch_carry_gt | "pouch pose" |
| in | REQUIRES | verifier.pouch_in_tray_gt | "pouch and tray poses" |
| in | REQUIRES | verifier.pouch_lift_gt | "pouch pose" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: draft

## Judging
Simulator truth: the target pouch's FEM node centroid with a planar yaw (x = short axis toward +x), and the tray floor centre. Reference only: any graph using it is not deployable.

## Flow
Pose source of graph.collect.packing.v1 in M3a (plan, checks, re-plans).

## Verified parameters
<!-- card:gen:params -->
Version: perception.pouch_sim_gt.v0

| Section | Key | Value |
| --- | --- | --- |
| config | pouch | "target_pouch_pose: FEM node centroid + planar PCA yaw (short axis toward +x)" |
| config | tray | "plate_pose: floor slab centre" |
<!-- /card:gen:params -->
No parameters.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
Replaced in M3b by SAM3 + head depth.

## Typical cost
Free.

## Evidence
<!-- card:gen:evidence -->
### perception.pouch_sim_gt.v0

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
<!-- /card:gen:evidence -->
