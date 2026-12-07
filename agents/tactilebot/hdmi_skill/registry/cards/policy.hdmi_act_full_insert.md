# policy.hdmi_act_full_insert

ACT with cameras, tactile images and force/torque (VTF), retrained with demonstrations that deliberately press the
hole rim and then correct. Checkpoint `skill/s8/act/recovery_ckpt/vtf_delta`.

## Judging

Used only inside a pipeline. Alone: enters the hole 28/29 with a median lateral error of 0.08 mm at first contact,
but has no seat-decision output.

## Flow

Same query, aggregation and delta decoding as `policy.hdmi_act_transport`, with tactile images and force/torque added.

## Verified parameters

Handover at estimated in-hole depth 2.0 mm works: 38/38 such handovers seated in [ev:admission_eh].

## Common failures and fixes

- Leaves more in-hand rotation than the skill while it contacts the hole itself (`inhand_rot_deg` < 0.3° on 35/40 in
  [ev:admission_eh]).
- At the bottom it may not press long enough for the depth estimate to cross 9.09 mm ([ev:admission_rh]).

## Typical cost

Runs inside the simulator process (about 10 GB VRAM per episode for the whole process); 0 tokens.

## Evidence

Component of [ev:admission_eh] and [ev:admission_rh].
