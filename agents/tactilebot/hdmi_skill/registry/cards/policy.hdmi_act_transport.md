# policy.hdmi_act_transport

UniVTAC ACT (ResNet18 per camera, transformer, CVAE) with cameras and state as input. Output: 50 future end-effector
deltas (3 translation + 3 rotation + gripper) relative to the command at query time. Trained 40k updates, batch 64,
on 100 successful collection episodes of the skill expert with DR and noise.

## Judging

Used only inside a pipeline; judged by that pipeline's admission. Alone it rarely enters the hole and has no
seat-decision output.

## Flow

Query at 30 Hz from head + wrist images and state; exponential temporal aggregation over the last ≤ 50 chunks; decode
each delta against the anchor command.

## Verified parameters

Checkpoint `skill/s8/act/ablation_checkpoints/vision_only_delta` (sha256 pins in registry.json). Relative deltas cut
the lateral error at first contact from 1.9–2.8 mm (absolute actions) to 0.30 mm.

## Common failures and fixes

- Presses the hole rim when it arrives more than 0.30 mm off-centre; the hybrids keep ACT out of contact.
- Follows the whole demonstration (observation pose → slide over the hole → descend), so a missed handover leads it
  toward the socket: see `pipeline.hdmi_act_transport_skill_insert`.

## Typical cost

Runs inside the simulator process (about 10 GB VRAM per episode for the whole process); 0 tokens.

## Evidence

Component of [ev:admission_b2], [ev:admission_b3] and the admitted [ev:admission_b4].
