# place.tray
<!-- card:gen:header -->
Kind: place

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| place.tray.v1 | admitted | True | 2000-2059, 2100-2139 | — |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |
| out | COUPLED_WITH | pick.pouch.m2_qlatch | "in-hand pouch pose: an off-centre pinch swings more in the carry and crosses the wall lower (R9)" |
| out | VERIFIED_BY | verifier.pouch_carry_gt | "M3a drop monitor during the carry" |
| out | VERIFIED_BY | verifier.pouch_in_tray_gt | "M3a tray gate after the place leave" |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-26)

## Judging
Success is the pouch inside the tray: pouch-centre Chebyshev distance to the tray centre <= 60.5 mm at the end. Watch the crossing height (pouch centre minus the wall top while entering the tray zone) and the in-pinch slip during the carry. M2.3d: crossing minimum 46.2 mm, final distance median 10.6 mm, maximum 41.7 mm. [ev:packing_m2_3d]

## Flow
After the pick's leave, carry at >= 8 cm above the place target (pouch centre about 8 cm over the wall) and hold 30 steps so the hanging pouch settles. Then descend vertically to the target (pinch midpoint about 2.1 cm above the tray floor for Q-Latch), open to t 0.31 and leave 15 cm up. The DR place-approach offset is floored at 4 cm above the target. Every segment is paced at <= 5 mm and 3 deg per step so the wrist does not lag. [ev:packing_m2_3c]

## Verified parameters
<!-- card:gen:params -->
Version: place.tray.v1

| Section | Key | Value |
| --- | --- | --- |
| config | approach_dz_m | 0.05 |
| config | approach_min_dz_m | 0.04 |
| config | carry_hold_steps | 30 |
| config | carry_min_dz_m | 0.08 |
| config | leave_dz_m | 0.15 |
| config | pace | {"max_step_deg": 3.0, "max_step_m": 0.005} |
| config | phase | "right_tray_m2_qlatch_place (gr00t_script SKILLS)" |
| config | pouch | "m2_qlatch" |
| config | runner_flags | "--pinch_dwell --motion_select --paced --place_clearance --place_carry" |
| config | target_rel_pose_plate | {"euler_xyz_deg": [-104.329, 35.918, -8.3], "pos_m": [-0.08493, 0.00423, 0.16915]} |
<!-- /card:gen:params -->
Q-Latch target in the plate frame (-0.08493, 0.00423, 0.16915) m, with the pick's hand orientation. SATA cable and tie bag have their own place nodes (place.tray.sata_cable, place.tray.tie_bag; 2.2 and 3 cm above the floor).

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- The pouch flops out over the wall (M2.3b seed 2017). The DR approach z went below the target and the long transport stalled the wrist at the j4/j6 limits, so the hanging pouch crossed <= 9 mm over the 20 mm wall and slipped. Fix: carry height, hold, vertical descent, approach floor and pacing. M2.3c reached 60/60, with the crossing minimum going from 2.9 to 41.5 mm. [ev:packing_m2_3c]
- Off-centre pinches (planar perception error) hang longer on one side and cross lower (27.2 mm minimum), still clear. [ev:packing_r9]

## Typical cost
Part of the pick episode (about 610 steps, about 154 s on the RTX 4090).

## Contract
Runtime interface of this node (schema agents/shared/skillkit/references/skill_contract.md; failure codes in agents/shared/commons/failures/place.yaml). Read by skill-lint and, for agent-stepped skills, by the SKILL.md view.

```yaml
schema: skillkit/contract@1
review: "reviewed (Ting-Ying, 2026-12-26)"
verb: place
agent_stepped: false            # scripted inside graph.collect.packing.v3
applies_when:
  - id: pouch_held
    cond: 'a pouch is held in a pinch at the end of carry'
    check: 'carry check reports carried (verifier.pouch_in_hand, verifier.pouch_carry when the wrist is unsure)'
    src: script
    ev: 'D6 (2026-12-21); graph v3 2026-12-26'
  - id: tray_visible
    cond: 'the tray is detected in the head camera at the plan look'
    check: 'tray mask and pose of the plan look; a later look without a whole tray uses this one'
    src: script
    ev: 'D6 (2026-12-21); graph v3 2026-12-26'
embodiment: openarm_o6          # right arm, O6 hand
objects: ["pouch.m2_qlatch held in the pinch", "tray of Packing scene 0: inner half-width 60.5 mm, wall 20 mm"]
inputs:
  - {name: tray_pose, frame: world, unit: m, from: "perception.pouch_sam3 plan look", note: "tray centre x, y; z = table top + 1 mm"}
  - {name: in_hand_pouch, from: pick.pouch.m2_qlatch, note: "pinch closed, wrist at the hold point; a grasp shifted along the bag shifts the place target back by the same amount"}
outputs:
  - {name: pouch_released, note: "hand opened to t 0.31 above the target, wrist 15 cm up, then home"}
  - {name: event, fields: [attempt]}
pre:
  - "hold check returned held"
  - "tray seen at the plan look; otherwise not_ready (PLACE_TARGET_NOT_FOUND)"
  - "place attempts < 2 in this episode"
post: "from the home pose the target bag is seen lying inside the perceived tray opening (verifier.pouch_in_tray, node tray_gate)"
outcomes:
  carried: reached              # carry check, node carry
  dropped: stalled              # -> PLACE_DROP, or PLACE_DROP_INTO_TARGET when it lands in the tray
  released: reached             # motion only; the tray gate decides
  in_tray: reached              # tray_gate
  outside: stalled              # tray_gate -> PLACE_OUTSIDE
budget:
  steps: 720
  phases: {carry: 250, place: 248, home: 177, tray_gate: 45}
  retries: 1                    # MAX_PLACE_ATTEMPTS 2 per episode
  source: "per phase p99 x 1.5 over the 50 admission episodes (carry 166.5, place 165, home 117.5, tray gate 30 steps) [ev:packing_m3b_admission]; graph v3 on Isaac Lab 3.1 stays inside: 146.5, 165, 117, 30 [ev:packing_v3_admission_lab31]"
monitor:
  - "carry: a look with the head and right wrist cameras every 15 steps; dropped after 2 looks in a row, 15 steps apart: the wrist camera sees an empty hand, or is unsure while the head camera sees the bag lying on the table outside the tray (strict footprint size), or the wrist sees a bag while the target lies untouched where it was planned"
  - "carry hold: 30 steps at >= 8 cm above the target before the vertical descent"
  - "tray gate: one look after the settle wait, a second look 15 steps later if nothing is found"
requires:
  - "perception.pouch_sam3.v1: SAM3 server (HTTP, port 8114) and head_cam rgb + depth"
  - "verifier.pouch_in_hand.v1: right wrist camera rgb + depth and the hand template of the grasp"
  - "runner flags --paced --place_clearance --place_carry"
binding:
  - {key: target_rel_pose_plate, value: "pos (-0.08493, 0.00423, 0.16915) m, euler xyz (-104.329, 35.918, -8.3) deg, tray frame", evidence: "[ev:packing_m2_3d]"}
  - {key: carry, value: "min 0.08 m above the target, hold 30 steps; approach 0.05 m (floor 0.04 m); leave 0.15 m", evidence: "[ev:packing_m2_3c]"}
  - {key: pace, value: "5 mm and 3 deg per step", evidence: "[ev:packing_m2_3c]"}
  - {key: verifier thresholds, value: "TRAY_INNER_HALF_M 0.0605, SNAP_CARRY_EVERY 15, CARRY_PERSIST 2", evidence: "[ev:packing_m3b_replay]"}
couples:
  - "carry height <-> wall height 20 mm and the hanging length of the pinched pouch: crossing minimum 41.5 mm nominal"
  - "target height (pinch midpoint 2.1 cm above the floor for Q-Latch) <-> pouch type; SATA and tie bag use their own place nodes"
  - "carry-check strict size <-> false drops on in-hand views: a loose size gave false drops [ev:packing_m3b_admission_replay]"
coupled_with:
  - {node: pick.pouch.m2_qlatch, interface: "in-hand pouch pose (pinch offset); see that card", tolerance: "planar pinch offset <= 15 mm", evidence: "[ev:packing_r9]"}
  - {node: "dataset packing0_agentic_m4 (900 episodes, 2026-12-12)", interface: "recorded with this place version",
     tolerance: "a new place version re-collects or tags the affected episodes"}
symptoms:
  - {code: PLACE_DROP, detect: "carry check, 2 looks in a row, 15 steps apart: the wrist camera sees an empty hand, or is unsure while the head camera sees the bag lying on the table outside the tray",
     resume_when: "re-pick: plan look ready, pick attempts < 3", evidence: "[ev:packing_r12_round2]",
     note: "a hand opened in the carry can go unseen (the wrist is unsure, the arm hides the bag); the tray gate then sees it outside [ev:packing_v3_faults_lab31]"}
  - {code: PLACE_DROP_INTO_TARGET, detect: "after a drop the bag is seen inside the tray opening",
     resume_when: "home, then the tray gate"}
  - {code: PLACE_OUTSIDE, detect: "tray gate from home: the lying target bag is outside the perceived tray opening",
     resume_when: "re-pick: plan look ready, place attempts < 2",
     note: "none in the Q-Latch admission; seen with the tie-bag place (in-hand slip 26-33 mm before the release)"}
  - {code: PLACE_OVER_WALL, detect: "not separate on deploy signals: shows up as PLACE_DROP (carry check) or PLACE_OUTSIDE (tray gate)",
     resume_when: "as PLACE_DROP or PLACE_OUTSIDE", evidence: "[ev:packing_m2_3c]",
     note: "fixed by carry height, hold, vertical descent, approach floor and pacing: crossing minimum 2.9 -> 41.5 mm"}
  - {code: PLACE_TARGET_NOT_FOUND, detect: "no tray in the plan look (a later look without a whole tray uses the tray of the last plan look)",
     resume_when: "look again (R0); scene image statistics inside the admitted range (white background and over-exposure caused it in the first multi-world runs)"}
reports:
  - "attempt number"
  - "carry looks: count, lying candidates, the step a drop was decided"
  - "tray-gate look: lying bags with xy, footprint, score and in_tray, perceived tray centre"
tests:
  - openarm_agent/tests/packing/test_packing_graph.py
  - openarm_agent/tests/packing/test_pouch_rules.py
  - openarm_agent/tests/packing/test_pad_clearance.py
  - openarm_agent/tests/packing/test_in_hand.py
safety:
  - "paced motion: <= 5 mm and 3 deg per step; carry >= 8 cm above the target; approach floor 4 cm"
  - "the deployable graph reads no simulator truth: the carry decision comes from the head and right wrist cameras, the tray decision from the head camera"
```

## Evidence
<!-- card:gen:evidence -->
### place.tray.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_m2_3c | dev | "2000-2059" | 60/60 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
| packing_m2_3d | dev | "2100-2139" | 40/40 | True | >= 95 % per pouch (Packing M3 gate), development seeds | agents/openarm-agentbot/docs/milestones/packing/PLAN.md |
<!-- /card:gen:evidence -->
