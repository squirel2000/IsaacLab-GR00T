# dm05-pourwater-eval

## ADDED Requirements

### Requirement: The evaluation task is proven unsaturated before it is used

A comparison run on a task the incumbent already solves perfectly cannot produce a usable result. `Isaac-Can-Sorting-OpenArm-DexHand-v0` is such a task: GR00T N1.7 scores 100/100 with zero truncations, giving a Wilson interval of [96.3%, 100%] against which a challenger must fall below roughly 90% to register as different at n=100. The replacement task SHALL be measured before any DM0.5 work depends on it.

Pour-water as shipped is also expected to saturate, so a randomized tier is built before the baseline is measured rather than kept as a fallback.

#### Scenario: A randomized tier exists and demonstrably varies

- **WHEN** the randomized task variant is registered
- **THEN** it widens the shipped ranges — bottle and mug placement, full mug yaw, unrestricted bottle colour — and adds the lighting randomizer the clean tier does not use
- **AND** five consecutive resets produce object placements outside the clean tier's ranges and visibly different lighting
- **AND** the clean tier remains registered and is reported alongside, as RoboTwin 2.0 reports clean and randomized together

#### Scenario: The baseline lands in a band that can resolve a difference

- **WHEN** a GR00T N1.7 baseline is trained on the pour-water dataset and evaluated on both tiers
- **THEN** both success rates are reported with 95% Wilson intervals
- **AND** the randomized tier is used as the comparison arena only if the baseline falls roughly between 40% and 85% there
- **AND** above 95% the randomization is widened and re-measured; below 40% it is pulled back
- **AND** the measured numbers and the resulting choice of arena are recorded in `tasks.md`

### Requirement: The comparison is symmetric in what it can control, and honest about what it cannot

A difference in outcome must be attributable to the model. Three asymmetries were identified; two SHALL be eliminated directly, one SHALL be closed in a staged follow-up because it turned out not to be available on demand.

**Camera count and tuning-method history:** the existing GR00T N1.7 baselines are single-camera (`pov_list: [head]`) while DM0.5's base checkpoint expects three images — this SHALL be eliminated. The original intent was also for both arms to be LoRA fine-tunes; investigation (mid-execution, recorded in `tasks.md` §6.4) found that `engines/vla/Isaac-GR00T`'s current N1.7 pipeline (`gr00t/experiment/launch_finetune.py` / `FinetuneConfig`) has no LoRA wiring — the repo's only working LoRA implementation targets the N1.5 model class, which does not exist on N1.7's code path. Porting it is real, separate engineering work, not a training-launch config choice.

#### Scenario: An interim baseline is trained now, camera-symmetric but not LoRA

- **WHEN** the two comparison checkpoints are first produced
- **THEN** DM0.5 is a LoRA fine-tune and the GR00T N1.7 baseline uses N1.7's only currently-available tuning method (`tune_llm=False`, `tune_visual=False`, `tune_projector=True`, `tune_diffusion_model=True`)
- **AND** both use the same pour-water dataset, the same three-camera set, and a step budget chosen so the comparison is not obviously unfair in either direction
- **AND** the report states plainly that this comparison cannot separate "N1.7's tuning method adapts differently than DM0.5's LoRA" from "the two models' architecture/pretraining differ" — the same limitation the RLDX-1 evaluation recorded when it hit the identical gap
- **AND** an existing full fine-tune may be reported alongside as an upper-bound reference, but never as the comparison arm

#### Scenario: N1.7 LoRA is ported and compared once it exists

- **WHEN** N1.7 LoRA support is ported locally (adapting `get_lora_model()`'s architecture-agnostic PEFT logic — `LoraConfig` + `get_peft_model` targeting `action_head`-adjacent Linear layers — onto the current `launch_finetune.py` / `FinetuneConfig` path, since the existing revived implementation is hard-bound to the N1.5 model class) and smoke-tested locally
- **THEN** it is moved to Pegasus for a real training run, evaluated the same way as the interim baseline, and reported alongside it
- **AND** the interim baseline's numbers are kept in the report rather than discarded, so the delta between "N1.7's default tuning" and "N1.7 LoRA" is itself visible

#### Scenario: Both arms see three cameras

- **WHEN** either arm is trained or evaluated
- **THEN** `pov_list` is `[head, wrist_L, wrist_R]` for both
- **AND** the GR00T N1.7 baseline used for comparison is one retrained at three cameras, not an existing head-only checkpoint

### Requirement: The measurement states the difference it can resolve

Reporting a success-rate gap without its resolving power invites over-reading. The evaluation SHALL fix its episode count in advance and SHALL state the smallest difference that count can detect.

#### Scenario: Episode count and power are recorded together

- **WHEN** the comparison is run
- **THEN** each arm is evaluated for at least 200 episodes
- **AND** the report states that at 200 episodes per arm (α=.05, power=.80) differences below approximately 10 percentage points are not resolvable
- **AND** every reported success rate carries a 95% Wilson interval

#### Scenario: Success rate comes from episode logs

- **WHEN** a success rate is computed
- **THEN** it is derived from the harness's episode records
- **AND** it is never inferred from saved video filenames

### Requirement: Data efficiency is reported alongside final success rate

Both arms may converge to the same ceiling, which is the failure mode that disqualified can-sorting. The evaluation SHALL report a second metric that measures pretraining benefit directly and remains informative under saturation.

#### Scenario: Steps-to-threshold is reported for both arms

- **WHEN** the comparison concludes
- **THEN** the training steps each arm needed to first reach 90% success are reported
- **AND** if an arm never reaches 90%, that is recorded as such rather than omitted
- **AND** both this metric and the final success rate appear in the same table

### Requirement: The change proceeds through gates that can stop it

The dexterous-hand pretraining gap may dominate the result. Under identical fine-tuning conditions Dexora measured a gripper-pretrained π0 at 26.7% against GR00T N1's 51.7% on dexterous tasks. The work SHALL be staged so that this is discovered before the full cost is spent.

#### Scenario: Each phase ends in a recorded decision

- **WHEN** a phase completes
- **THEN** its gate criterion is evaluated and the outcome is written into `tasks.md`
- **AND** a failed gate stops the change rather than proceeding to the next phase
- **AND** the gates are: pour-water shows headroom; the OpenDM pipeline trains and checkpoints on our data; the small LoRA's loss curve and rollouts are not obviously degenerate

#### Scenario: A failed dexterity gate names its next move

- **WHEN** the small-LoRA gate fails
- **THEN** the recorded outcome names the grouped MLP action projector (factorised by left arm / right arm / left hand / right hand) as the next thing to try
- **AND** it states that adding more demonstrations is not an evidence-backed remedy, because the published data-scaling ablation was measured on a dexterous-native model rather than on a transferred gripper model

### Requirement: Peak VRAM is measured per component

Whether this evaluation can run on the 24 GB RTX 4090 is a question the change should answer rather than assume. The RLDX-1 spike measured IsaacSim alone at 8.2 GB with three cameras at 480×640.

#### Scenario: Simulator and policy server are measured separately

- **WHEN** the first end-to-end rollout is performed
- **THEN** peak GPU memory is recorded separately for the IsaacSim client and the DM0.5 policy server
- **AND** the total is compared against 24 GB and the headroom is stated
- **AND** if it does not fit, evaluation moves to Pegasus and the renderer domain-shift risk is re-checked first
