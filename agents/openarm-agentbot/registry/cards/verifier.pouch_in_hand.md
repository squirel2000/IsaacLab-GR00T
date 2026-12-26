# verifier.pouch_in_hand
<!-- card:gen:header -->
Kind: verifier

| Version | Status | Deployable | dev seeds | admission seeds |
| --- | --- | --- | --- | --- |
| verifier.pouch_in_hand.v1 | admitted | True | 5000-5003, 5010-5013, 5020-5021, 5100-5103, 5110-5113, 5120-5121, 5200-5203, 5210-5213, 5220-5221, 6000-6002, 6010-6013, 6030-6031, 6040-6043, 6050, 6130-6131, 6140-6143, 6150, 6230-6231, 6240-6243, 6250 | 6300-6549, 9500-9670, 9800-9949 |

**Pipelines**

| Pipeline | Status |
| --- | --- |

**Edges**

| Direction | Type | Other slot | Via |
| --- | --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:header -->

Review: reviewed (Ting-Ying, 2026-12-26)

## Judging
In the hand: at least 150 measured pixels, and 2600 measured + blank pixels, lie within 25 mm of the grip point and are not the hand. Empty: nothing does, and SAM3 sees no plastic bag there. Everything else, and a hand whose fingers moved more than 0.07 rad since the hold check, is unsure and the head camera decides [ev:packing_in_hand_offline]. In the two complete admission runs (300 episodes) no wrong answer in 609 looks; four held Q-Latch bags the head camera read as missed were kept [ev:packing_v3_admission] [ev:packing_v3_admission_r3].

The wrist sees that a bag is in the hand, not which one: when the head camera sees the target on the table with score 0.2 or more and within 25 mm of where it was planned, the hand holds another bag (hold: missed; carry: dropped after 2 looks in a row).

## Flow
hold_check and carry of graph.collect.packing.v3 (Q-Latch) and graph.collect.packing.sata_cable.v4 / tie_bag.v4, together with verifier.pouch_lift.v1 / verifier.pouch_carry.v1 on the head camera. Carry: dropped after 2 looks in a row; recover_drop looks again from home when the arm hides the bag.

## Verified parameters
<!-- card:gen:params -->
Version: verifier.pouch_in_hand.v1

| Section | Key | Value |
| --- | --- | --- |
| config | colour | "SAM3 'plastic bag' over the grip point turns empty into unsure" |
| config | combined | "hold and carry: the wrist decides, the head (pouch_lift.v1 / pouch_carry.v1) when it is unsure; dropped needs 2 looks in a row" |
| config | other_bag | "the head sees the target on the table with score >= 0.2, within 25 mm of where it was planned, while the wrist sees a bag in the hand: the hand holds another bag (hold: missed; carry: dropped)" |
| config | rule | "in_hand when at least 150 measured and 2600 measured + blank pixels lie within 25 mm of the grip point and are not the hand; empty when nothing does; else unsure" |
| artifact | templates | "openarm_agent/perception/assets" |
<!-- /card:gen:params -->
Constants in perception/in_hand.py: BALL_M, OBJECT_PX, IN_HAND_PX, BLANK_SHARE, BAG_PX. Templates: one per pouch and closure t, perception/assets/wrist_hand_<pouch>_t<1000 t>.png and wrist_grip.json (verify/wrist_template.py); a grasp with a closure that has no template stops the run at the start.

## Common failures and fixes
<!-- card:gen:history -->
| Version | Status | Note |
| --- | --- | --- |

CAN_RECOVER: —
<!-- /card:gen:history -->
- A fixed image window took the tray wall behind an empty hand for a bag (6011, 6041); the 25 mm ball around the grip point ends before it (nearest wall point 30 mm).
- A bag held edge-on had no measured pixel at the grip point; the colour guard kept it unsure (6141) [ev:packing_in_hand_offline].
- A drop noticed under the arm was lost by the head camera (6041, 6141, 6243); recovered after the second look from home [ev:packing_in_hand_confirm].
- A pick 6 cm off pinched the bag beside the target and the wrist read in_hand (new layout, 8012); the head camera's clear sighting of the target now wins. Caught on the recorded views of both runs, 0 of 606 held targets misread; fired once in simulation (8012 on Isaac Lab 3.1), regrasped and placed the right bag [ev:packing_v3_other_bag].
- The score alone is not enough: a pick dragged the SATA bag aside, the arm cut it to Q-Latch size (score 0.84), and a held Q-Latch was put down as dropped (9667) [ev:packing_v3_admission_r2]. A target that was pushed more than 25 mm while another bag is held is left to the tray gate.
- Known limits: an opened hand is unsure (drops with an opening hand rest on the head and the tray gate); a tie bag is often unsure (48 of 123 carry looks; 23 of 52 hold and 12 of 52 carry decisions in the admission run [ev:packing_v3_admission]). With graph v4 the tie bag was unsure in 19 of 50 hold and 18 of 50 carry decisions, the SATA bag never; no wrong answer [ev:packing_v4_admission_lab31]. Noise model and hand templates are simulated.

## Typical cost
One wrist frame per look; the SAM3 call (~0.4 s) runs only when depth sees nothing at the grip point.

## Contract
Runtime interface of this node (schema agents/shared/skillkit/references/skill_contract.md; failure codes in agents/shared/commons/failures/pick.yaml). Read by skill-lint.

```yaml
schema: skillkit/contract@1
review: "reviewed (Ting-Ying, 2026-12-26)"
verb: pick
agent_stepped: false            # called inside hold_check and carry of graph.collect.packing.v3, .sata_cable.v4, .tie_bag.v4
applies_when:
  - id: camera_fixed_to_hand
    cond: 'the wrist camera is fixed to the hand and sees the space between the thumb and index pads'
    check: 'embodiment card, camera wrist_R; hand template made by verify/wrist_template.py'
    src: script
    ev: 'the test is made in the hand frame'
embodiment: openarm_o6          # right arm, O6 hand, right wrist camera (simulated D405)
objects: [pouch.m2_qlatch, pouch.sata_cable, pouch.tie_bag]
inputs:
  - {name: wrist_rgb, unit: uint8, from: "wrist_R camera, 640 x 480"}
  - {name: wrist_depth, frame: wrist camera, unit: m, from: "wrist_R camera, 640 x 480", note: "0 or nan = no value (blank)"}
  - {name: hand_joints, unit: rad, from: proprioception, note: "compared with the hand joints at the hold check"}
outputs:
  - {name: answer, note: "in_hand, empty or unsure"}
  - {name: wrist_look, fields: [object_px, blank_px, bag_px, fingers_moved_deg]}
pre:
  - "the fingers are closed for the grasp of this pouch (its own hand template and grip point)"
  - "the hand is lifted clear of the table"
post: "in_hand: at least 150 measured and 2600 measured + blank pixels lie within 25 mm of the grip point and are not the hand"
outcomes:
  in_hand: reached              # hold_check held; carry carried; unless the head clearly sees the target on the table
  empty: stalled                # hold_check missed; carry dropped after 2 looks in a row
  unsure: uncertain             # the head camera decides (verifier.pouch_lift.v1 / verifier.pouch_carry.v1)
budget:
  steps: 0
  retries: 0
  source: "one frame per look, no motion; the second look belongs to the carry check"
monitor:
  - "hold_check: one look after the lift"
  - "carry: one look every 15 steps, dropped after 2 looks in a row"
requires:
  - "right wrist camera colour + depth at the size of the hand template (640 x 480)"
  - "SAM3 server (HTTP, port 8114), only when depth sees nothing at the grip point"
binding:
  - {key: hand template, value: "perception/assets/wrist_hand_<pouch>_t<1000 t>.png, wrist_grip.json (depth of the closed empty hand, grip point; per closure t)", evidence: "[ev:packing_in_hand_offline]"}
  - {key: limits, value: "BALL_M 0.025, OBJECT_PX 150, IN_HAND_PX 2600, BLANK_SHARE 0.15, BAG_PX 2000", evidence: "[ev:packing_in_hand_offline]"}
  - {key: other bag, value: "TARGET_SEEN_SCORE 0.2, TARGET_STILL_M 0.025", evidence: "[ev:packing_v3_other_bag]"}
couples:
  - "BALL_M <-> tray wall: the wall beside a missed bag comes to 30 mm of the grip point, a held bag to within 15 mm"
  - "pixel limits <-> image size and the camera's blank distance (D405: nothing nearer than 7 cm)"
  - "hand template <-> finger angles of the grasp; a new grasp needs a new template"
coupled_with:
  - {node: verifier.pouch_lift, interface: "decides the hold check when the answer is unsure", tolerance: "none"}
  - {node: verifier.pouch_carry, interface: "decides the carry look when the answer is unsure", tolerance: "2 looks in a row"}
symptoms:
  - {code: PICK_MISS, detect: "hold check: empty (object_px <= 30, blank share <= 0.15, bag_px < 2000)",
     resume_when: "re-pick: plan look ready, pick attempts < 3", evidence: "[ev:packing_in_hand_confirm]"}
  - {code: PICK_MISS_HIDDEN, detect: "hold check: the head camera sees no bag on the table, the wrist answers empty",
     resume_when: "re-pick: plan look ready, pick attempts < 3", evidence: "[ev:packing_in_hand_confirm]",
     note: "the case the head camera alone could not decide"}
  - {code: PICK_WRONG_OBJECT, detect: "hold check: in_hand while the head camera sees the target where it was planned, score >= 0.2",
     resume_when: "re-pick: plan look ready, pick attempts < 3", evidence: "[ev:packing_v3_other_bag]"}
reports: [object_px, blank_px, bag_px, fingers_moved_deg, head answer, wrist answer, other_bag]
tests:
  - "openarm_agent/tests/packing/test_in_hand.py"
safety:
  - "reads cameras and joint angles only; sends no motion"
```

## Evidence
<!-- card:gen:evidence -->
### verifier.pouch_in_hand.v1

| Run | Split | Seeds | Pass/n | Passed | Gate | Report |
| --- | --- | --- | --- | --- | --- | --- |
| packing_in_hand_confirm | rerun | [6041, 6042, 6043, 6050, 6140, 6141, 6143, 6150, 6240, 6242, 6243, 6250] | 12/12 | True | every fault recovered | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_in_hand_loop2 | dev | [6030, 6031, 6040, 6041, 6042, 6043, 6050, 6130, 6131, 6140, 6141, 6142, 6143, 6150, 6230, 6231, 6240, 6241, 6242, 6243, 6250] | 19/21 | False | every fault recovered, no wrong wrist answer | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_in_hand_offline | dev | [5000, 5001, 5002, 5003, 5010, 5011, 5012, 5013, 5020, 5021, 5100, 5101, 5102, 5103, 5110, 5111, 5112, 5113, 5120, 5121, 5200, 5201, 5202, 5203, 5210, 5211, 5212, 5213, 5220, 5221, 6000, 6001, 6002, 6010, 6011, 6012, 6013, 6030, 6031, 6040, 6041, 6042, 6043, 6050, 6130, 6131, 6140, 6141, 6142, 6143, 6150, 6230, 6231, 6240, 6241, 6242, 6243, 6250] | 595/608 | True | no held bag read as gone | agents/openarm-agentbot/var/runs/packing/m3_skills/in_hand/README.md |
| packing_v3_admission | admission | "9500-9649" | 150/150 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3/SUMMARY.md |
| packing_v3_admission_lab31 | admission | "6300-6449" | 150/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_lab31/SUMMARY.md |
| packing_v3_admission_r2 | admission | "9650-9670" | 20/21 | False | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_admission_r3 | admission | "9800-9949" | 149/150 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/SUMMARY.md |
| packing_v3_confirm | rerun | "9536,9583,9649" | 3/3 | True | every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r2/STATUS |
| packing_v3_other_bag | rerun | "9650-9670,8010-8013,8110-8113,8210-8213" | 606/606 | True | no held target read as gone, another bag in the hand noticed | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v3r3/replay_other_bag.py |
| packing_v4_admission_lab31 | admission | "6450-6549" | 100/100 | True | >= 48/50 per pouch, every decision right | agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_admission_v4/SUMMARY.md |
<!-- /card:gen:evidence -->
