# skill.hdmi_insert

Insert a grasped HDMI plug into a fixed socket with wrist vision, tactile alignment, guarded seating and compliant
withdrawal (UniVTAC on Isaac Sim 5.1, frozen skill from the ForceHarness line). Current version: **v5.1** (admitted,
use: collect; it also runs the contact phase inside the deployed `pipeline.hdmi_act_transport_skill_insert.v2`). See the [v5.1 registration](../hdmi_insert_v5_1/SKILL.md) for the invocation.

## Judging

- The skill reports `seated` after accepted seat evidence, then unload and withdrawal end `clear`.
- Seat acceptance is truth-free: estimated depth ≥ 9.09 mm, axial support ≥ 1.0 N for 1.5 s (floor stall), and the
  D2 command/joint-FK axial gap ≤ 0.005 mm over the last 0.15 s.
- Admission gates: 40/40 (Wilson ≥ 0.90), 0 false seats, pad force ≤ 3 N with 0 caps, in-hand rotation (`inhand_rot_deg`) < 0.3° on
  ≥ 36/40, ≤ 60 s on ≥ 36/40, no ground truth in decisions, 0 LLM tokens.

## Flow

1. Observe the opening from the coarse head pose, close in, align laterally from the wrist image, tilt.
2. Pre-descent hold and tare (also initialises the D2 reference).
3. Admittance descent and insert (1.5 N, 1 mm/s), latch recovery if stalled, seat check.
4. Unload, compliant withdrawal.

## Verified parameters

- Grasp offsets 0–1.5 mm (sampled 0/0.5/1.0/1.5) and tilts 0–1.5° (0/1.0/1.5), as in all three sealed admissions.
- Fixed route flags and EXTRA arguments in the frozen `skill.json`; eps 1e-3, contact distance (`contact_distance_mm`) 0.5 mm, kinematic fixtures,
  windowed `DISPLAY=:0`, `OMP_NUM_THREADS=4`.
- Characterised but not admitted: offset 2 mm, tilt 1.75°, plug mass ±20 % (50/50 on v2).

## Common failures and fixes

- Hidden lateral bias can fake a seat: v5 added the command/joint consistency guard (45 biased episodes, 0 false
  seats).
- Jam at the hole mouth only happens under position-controlled contact (ACT); v5.1 unloads axially before a retry lift.
- In-hand slip after entry can be detected but not corrected.

## Typical cost

About 35 s simulated per episode (median 34.7 s on v4), 0 tokens; about 9 GB VRAM per simulator on the RTX 4090.

## Evidence

- v3 [ev:s7], v4 [ev:s7_v4], v5.1 [ev:s7_v51]: each 40/40 on its own fresh sealed list.
