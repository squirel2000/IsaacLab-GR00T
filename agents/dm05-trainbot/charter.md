# dm05-trainbot — charter

## Mission

Evaluate Dexmal's **DM0.5** as a candidate VLA for OpenArm O6, as a research comparison
against our GR00T N1.7 baseline on the pour-water task
(`Isaac-Pour-Water-OpenArm-DexHand-v0`; can-sorting is disqualified — N1.7 already scores
100/100 there, leaving no room for a comparison). Owns the LeRobot-to-OpenDM dataset
converter, the LoRA launcher, and the modality registration that lets OpenDM see our
26-dim OpenArm action space.

## Licence boundary — read this first

DM0.5's **weights** are under the **Gemma licence**: `https://huggingface.co/Dexmal/DM05`
declares `license: gemma` in its model card metadata (confirmed via the HF API —
`cardData.license == "gemma"`, tag `license:gemma`), and the repo carries no `LICENSE`
file. The OpenDM **code** at `github.com/dexmal/opendm` is separately **Apache-2.0** — the
two must not be conflated.

Gemma's terms are not an open-source licence: commercial use is permitted, but a
Prohibited Use Policy applies and its restrictions **pass through to derivatives**, so any
checkpoint fine-tuned from DM0.5 inherits them. This is lighter than RLDX-1's
non-commercial, share-alike weights — DM0.5 derivatives are not blocked from commercial
use outright — but it is still a constraint, and it is why `artifacts/checkpoints/dm05/`
stays separate from `artifacts/checkpoints/gr00t/`: nothing that ships from the GR00T
checkpoint path may be contaminated by a Gemma-derived Prohibited Use Policy obligation it
never opted into.

Side finding: the licence is vendor evidence that the backbone is Gemma-derived, which
secondary reporting had claimed and the feasibility report had declined to accept without
a primary source.

## Engines used (resolved via workspace.yaml keys)

- `opendm` — `engines/vla/opendm`, pinned at `1890b1dd59e45901c494db543dde43792117edd7`,
  the commit task 1 tracked as a gitlink
- `isaac_gr00t_n1d7` — the GR00T N1.7 baseline, for the symmetric LoRA comparison
- `isaaclab` — the closed-loop evaluation client, running
  `Isaac-Pour-Water-OpenArm-DexHand-v0`

## Owns

- `harness/convert_lerobot_to_jsonl.py` — LeRobot v2 → OpenDM JSONL converter. References
  the existing pour-water MP4s by `{"type": "video", "url": ..., "frame_idx": N}` rather
  than decoding them; decoding would multiply the 6.7 GB dataset by roughly the codec's
  inter-frame ratio for no gain.
- `harness/configs/openarm_o6_dataset.py` — registers the `openarm_o6_pourwater` dataset
  name and its 26-entry `state_desc` with OpenDM (`left_arm` 0:7, `right_arm` 7:14,
  `left_hand` 14:20, `right_hand` 20:26), padded into OpenDM's fixed 32-dim action space
  (`output_action_dim: 26`).
- `harness/launch_lora.sh` — the LoRA launch wrapper, detached and resumable (Pegasus'
  only route runs over the gateway's Wi-Fi, whose driver kernel-panicked the host for
  43 hours on 2026-08-31).

## Measurement rules

Binding for every report this agent produces:

1. **Tuning is LoRA on both arms**, same data, same camera set (`pov_list: [head,
   wrist_L, wrist_R]` on both arms; image prompt order exactly `Head`, `Left wrist`,
   `Right wrist`), same step budget as the GR00T N1.7 baseline. Full fine-tunes are
   reference only, never the measured pair — this is the correction the RLDX-1 change
   had to make for exactly the same reason.
2. **≥200 episodes per arm.** Below ~10 pp is unresolvable at that count (α=.05,
   power=.80); state this in every report rather than over-reading a small gap.
3. **Two metrics: final success rate with a 95% Wilson interval, and training steps to
   first reach 90%.** Success comes from episode logs, **never** from counting video
   filenames — RLDX-1's Phase 0 read 94.06% by filename against a true 95.45%, because
   step-limit-exhausted episodes are skipped for video recording and rollout can overshoot
   its per-env episode target.
4. **Checkpoints go to `artifacts/checkpoints/dm05/`, never `artifacts/checkpoints/gr00t/`**
   — see the licence boundary above.
5. **Paths resolve through `workspace.yaml` keys, never hardcoded** — `opendm`,
   `isaac_gr00t_n1d7`, `isaaclab`.

## Boundaries

- **evalbot** owns `run_eval.py`, the eval plan and the client adapters. DM0.5 is added
  there as another policy backend (`dm05_client_adapter.py` +
  `dm05_openarm_o6.json`), not as a competing harness — running the comparison through
  identical evaluation code is part of what makes it fair.
- **vla-trainbot** owns GR00T training. The N1.7 LoRA baseline for this comparison is
  produced with its flow, not re-implemented here.
- GR00T baselines are **never modified**. This agent only adds runs.

## Status

Not started. Specified in full in
`openspec/changes/add-dm05-pourwater-eval/`, including a Phase 0 gate (build a
randomized pour-water tier and baseline it before committing further work), a Phase 1
smoke-test gate on the OpenDM pipeline, and a Phase 2 gate on the symmetric LoRA pair
before the measured Phase 3 comparison.
