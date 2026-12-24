# Task Card field guide

The Task Card is the contract every later stage reads. Fill it from the demo first, suggest what you cannot see,
and let the checker turn your suggestions into questions for the human.

## What the demo may and may not decide

| From | Use it for | Do not use it for |
|---|---|---|
| Video (ZED 2i left / head camera) | phase order, phase boundaries, contact events, which hand, grasp type, failure moments | positions, forces, tolerances, sensors |
| Depth (ZED 2i) | object size and rough placement for DR centres | sub-cm tolerances (stereo error grows with distance) |
| Wrist tracker (PICO) | wrist trajectory, phase timing from speed minima, approach direction | finger contact |
| Glove (Manus) | grasp closure timing, finger synergy, release timing | contact force |
| Robot trajectories / script constants | poses and offsets that already work | anything outside the region they were tested in |
| Engineering spec | tolerances, forces, clearances (e.g. connector insertion force) | — |
| Prior (same verb family) | templates, failure modes, DR items | object-specific numbers (re-measure bindings) |

Why the demo's role is small: none of our three projects actually started from a demo (all used script constants
or rules); FoundationPose drifted on symmetric untextured cylinders and could not run on Packing real data without
a mesh; video demonstrations did not beat text specs in Astranomy (87.9 % vs 90.0 %).

## Phase boundaries: evidence that counts

A boundary is a condition on a signal, plus where you saw it. Good: "wrist speed < 2 cm/s for 0.3 s and thumb-index
closure > 0.6 (glove), demo_03 t = 4.2 s". Weak: "hand reaches the mug". Every boundary must also be detectable on
the robot by a deploy-allowed channel; if the demo shows it but the robot cannot sense it, the phase needs an exit or
a different boundary.

Typical phases (rename as needed): `reach` → `pre_contact` → `contact` / `grasp` → `lift` / `manipulate` →
`transport` → `place` / `insert` → `release` → `retreat`.

## Suggested defaults (write them with `src: suggested` and the reason)

| Field | Default | Reason |
|---|---|---|
| `timeout_s` per phase | demo phase duration × 3, at least 5 s | a 30 s env timeout once reset the expert mid-run |
| place tolerance | the deploy verifier threshold if one exists (Pour-Water G5: 13.5 mm) | the verifier decides success at deploy |
| DR object pose | ±30 mm xy, ±15° yaw around the demo placement | covers perception error; Packing tolerated ±15 mm / ±10° at the pick |
| DR on the pick pose | required (at least one item with `perturbs_pose: true`) | Packing nominal 60/60 fell to 23/40 once the pick pose moved |
| camera | intrinsics from a render check, not from the config | fx 530 configured, 640 rendered |
| admission | target 0.90, 50 fresh seeds, DR on | 50/50 → Wilson 0.929, 49/50 → 0.895; all-success needs n ≥ 35 for 0.90 |
| budget | 8 rounds; stop after 3 without gain | stop rule; spec problems are not fixed by tuning |
| screening tier | state observations, as many envs as the physics backend allows | upper bound only |

## Required observations

For each phase: what must be known to act and to detect the phase end, with the accuracy needed. Name a Manifest
channel (`zed2i.rgbd.mug_pose`) and, after S2, the capability measurement that proves the accuracy.
Simulator-only channels (F0) and ideal channels (F1) fail the checker on purpose.

## Success

- `deploy_predicate`: what the robot itself checks before it continues or reports success. It may only read
  deploy-allowed channels (list them in `deploy_signals`).
- `grader_predicate`: simulator truth, computed in a separate process, used for scores. Never import it into skill
  code; `leak-check` enforces this.

## Known failures

Copy the verb family's signatures from `agents/shared/commons/failures/<verb>.yaml` (pour: mug tipped, bottle knocked,
mug off mat; pack: no lift, drop after lift, off tray; insert: jam, false bottom, misaligned seat) and attach a
recovery class (R0 re-perceive … R10 abort) to each.


## Transfer intake (optional)

When an admitted same-verb skill exists, record its skill, version and environment under transfer.from,
and the target under to_env. Copy applies_when condition ids into applicability and record met, unmet or
uncertain with evidence. An unmet condition needs a replacement; uncertain items become open questions.
For every Task Card phase, record reuse, adapt or reimplement and why, exactly once. Recalibrate bindings
for the target and run the usual gates.

Phase steps are optional in the schema and required by readiness. Each step has id (phase.name), effector, action, object (none allowed), optional contact, and end with v, src, conf and ev.

Step ids are used by episode segmentation to associate estimated boundaries with the card's effector, action and object slots.
