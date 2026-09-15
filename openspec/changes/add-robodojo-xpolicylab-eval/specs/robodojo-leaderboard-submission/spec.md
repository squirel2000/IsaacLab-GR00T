# robodojo-leaderboard-submission

## ADDED Requirements

### Requirement: An existing checkpoint runs through RoboDojo without new adapter code

`GR00T_N17` and `OpenDM` already exist as XPolicyLab policy adapters. Getting an existing checkpoint from this repo evaluated on RoboDojo SHALL require only configuration (a checkpoint path, an environment) — not a new `policy/<POLICY>/` directory or adapter code.

#### Scenario: A GR00T-N1.7 checkpoint evaluates through the existing adapter

- **WHEN** `XPolicyLab/policy/GR00T_N17/deploy.yml` points at a checkpoint under `artifacts/checkpoints/gr00t/`
- **THEN** `scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/GR00T_N17 ...` runs to completion and writes `_result.json`
- **AND** no file under `XPolicyLab/policy/GR00T_N17/` other than `deploy.yml` (and the created environment) was modified to make this work

### Requirement: A full local benchmark sweep produces a recorded, summarized result

The repository SHALL be able to run a checkpoint through RoboDojo's full runnable task inventory and produce one summarized artifact, without requiring an official cloud submission.

#### Scenario: The sweep completes and is summarized

- **WHEN** `scripts/robodojo.sh benchmark --eval-num native` is run to completion for a given checkpoint
- **THEN** `scripts/robodojo.sh summarize` produces `eval_result/RoboDojo/_summary.md`
- **AND** this summary is saved into this repo (not left only in the ephemeral `eval_result/` working tree)

#### Scenario: A bounded first pass exists before the full sweep

- **WHEN** a checkpoint has never been evaluated on RoboDojo before
- **THEN** a single-dimension or single-task pass is run first to measure wall-clock and VRAM
- **AND** the full 54-task sweep is only launched after that bounded pass succeeds

### Requirement: Reported scores state their training-distribution caveat

A checkpoint not co-trained on RoboDojo's own data is expected to score low on RoboDojo's benchmark. Any report of such a score SHALL state this caveat explicitly, so a low number is not misread as a verdict on the training pipeline.

#### Scenario: A report distinguishes wiring success from model quality

- **WHEN** a GR00T-N1.7 or OpenDM checkpoint's RoboDojo score is written up
- **THEN** the write-up states whether that checkpoint was co-trained on RoboDojo/RoboTwin data
- **AND**, if not, states that the score reflects a training-distribution mismatch rather than the training pipeline's quality

### Requirement: The official leaderboard PR decision is explicit, not implied by having a score

Producing a local benchmark score SHALL NOT be treated as equivalent to, or as automatically leading to, an official leaderboard submission.

#### Scenario: A local score does not auto-trigger a submission

- **WHEN** a full local benchmark sweep completes with a recorded score
- **THEN** no PR against `XPolicyLab` or `RoboDojo-Benchmark/RoboDojo` is opened as a side effect
- **AND** the decision to submit is recorded separately, with its own stated reason
