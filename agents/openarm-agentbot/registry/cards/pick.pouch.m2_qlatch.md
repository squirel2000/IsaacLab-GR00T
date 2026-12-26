# pick.pouch.m2_qlatch
<!-- card:gen:header -->
Kind: grasp

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| pick.pouch.m2_qlatch.v1 | retired | True | 2000-2099 | — |
| pick.pouch.m2_qlatch.v2 | admitted | True | 2060-2139, 3020-3039 | 6300-6449 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| in | COUPLED_WITH | place.tray | "in-hand pouch pose: an off-centre pinch swings more in the carry and crosses the wall lower (R9)" |
| out | VERIFIED_BY | verifier.pouch_lift_gt | "M3a hold check (pouch rise at wrist +5 cm)" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-26)

## Judging
Success is the pouch ending in the tray (pouch-centre Chebyshev distance to the tray centre <= 60.5 mm). For the pick: the pouch rises with the hand (lift >= 20 mm) and stays in the pinch through the carry; failure classes are no lift (missed or partial pinch), drop (slip > 30 mm after the lift) and off tray. The deciding quantity is the index-tip start height at the close onset (last step at the open level): <= 14 mm above the table pinches, 16-27 mm closes over the pouch. [ev:packing_r7]
Nominal start is about 3 mm, with the tips pressing on the 7.5 mm pouch. [ev:packing_m2_3d] These are simulator-truth checks; at run time the hold check uses the wrist and head cameras (verifier.pouch_in_hand, verifier.pouch_lift).

## Flow
From the pouch pose (node centroid and planar-PCA yaw; x along the short axis signed toward env +x, z up): approach 12 cm above the target, pre-target 1 cm above it with the open pattern (t 0.31), then descend. The 30-step closing ramp (t 0.31 to 0.56) starts mid-descent, about 6 mm below the pre-target; the pinch dwells before the lift, then leaves 8 cm up and hands over to place.tray. Each episode's grasp yaw and approach path come from motion_select (offline Pink preview of grasp yaw +-30 deg x path). Closing drags the pouch skin together, the pouch arches between the tips and is caught. [ev:packing_m2_3d]
Beside the tray the five fingertips must also stay >= 5 mm from the perceived tray wall over the descent and the pinch. When the plain grasp does not, motion_select moves it along the bag in 4 mm steps up to 16 mm, then turns it 10 deg and moves it; larger turns come unmoved, and moved only when nothing else keeps 2 mm. The place moves back by the same shift, so the bag lands on the same spot [ev:packing_tray_gap_offline] [ev:packing_sata_shift_sweep]. The Q-Latch limit comes from the +-15 mm pose tolerance [ev:packing_r9]; the shift itself has not run on this bag.

## Verified parameters
<!-- card:gen:params -->
Version: pick.pouch.m2_qlatch.v2

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.12 |
| config | leave_dz_m | 0.08 |
| config | phase | "right_m2_qlatch_pinch (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)" |
| config | pinch | "pouch_pinch(t): index 1.6 t, middle / ring / pinky 1.6, thumb pitch 0.58 t, thumb yaw 1.0; open pattern t 0.31" |
| config | pinch_t | 0.56 |
| config | pinch_t_source | "collector 0.53 + dclose 0.03 through --pick_sweep (an agentbot override in M3)" |
| config | pinch_window | "index-tip start <= 14 mm above the table at the close onset (nominal ~3 mm)" |
| config | pre_target_dz_m | 0.01 |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry" |
| config | target_rel_pose | {"euler_xyz_deg": [-104.329, 35.918, -8.3], "pos_m": [-0.08964, 0.00607, 0.14633]} |
| config | tray_gate | "motion_select keeps the five fingertips >= 5 mm from the perceived tray wall over descent and pinch; else it moves the grasp along the bag in 4 mm steps, up to 16 mm, then turns it by 10 deg and moves it (larger turns are moved only when nothing else keeps 2 mm); the place moves back by the same shift (verify/packing_reach.py, runtime/motion_variants.py)" |
<!-- /card:gen:params -->
Tolerance at pinch t 0.56: planar pouch-pose error dx, dy +-15 mm and yaw +-10 deg 40/40 [ev:packing_r9]; hand-frame half range (dx, dy <= 7.5 mm, dz -3..+6 mm, hand-axis rotations <= 5 deg) 40/40 [ev:packing_r8]; full range (+-15 mm, dz -6..+12 mm, +-10 deg) 34/40. [ev:packing_r7]
Index-tip height sensitivity: hand-axis yaw -1 deg gives +1.87 mm (the hand z axis is nearly horizontal, along the pouch's long axis, and the tip is 186 mm off it), dz 1:1, roll 0.17 and pitch 0.37 mm/deg, planar pouch-frame error 0.
M3b perception budget: planar +-15 mm and +-10 deg, z -3..+6 mm, tilt +-5 deg. The combination is modelled (tip start <= ~11 mm), not simulated.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |
| pick.pouch.m2_qlatch.v1 | retired | Collector pinch t 0.53. Retired by v2: under pose error the pinch slipped (R6: 6 drops and 5 early slips, all fixed at t 0.56 in R7, 0 regressions). |

CAN_RECOVER: —
<!-- /card:gen:history -->
- The pinch slips after closing (lift 7-19 mm, then out) at t <= 0.53 under pose error. Fix: t 0.56, which recovered all 11 with 0 regressions. [ev:packing_r6]
- Clean miss: the tips close over the pouch when the start is > 14 mm above the table (hand-axis yaw <= -6 deg plus dz > 0). Keep the start inside the window. If the real height or hand-eye error can exceed it, descend open until the index joint deflects (proprioceptive touch), then close. [ev:packing_r7]
- Partial pinch from a low start (tips pressed on the table, seed 2085): a boundary case that succeeds at half range. [ev:packing_r8]
- Reach: the collector path hits the right joint1 lower limit on 6.3 % of 300 sampled layouts. motion_select leaves 2/300 unreachable offline.
- An off-centre pinch (planar error) swings more in the carry (centroid motion up to 26.6 mm vs 17.1 nominal) and crosses the wall lower (27.2 mm minimum). No failure so far. [ev:packing_r9]

## Typical cost
About 610 env steps per episode (max about 720 of the 900-step limit) and about 154 s wall per episode on the RTX 4090 (one env, Newton, cameras on). No LLM tokens (scripted).

## Contract
Runtime interface of this node (schema agents/shared/skillkit/references/skill_contract.md; failure codes in agents/shared/commons/failures/pick.yaml). Read by skill-lint and, for agent-stepped skills, by the SKILL.md view.

```yaml
schema: skillkit/contract@1
review: "reviewed (Ting-Ying, 2026-12-26)"
verb: pick
agent_stepped: false            # scripted inside graph.collect.packing.v3; the agent never steps it
applies_when:
  - id: flat_pouch_on_table
    cond: 'a flat soft pouch lies film side up on the table inside the head camera view'
    check: 'perception.pouch_sam3 returns a mask and a fitted pouch frame'
    src: spec
    ev: 'D6 (2026-12-21); graph v3 2026-12-26'
  - id: pinch_reachable
    cond: 'the planned pinch pose and its approach are IK-feasible for the picking arm and clear of the tray wall'
    check: 'motion_select preview of the pick plan before execution: joint limits, fingertips to the perceived tray wall'
    src: script
    ev: 'D6 (2026-12-21); graph v3 2026-12-26'
  - id: two_finger_pinch
    cond: 'the hand closes thumb and index on the pouch edge (O6 pinch, no suction)'
    check: 'agents/shared/commons/embodiments/openarm_o6.yaml hands'
    src: spec
    ev: 'D6 (2026-12-21); graph v3 2026-12-26'
embodiment: openarm_o6          # right arm, O6 hand
objects: ["pouch.m2_qlatch: Q-Latch pouch about 50 x 81 x 7.5 mm, soft"]
inputs:
  - {name: pouch_pose, frame: world, unit: "m, quaternion", from: "perception.pouch_sam3 plan look",
     note: "depth-point centroid and planar-PCA yaw; x along the short axis signed toward env +x, z up"}
  - {name: grasp_plan, from: motion_select, note: "grasp yaw within +-30 deg, approach path and, beside the tray, a shift along the bag up to 16 mm; from an offline Pink IK preview"}
outputs:
  - {name: hand_state, note: "pinch closed at t 0.56, wrist 5 cm above the closing point (the hold point)"}
  - {name: event, fields: [attempt, hold_point_reached]}
pre:
  - "target pouch seen lying on the table at the plan look: ready; not seen: not_ready (PICK_NOT_FOUND)"
  - "table-plane camera fit succeeds; otherwise uncertain, look again before acting"
  - "motion_select returns a grasp yaw and path inside the joint limits; otherwise not_ready (PICK_UNREACHABLE)"
  - "beside the tray: the five fingertips keep >= 5 mm from the perceived tray wall over descent and pinch, else the grasp is shifted along the bag; when no grasp keeps it, the one with the largest gap is used"
  - "hand open (pattern t 0.31) and clear of the pouch; after a failed attempt the wrist retreats before the new look"
post: "at wrist +5 cm the wrist camera sees a bag in the hand and the head camera does not see the target untouched on the table (verifier.pouch_in_hand); when the wrist is unsure, the target is no longer seen lying within 5 cm of its planned spot (verifier.pouch_lift); node hold_check"
outcomes:
  lifted: reached               # motion finished at the hold point; holding is decided by hold_check
  held: reached                 # hold_check
  missed: stalled               # hold_check -> PICK_MISS
budget:
  steps: 463
  retries: 2                    # MAX_PICK_ATTEMPTS 3 per episode, shared by regrasp, recover_drop and repick
  source: "pick + hold check p99 308 steps x 1.5 over the 50 admission episodes (median 234) [ev:packing_m3b_admission]; graph v3 on Isaac Lab 3.1 stays inside: p99 287, median 232 [ev:packing_v3_admission_lab31]; episode cap 2400 steps"
monitor:
  - "lift: wrist rise above the closing plateau, every step (proprioception); the lift segment ends at 50 mm"
  - "open item: no contact or stall monitor inside the pick; a wrist that never reaches the hold point still returns lifted (hold_point_reached false is reported, not mapped to a status)"
requires:
  - "perception.pouch_sam3.v1: SAM3 server (HTTP, port 8114) and head_cam rgb + depth"
  - "verifier.pouch_in_hand.v1: right wrist camera rgb + depth and the hand template of this grasp (t 0.56)"
  - "motion_select: Pink IK preview of the right arm (CPU)"
  - "runner flags --pinch_dwell --motion_select --paced --place_clearance --place_carry"
binding:
  - {key: pinch_t, value: 0.56, evidence: "[ev:packing_r7]", note: "collector 0.53 + 0.03; 0.53 slipped under pose error"}
  - {key: target_rel_pose, value: "pos (-0.08964, 0.00607, 0.14633) m, euler xyz (-104.329, 35.918, -8.3) deg, pouch frame", evidence: "[ev:packing_m2_3d]"}
  - {key: "approach / pre-target / leave dz", value: "0.12 / 0.01 / 0.08 m", evidence: "[ev:packing_m2_3d]"}
  - {key: tray_gate, value: "fingertips >= 5 mm from the perceived tray wall; shift along the bag <= 16 mm in 4 mm steps", evidence: "[ev:packing_tray_gap_offline]", note: "the shift itself has not run on this bag"}
  - {key: pinch_window, value: "index-tip start <= 14 mm above the table at the close onset, nominal about 3 mm", evidence: "[ev:packing_r7]"}
couples:
  - "pinch_t <-> pouch thickness and stiffness (Q-Latch 7.5 mm); the SATA and tie-bag pouches have their own pick nodes"
  - "pre_target_dz and grasp yaw <-> pinch window: hand-axis yaw -1 deg raises the index tip 1.87 mm, dz moves it 1:1"
  - "pinch_t <-> hand template of verifier.pouch_in_hand: a new closure needs a new template"
  - "shift along the bag <-> place target: the place moves back by the same shift, so the bag lands on the same spot"
  - "HOLD_NEAR_M 0.05 (hold check radius) <-> HOLD_WRIST_RISE_M 0.05 (lift height): a lower lift needs a smaller radius"
coupled_with:
  - {node: place.tray, interface: "in-hand pouch pose: an off-centre pinch swings up to 26.6 mm (17.1 nominal) in the carry and crosses the wall lower (27.2 mm minimum)",
     tolerance: "planar pinch offset <= 15 mm", evidence: "[ev:packing_r9]"}
  - {node: "dataset packing0_agentic_m4 (900 episodes, 2026-12-12)", interface: "recorded with this pick version",
     tolerance: "a new pick version re-collects or tags the affected episodes"}
symptoms:
  - {code: PICK_MISS, detect: "hold check at wrist +5 cm: the wrist camera sees an empty hand, or is unsure while the head camera still sees the target lying within 5 cm of its planned spot",
     resume_when: "plan look ready again (bag found lying, reachable), wrist retreated, attempts < 3", evidence: "[ev:packing_r11]"}
  - {code: PICK_MISS_HIDDEN, detect: "a missed bag hidden under the hand: the head camera reads held (1 of 4 misses [ev:packing_r11]), the wrist camera sees an empty hand",
     resume_when: "as PICK_MISS; when the wrist is unsure: carry check or tray gate sees the bag", evidence: "[ev:packing_in_hand_confirm]"}
  - {code: PICK_WRONG_OBJECT, detect: "hold check: the wrist camera sees a bag in the hand while the head camera sees the target where it was planned (verifier.pouch_in_hand)",
     resume_when: "as PICK_MISS", evidence: "[ev:packing_v3_other_bag]"}
  - {code: PICK_SLIP, detect: "after a held hold check the carry check reads dropped (rise 7-19 mm, then out)",
     resume_when: "as PICK_MISS", evidence: "[ev:packing_r6]", note: "fixed by pinch t 0.56: 11 of 11 recovered, 0 regressions"}
  - {code: PICK_UNREACHABLE, detect: "motion_select finds no grasp yaw and path inside the joint limits (2 of 300 sampled layouts offline)",
     resume_when: "open item: graph.collect.packing.v3 has no edge for it"}
  - {code: PICK_NOT_FOUND, detect: "the plan look returns no lying target bag",
     resume_when: "graph v3 ends at end_lost for this bag; the graphs of the SATA and tie bags look once more from the home pose"}
reports:
  - "attempt number and hold_point_reached"
  - "plan look: candidates, lying candidates, target footprint and score, camera fit (points, tilt deg, height offset mm)"
  - "perceived pouch pose per plan, and the grasp yaw, path and shift along the bag motion_select chose, with the gap to the tray wall"
  - "steps per segment (approach, close, lift)"
tests:
  - openarm_agent/tests/packing/test_packing_graph.py
  - openarm_agent/tests/packing/test_pouch_rules.py
  - openarm_agent/tests/packing/test_pick_perturb.py
  - openarm_agent/tests/packing/test_in_hand.py
  - openarm_agent/tests/packing/test_pad_clearance.py
safety:
  - "paced motion: <= 5 mm and 3 deg per step (--paced)"
  - "the deployable graph reads no simulator truth: plans come from the head camera, hold and carry decisions from the head and right wrist cameras (leak check on the graph)"
  - "joint limits checked by the motion_select preview before execution"
```

## Evidence
<!-- card:gen:evidence -->
### pick.pouch.m2_qlatch.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m2_3c | dev | "2000-2059" | 60/60 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r6 | dev | "2060-2099" | 23/40 | False | stress sweep, no gate (maps the success region) | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |

### pick.pouch.m2_qlatch.v2

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m2_3d | dev | "2100-2139" | 40/40 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r10_nominal | dev | "3020-3039" | 20/20 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r7 | dev | "2060-2099" | 34/40 | False | stress sweep, no gate (maps the success region) | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r8 | dev | "2060-2099" | 40/40 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_r9 | dev | "2060-2099" | 40/40 | True | M3b perception budget candidate: all episodes pass | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
<!-- /card:gen:evidence -->
