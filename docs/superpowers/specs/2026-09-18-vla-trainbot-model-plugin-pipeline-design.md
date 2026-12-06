# vla-trainbot: Model-Plugin Pipeline (DM0.5 vs GR00T-N1.7 Comparison) — Design

## Context

The team's actual goal is a recurring one, not a one-off: take whatever model currently
tops an external leaderboard (today: Dexmal's DM0.5, #1 on RoboDojo's own leaderboard),
fine-tune it on **our own** OpenArm + LinkerHand O6 data, and compare it against our
**GR00T-N1.7 baseline** on **our own** task. If the candidate wins, it replaces GR00T-N1.7
in production. This is decoupled from the RoboDojo/XPolicyLab work completed earlier this
session (`openspec/changes/add-robodojo-xpolicylab-eval/`) — that work answered "does the
RoboDojo+XPolicyLab pipeline itself work," using RoboDojo's own tasks and embodiments. This
spec is about **our own** tasks, on **our own** hardware (OpenArm + LinkerHand O6), with
**our own** training/eval infrastructure. The two efforts share no code and should not be
conflated; the surface-level resemblance (a "shared skeleton + per-model plugin folder"
shape) is a good pattern reused twice, not a duplication.

The task this round validates on is **pour-water** (`Isaac-Pour-Water-OpenArm-DexHand-v0`)
— an existing IsaacLab scene, already used for prior manual DM0.5-vs-GR00T-N1.7 work (see
`agents/dm05-trainbot/`'s charter and its git history: `8149161`, `53e9bb6`). The team's
actual target task — small transparent plastic bag pick-and-place — has **no scene built
yet** (someone else is building it). This spec's pipeline is validated end-to-end on
pour-water now; once the bag scene lands, the same pipeline re-targets at it by changing
one config value (see Decision 4), with fresh data collection (out of this spec's scope —
that is `teleopbot`'s job) feeding in through the same interface.

### What already exists

- **`agents/vla-trainbot/`** is a real, working, resumable automation pipeline for GR00T
  N1.5/N1.6/N1.7 training: a `Stage` state machine (`GPU_WAIT → TRAINING → EVAL →
  DOWNLOADING → DEPLOYING → REPORTING → DONE`), GPU selection via `agents/tools/common/h100.py`,
  Pegasus H100 access via `agents/tools/common/pegasus.py` (Jupyter HTTP/WebSocket — **no
  SSH to Pegasus**), resumable+sha256-verified checkpoint download, SSH/SFTP deploy to the
  local asus-4090 box, and a live web dashboard. Its `EVAL` stage currently launches
  `evalbot`'s `run_eval.py` **remotely on the H100**, before any checkpoint is downloaded.
  It has **no pluggable model-family abstraction** on the training side — GR00T's shape
  (HF-Trainer log format, `checkpoint-<N>` directories, `optimizer.pt`/`scheduler.pt`
  exclusion rules) is baked directly into `stages/training_monitor.py` /
  `stages/downloader.py`. `starVLA` is claimed in its charter/config but has no working
  profile — aspirational, not implemented.
- **`agents/dm05-trainbot/`** exists but has **no automation** — a LeRobot→OpenDM JSONL
  converter, an OpenArm-O6 dataset/modality registration, and a LoRA launch wrapper
  (`launch_lora.sh`) that must be dispatched by hand over `pegasus.py`, with no
  state-machine, no resumable download-back, no auto-deploy, no dashboard. Its charter
  fixes the **licence boundary** (DM0.5 weights are Gemma-licensed; derivatives must never
  land under `artifacts/checkpoints/gr00t/`) and the **measurement rules** this spec's
  validation reuses verbatim (see Decision 5).
- **`agents/evalbot/`** already has a genuine per-model plugin layer on the **eval** side:
  `harness/utils/policy_client_factory.py` dispatches to `gr00t_client_adapter.py`,
  `dm05_client_adapter.py`, `starvla_client_adapter.py`, `rldx_client_adapter.py`. This
  spec's plugin pattern for **training** is the same idea applied to the other half of the
  pipeline — not a new invention.
- **`engines/vla/Isaac-GR00T/scripts/auto_finetune/`** is a separate, mature, actively
  maintained (by a different author) GR00T-only fine-tuning automation running entirely on
  Pegasus, driven over the same Jupyter HTTP/WS channel, with no LoRA support (partial
  fine-tune only: `tune_llm`/`tune_visual`/`tune_projector`/`tune_diffusion_model`). It has
  zero integration with `agents/` in either direction today. Aligning `vla-trainbot`'s own
  GR00T training path with it is a separate, deferred effort (**Spec B**, not this spec) —
  this spec does not touch that relationship.
- **`agents/rldx-trainbot/`** is not touched by this spec (different, stricter licence —
  non-commercial share-alike — and out of the requested scope).

## Goals

- One CLI (`trainbot.py run --model <gr00t_n17|dm05> --dataset <key>`) drives either
  model family through the same resumable pipeline: prepare data → train on Pegasus H100 →
  quick remote smoke-eval → download checkpoint to asus-4090 → deploy → full local eval in
  IsaacLab → report.
- Adding a model family means writing one plugin against a fixed interface, not touching
  the shared orchestration code.
- The pipeline is provably not broken relative to today: one full GR00T-N1.7 run through
  the new code must land the checkpoint at the same path convention and produce results
  consistent with the current pipeline's last known-good run.
- DM0.5 gets, for the first time, the same automation GR00T already has: resumable
  training launch, automatic checkpoint download-back, automatic deploy to asus-4090, and a
  dashboard — with no change to its licence-boundary or measurement-rule guarantees.
- Swapping the validated task (pour-water) for the real target task (bag pick-and-place)
  once its scene exists is a one-line config change, not a pipeline change.

## Non-Goals

- **Spec B** (aligning `vla-trainbot`'s GR00T training path with `scripts/auto_finetune`,
  and any further shared-framework extraction beyond what this spec needs) — explicitly
  deferred, tracked separately.
- Touching `agents/rldx-trainbot/` or generalizing this plugin pattern to RLDX-1.
- Building the bag pick-and-place IsaacLab scene, or any new data-collection tooling —
  both belong to other in-progress work (scene: another contributor; collection:
  `teleopbot`).
- Producing a final, submission-grade DM0.5-vs-GR00T-N1.7 verdict on pour-water. This
  spec's validation runs are pipeline-correctness checks (Decision 5), not the measured
  comparison itself — though they reuse the same measurement rules and may end up
  producing a real, citable number as a side effect.
- Any change to how RoboDojo/XPolicyLab (`engines/bench/RoboDojo`, `agents/robodojo-evalbot`)
  work. Fully separate subsystem, untouched.

## Decisions

### 1. Directory structure: shared core + per-model plugin folders

```
agents/vla-trainbot/
  core/                          # was harness/core/ — generalized, no model-specific logic
    pipeline_config.py            # loads config.yaml, resolves the active plugin by name
    pipeline_state.py             # Stage enum (Decision 3) + resumable state machine
    pipeline_runner.py             # drives stages, calls into the active TrainingPlugin
    pipeline_logging.py / pipeline_progress.py / pipeline_retry.py / net_util.py  # unchanged
    datasets.yaml                  # dataset_key -> source path + task metadata (Decision 4)
  models/
    gr00t_n17/
      plugin.py                    # implements TrainingPlugin (Decision 2); logic migrated
                                     # from today's stages/training_monitor.py, downloader.py
                                     # (deployer.py is deleted outright, not migrated — its
                                     # SSH/SFTP mechanics were never model-specific, and the
                                     # DEPLOYING stage it implemented is removed, see Decision 3)
      config.yaml                  # profile (n1d5/n1d7), train_cmd_template, etc.
    dm05/
      plugin.py                    # implements TrainingPlugin; wraps launch_lora.sh
      config.yaml                  # carries forward dm05-trainbot's licence-boundary +
                                     # measurement-rule settings (checkpoint_output_dir,
                                     # min_episodes, lora_arms, etc.)
      convert_lerobot_to_jsonl.py   # moved from agents/dm05-trainbot/harness/, unchanged
  trainbot.py                      # CLI: run --model <name> --dataset <key> | status | stop | dashboard
  web/dashboard.py                  # generalized to show progress for any active model
```

`agents/dm05-trainbot/` is retired as a standalone agent. Its charter content (licence
boundary, measurement rules, status/history) moves into
`agents/vla-trainbot/models/dm05/README.md`; `agents/README.md`'s table drops the
`dm05-trainbot` row. `agents/rldx-trainbot/` is unaffected and stays standalone (different
licence, out of scope).

The licence boundary is enforced through `models/dm05/config.yaml`'s
`checkpoint_output_dir: artifacts/checkpoints/dm05/` — `core/` never hardcodes or
special-cases this path; it only ever writes to whatever path the active plugin declares.
This is why the boundary survives the restructuring: it lives in plugin config, not in
shared logic that could accidentally merge the two artifact trees.

### 2. `TrainingPlugin` interface

`core/` only ever calls this interface — it holds no per-model knowledge:

```python
class TrainingPlugin(Protocol):
    name: str                         # "gr00t_n17" | "dm05"
    checkpoint_output_dir: str         # workspace-relative; the licence-boundary anchor

    def prepare_dataset(self, dataset_key: str, cfg: dict) -> Path:
        """Convert/stage the named dataset (see datasets.yaml) into this model's own
        training format. Idempotent — a dataset already prepared for this plugin is
        detected and skipped, not re-converted."""

    def build_train_command(self, cfg: dict, dataset_path: Path) -> LaunchSpec:
        """Return the command(s) to launch training on Pegasus, detached."""

    def parse_progress_line(self, line: str) -> dict | None:
        """Parse one training-log line into {step, loss, lr, grad_norm, eval_loss} for the
        shared metrics.jsonl, or None if the line carries no progress signal. See the open
        question below for DM0.5's own log format."""

    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """Pick the checkpoint directory to package, from a finished run's output tree."""

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> None:
        """Tar the inference-ready subset (GR00T: exclude optimizer.pt/scheduler.pt/
        rng_state.pth, same as today; DM0.5: LoRA adapter weights, typically much smaller)."""

    def eval_client_config(self) -> Path:
        """Path to the existing evalbot per-model JSON config
        (gr00t_n17_openarm_o6.json / dm05_openarm_o6.json — both already exist)."""
```

| Method | `gr00t_n17` plugin | `dm05` plugin |
| --- | --- | --- |
| `prepare_dataset` | migrated from existing LeRobot v2.1 + `modality.json` conversion | wraps `dm05-trainbot`'s existing `convert_lerobot_to_jsonl.py` unchanged |
| `build_train_command` | migrated from existing `training_monitor.py` torchrun template | wraps existing `launch_lora.sh` |
| `parse_progress_line` | migrated existing HF-Trainer-tqdm regexes | **new** — format not yet confirmed, see Open Questions |
| `resolve_best_checkpoint` / `package_checkpoint` | migrated existing logic | new — LoRA adapter checkpoints are small and structurally different from GR00T's sharded safetensors |
| `eval_client_config` | points at existing `gr00t_n17_openarm_o6.json` | points at existing `dm05_openarm_o6.json` |

### 3. Stage flow (removes one stage, adds one new stage)

```
GPU_WAIT → TRAINING → EVAL(remote smoke) → DOWNLOADING → LOCAL_EVAL → REPORTING → DONE
```

`DEPLOYING` is removed outright, not merely changed: this pipeline now runs **directly on
asus-4090** (confirmed this session — the old Windows-laptop relay that made a separate
SSH/SFTP hop to asus-4090 necessary is gone). `DOWNLOADING` already lands the checkpoint on
the same machine that runs `LOCAL_EVAL`, so the SSH/SFTP deploy step has nothing left to do.
`deployer.py` is deleted, not migrated — its `paramiko` SSH/SFTP mechanics were never
model-specific, so there is no "GR00T-specific part" of it for the `gr00t_n17` plugin to
inherit (contrast `training_monitor.py`/`downloader.py`, which genuinely did carry
GR00T-specific logic and are migrated into `models/gr00t_n17/plugin.py`).

| Stage | Shared logic | Plugin contributes |
| --- | --- | --- |
| `GPU_WAIT` | unchanged, `h100.py` | — |
| `TRAINING` | detached launch, log tailing, resume/retry | `build_train_command`, `parse_progress_line` |
| `EVAL` (remote) | unchanged shape: launches `evalbot/harness/run_eval.py` on the H100 via `pegasus.py`, **low episode count (3-5)** — a "did the checkpoint come out alive" gate, not a scored result | `eval_client_config` |
| `DOWNLOADING` | resumable HTTP-Range + sha256, **then extracts the checkpoint directly to its final local path** under `artifacts/checkpoints/<family>/<run_name>/` — this absorbs `DEPLOYING`'s old job | `resolve_best_checkpoint`, `package_checkpoint`, `checkpoint_output_dir` |
| **`LOCAL_EVAL`** *(new)* | runs `evalbot/harness/run_eval.py` **locally** on asus-4090 (no `pegasus.py` hop needed), episode count set by the measurement rules (Decision 5) — this is the number that feeds an actual comparison decision | `eval_client_config` (same config, larger `--target`) |
| `REPORTING` | HTML report: loss curve + both eval stages' results; optionally overlays another run's `metrics.jsonl` for a side-by-side comparison chart | — |

`LOCAL_EVAL` is persisted in `pipeline_state.json` like every other stage — an interruption
resumes from `LOCAL_EVAL`, not from the top. `EVAL` and `LOCAL_EVAL` are kept as two
separate stages (rather than one parameterized stage) because their failure modes differ
in kind — `EVAL` failures are usually Pegasus/H100 resource problems, `LOCAL_EVAL` failures
are usually a bad local deploy or an asus-4090 IsaacLab environment issue — and separating
them keeps retry/diagnosis targeted.

### 4. Dataset abstraction: swappable by config, not by code

```yaml
# agents/vla-trainbot/core/datasets.yaml
pour_water:
  source: <existing LeRobot dataset path — already collected>
  embodiment: openarm_o6_linkerhand
  cameras: [head, wrist_L, wrist_R]     # matches dm05-trainbot's existing pov_list rule
# bag_pickup:                            # added later, once the scene + data exist
#   source: <new LeRobot dataset path>
#   embodiment: openarm_o6_linkerhand
#   cameras: [head, wrist_L, wrist_R]
```

Both plugins' `prepare_dataset` read from the same `source` and convert independently into
their own model's format — this guarantees both models train on the literal same
underlying demonstrations, which is what makes the eventual comparison fair. Data
*collection* (teleop, scripted demos) is explicitly out of this pipeline's scope; it only
ever consumes an already-named, already-collected dataset. Retargeting at the bag
pick-and-place task is adding one entry to this file and passing `--dataset bag_pickup` —
no pipeline code changes.

### 5. Validation plan

**GR00T-N1.7 run (regression check)** — `trainbot.py run --model gr00t_n17 --dataset pour_water`:
1. Full stage sequence completes without manual intervention.
2. `metrics.jsonl` schema matches what today's parser produces.
3. Checkpoint lands at the **unchanged** path convention: `artifacts/checkpoints/gr00t/<run_name>/`.
4. Remote `EVAL` and local `LOCAL_EVAL` both produce real results (not crashes).
5. Loss trajectory and `LOCAL_EVAL` success rate are consistent with the last known-good
   run of the current (pre-refactor) pipeline on the same dataset/hyperparameters — not
   necessarily identical (training has real randomness), but not wildly different.
6. One deliberate mid-`TRAINING` interruption-and-resume, to prove the state machine still
   recovers correctly after the restructuring.

**DM0.5 run (first fully-automated run of previously-manual work)** — `trainbot.py run
--model dm05 --dataset pour_water`:
1. Full stage sequence completes without manual intervention (no hand-dispatched
   `launch_lora.sh` step).
2. Graceful degradation if `parse_progress_line` can't extract a live curve from OpenDM's
   log format (see Open Questions) — a stalled/absent metrics stream must not fail the
   pipeline.
3. Checkpoint lands at `artifacts/checkpoints/dm05/<run_name>/` — never under
   `artifacts/checkpoints/gr00t/`.
4. Reuses `agents/dm05-trainbot`'s existing measurement rules verbatim for `LOCAL_EVAL`'s
   episode count and scoring: LoRA on both arms, same camera set, ≥200 episodes per arm,
   final success rate with a 95% Wilson interval computed from episode logs (never video
   filenames).
5. Result is compared against `dm05-trainbot`'s last manually-obtained pour-water LoRA
   result (git history: task 11.9) as a sanity check — should be in the same ballpark,
   proving the automation didn't silently change what's being trained or measured.

Only after both validation runs pass does cleanup happen: retiring
`agents/dm05-trainbot/` and deleting the superseded pre-refactor `vla-trainbot` code. This
spec does not authorize deleting anything before both runs are confirmed green.

## Risks / Trade-offs

- **Real regression risk to a currently-relied-upon pipeline.** `vla-trainbot`'s GR00T path
  works today; migrating its stages into plugin form touches code that matters. Mitigated
  by Decision 5's explicit GR00T regression run and by doing the work on a branch/worktree
  with the ability to fall back to the pre-refactor code until both validation runs are green.
- **DM0.5's training-log format is unconfirmed** (Open Questions) — `parse_progress_line`
  may need to ship as a stub that only reports coarse running/done state, not a live loss
  curve, for the first version of the `dm05` plugin.
- **Two eval stages calling the same underlying `run_eval.py`** is a small amount of
  duplication in exchange for clearer failure attribution (see Decision 3's reasoning) —
  worth revisiting if it turns out to be more confusing than helpful in practice.
- **Charter/status drift**: `dm05-trainbot`'s own charter still says "Status: Not started"
  despite real work having happened (per its git history) — the migration should carry
  forward the *actual* history/status into `models/dm05/README.md`, not the stale charter
  text, so the new location doesn't inherit the same staleness.

## Migration Plan

1. Extract `core/` from `agents/vla-trainbot/harness/core/`, generalizing away GR00T-specific
   assumptions (verify none leak through — e.g. `pipeline_config.py`'s current profile
   handling is GR00T-specific and needs to become plugin-agnostic).
2. Build `models/gr00t_n17/plugin.py` from today's `stages/training_monitor.py` +
   `downloader.py` (`deployer.py` is deleted outright, not migrated — see Decision 3). Run
   the GR00T validation (Decision 5).
3. Build `models/dm05/plugin.py`, migrating `agents/dm05-trainbot/harness/`'s content in.
   Investigate OpenDM's actual training-log format first (Open Questions) before finalizing
   `parse_progress_line`. Run the DM0.5 validation (Decision 5).
4. Add the `LOCAL_EVAL` stage and wire `REPORTING`'s optional cross-run comparison chart.
5. Only once both validations are green: retire `agents/dm05-trainbot/` (fold its
   charter/README content into `models/dm05/README.md`), update `agents/README.md`, delete
   superseded pre-refactor code.

Rollback: steps 1-4 are additive/parallel until step 5's cleanup; the current
`agents/vla-trainbot` and `agents/dm05-trainbot` remain functional and untouched until both
validation runs pass.

## Open Questions

- **Does OpenDM's own training loop (invoked via `launch_lora.sh` → its
  `dm05_launcher.sh`) emit a parseable per-step log format at all** (tqdm-style loss/lr
  lines, or something else entirely)? This determines whether `dm05`'s `parse_progress_line`
  can produce a live loss curve for the dashboard, or must degrade to coarse status only.
  Resolve by reading the actual OpenDM training entry point before writing this method —
  first item in the implementation plan, not something to guess at during design.
- **Bag pick-and-place scene ETA** is external to this spec (owned by another contributor)
  — this spec does not block on it, and the dataset-swap mechanism (Decision 4) is the
  extent of this spec's coupling to that future event.
