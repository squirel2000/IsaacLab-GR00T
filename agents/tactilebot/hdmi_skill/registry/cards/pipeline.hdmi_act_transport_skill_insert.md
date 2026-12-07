# pipeline.hdmi_act_transport_skill_insert

The ACT transport policy carries the grasped plug through free space. Near the skill’s observation pose, the runner
holds the command and hands over to the native skill (`return_to_observation`, then the full insertion skill). ACT never touches the socket.
Current version **v2** is admitted with use **deploy** (rollout and real use) since 2026-12-07. `skill.hdmi_insert` serves as the collection expert.

## Judging

Same admission gates as the skill (40/40, 0 false seats, ≤ 3 N and 0 caps, in-hand rotation (`inhand_rot_deg`) < 0.3° on ≥ 36/40, ≤ 60 s on ≥ 36/40,
truth-free, 0 tokens) on a fresh sealed list.

## Flow

1. The ACT transport policy (cameras + state, 50-step deltas relative to the current command) runs at 30 Hz with temporal aggregation.
2. Handover trigger. v2: T1 = realized tip within 4.0 mm of the native observation target; T2 fallback if T1 has not fired
   (any boundary height < 4.5 mm, passed within 8 mm and now ≥ 2.0 mm farther than its minimum, or the ACT deadline),
   with a lift to ≥ 10 mm before `return_to_observation`. v1 used a 3.0 mm ball and no fallback.
3. Before handover a boundary guard aborts if any tip height (realized, commanded, commanded + proposed step) drops
   below 3 mm above the face; the action envelope aborts steps over 30 mm or 10°.
4. After handover: native observation, alignment, descent, insert, seat check, withdrawal (skill v5.1, unchanged).

## Verified parameters

- v2: handover at 9.6–10.4 s, 3.56–3.99 mm from the target and 8.9–9.9 mm above the face; 40/40 by T1, no fallback,
  no lift ([ev:admission_b4]). in-hand rotation (`inhand_rot_deg`) median 0.155°, max 0.193°; pad force max 1.23 N; episode median 36.0 s.
- v1: handover 2.6–3.0 mm from the target, 7.4–8.9 mm above the face (38 successes in [ev:admission_b3]).
- Per-step ACT motion during transport 1.31–1.49 mm per episode (black box, [ev:admission_b3]).

## Common failures and fixes

- v1, 3 mm ball: ACT's path usually only grazes the ball (2.80 ± 0.10 mm). Two episodes passed at 3.39 and 3.58 mm,
  then followed the demonstration toward the hole and hit the boundary guard (reproduced 2/2). Fix in v2: 4 mm ball
  and a miss fallback that hands over instead of aborting.
- v1, one action-envelope abort at ACT query 22 ([ev:admission_b2]); not reproduced in 3 reruns and absent in 40
  black-box episodes of [ev:admission_b3].

## Typical cost

About 10 s of ACT transport plus the insertion skill (about 35 s); 0 tokens; ACT runs inside the simulator process, about
10 GB VRAM per episode for the whole process.

## Evidence

- v1: [ev:admission_b2] 39/40, [ev:admission_b3] 38/40 (both rejected).
- v2: [ev:admission_b4] 40/40, all gates passed (smoke under Amendment 1: functional criterion, user decision).
