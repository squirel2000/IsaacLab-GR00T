#!/usr/bin/env bash
# agents/dm05-trainbot/harness/launch_lora.sh
#
# Thin wrapper around OpenDM's own `script/dm05_launcher.sh`, wrapping the exact command
# shape verified end-to-end by task 7 (openarm_o6_pourwater 10-step smoke train, on
# Pegasus, 2026-09-05 — see .superpowers/sdd/tasks/task-7-report.md for the full record,
# including three real OpenDM bugs/gaps hit and worked around below, none invented for
# this script).
#
# Usage:
#   launch_lora.sh <dataset-name> <output-dir> <num-steps> [nproc_per_node] [save-steps]
#
# Example (the LoRA smoke-test invocation from task 7's fix round):
#   launch_lora.sh openarm_o6_pourwater ./user_checkpoints/pourwater_smoke_lora 10 1 10
#
# Runs wherever OpenDM + its Python env are installed (Pegasus today: /data/VLA/tingying/opendm).
# Never SSH — dispatch this over agents/shared/tools/common/pegasus.py, detached (setsid nohup ... &
# disown), because a 10-step smoke run takes minutes and a real LoRA run takes far longer; see
# that module's own docs and this repo's Pegasus-dispatch convention (task 7's brief) for why a
# synchronous wrapper call will falsely look like it hung or failed.
#
# LoRA is ON by default — this file's whole purpose. `agents/dm05-trainbot/charter.md`
# ("Tuning is LoRA on both arms... full fine-tunes are reference only, never the measured
# pair") and this task's own gate require it. Set `USE_LORA=0` only to run a reference full
# fine-tune (never the primary comparison arm — see charter.md).
#
# Requires, all overridable via environment variables so the same script covers Pegasus and any
# future box without editing it:
#   OPENDM_REPO         OpenDM checkout root (default: /data/VLA/tingying/opendm).
#                        Must contain a Python env at $OPENDM_REPO/.venv (created per OpenDM's
#                        own README "Local Installation", plus the `flash_attn` package —
#                        DM05ModelConfig defaults `vision_attn_implementation` to
#                        "flash_attention_2", so it is not optional for a default-config run).
#                        Must also contain the DM05 base checkpoint at
#                        $OPENDM_REPO/checkpoints/DM05 (task 7.1).
#   OPENDM_DATA_PATH     Directory holding the dataset's register_dataset() module —
#                        agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py's own
#                        docstring explains why this env var (not the default in-package
#                        directory scan) is what makes a dataset name like
#                        "openarm_o6_pourwater" resolve at all. Default assumes that configs/
#                        directory has been uploaded to Pegasus at the path below; adjust if it
#                        lives somewhere else on the box you're running on.
#   JSONL_DIR/IMAGE_DIR  Override the dataset registry's own (repo-relative, placeholder)
#                        jsonl_dir/image_dir — see that file's comment: the data lives outside
#                        the OpenDM repo on every machine this runs on. Defaults point at the
#                        pour-water JSONL tree placed alongside the raw dataset on Pegasus by
#                        task 7.2 (jsonl/ uploaded as a sibling of the raw dataset's own
#                        data/meta/videos, so the JSONL's "../videos/..." references resolve).
#   COMPUTE_NORM_STATS_MAX_BATCHES  Passed straight through; 1 is enough to smoke-test that norm
#                        stats compute at all, raise it for a real training run.
#   USE_LORA             1 (default) launches real LoRA training; 0 launches a reference full
#                        fine-tune instead. See "LoRA vs. full fine-tune" below for what each
#                        setting actually changes and why.
#   PRECISION_POLICY     Passed to --model-config.precision-policy. Default: auto -- when
#                        USE_LORA=1, always resolves to "bf16_mixed" (matching OpenDM's own
#                        SO101 LoRA reference recipe, playground/dm05_so101_lora.py, which
#                        leaves this at its library default rather than overriding it); when
#                        USE_LORA=0, resolves to "bf16_mixed" only for nproc_per_node=1,
#                        otherwise left unset so OpenDM's own fp32_mixed default applies. See
#                        "Single-GPU precision bug" below for why this isn't one fixed value.
#   LORA_DUMP_PATH       Where to write the LoRA trainable-parameter summary JSON (default:
#                        <output-dir>/lora_trainable_summary.json). OpenDM's own
#                        DM05LoraConfig.dump_trainable_path writes this automatically whenever
#                        LoRA is applied (opendm/model/dm05/dm05_lora.py's
#                        _dump_trainable_summary) — trainable/frozen parameter counts, the
#                        trainable ratio, and every LoRA parameter name — which is the direct
#                        evidence that a run actually used LoRA rather than a full fine-tune,
#                        not just "the process didn't crash." The upstream default
#                        (user_checkpoints/dm05_sft/trainable_summaries/dm05_lora_libero_pi0_all.json)
#                        is SO101/LIBERO-specific and unrelated to this run's own output dir, so
#                        it's always overridden here rather than left at that default.
#   TMPDIR_BASE          Base dir for TMPDIR/TORCHINDUCTOR_CACHE_DIR/TRITON_CACHE_DIR (default:
#                        $OPENDM_REPO/../tmp_build, i.e. a sibling of the OpenDM checkout). See
#                        "noexec /tmp" below for why these three are always redirected.
#
# Three real OpenDM (commit 1890b1dd) bugs/gaps found while verifying this command in task 7,
# all worked around here without touching OpenDM's own source:
#
# 1. LoRA was never actually wired up (found in task 7 review, fixed in the same task's fix
#    round). `playground/dm05_sft_demo.py` — the only --exp file this wrapper uses, since it's
#    the one generic, dataset-name-driven entry point rather than a per-robot recipe like
#    dm05_so101_lora.py/dm05_libero_lora.py — hardcodes `use_lora=False` at the top of its
#    `DM05Exp` subclass. `opendm.exp.dm05_exp.DM05Exp.build_model()` (the real structural
#    toggle: False returns the plain base model, True wraps it via
#    `_wrap_new_lora_for_training`/`apply_lora_to_dm05_model`, a genuine PEFT-style rank-32
#    adapter) only ever sees whatever `--use-lora` resolves to on the CLI. Confirmed the exact
#    flag names by reading `--help` directly rather than guessing tyro's dataclass-to-CLI
#    naming: `--use-lora {None,True,False}` (top-level field on DM05Exp, not nested under
#    model-config) and `--trainer-config.fsdp1 {None,True,False}`.
# 2. Single-GPU / non-FSDP + fp32_mixed precision bug: `opendm/trainer/trainer.py`'s
#    `create_accelerator_and_postprocess()` unconditionally calls
#    `_configure_fsdp_precision()`/`_configure_fsdp_auto_wrap()` whenever `precision_policy ==
#    "fp32_mixed"` (dm05_sft_demo.py's own full-fine-tune default) -- both read
#    `self.accelerator.state.fsdp_plugin`, which only exists when `_link_exp_config()` actually
#    configured FSDP, which only happens when `trainer_config.fsdp1 and world_size > 1`. Real
#    LoRA training (per OpenDM's own SO101 reference recipe) sets `fsdp1=False` outright --
#    LoRA-with-FSDP isn't a combination this codebase's own reference recipes use -- which
#    means this bug is structurally avoided for the LoRA path (fsdp1=False keeps
#    precision_policy at the base bf16_mixed default, which both `_configure_fsdp_*` methods
#    early-return on without touching `fsdp_plugin` at all). It only resurfaces for a `USE_LORA=0`
#    single-GPU full-fine-tune smoke test, which is why the auto precision-policy logic below
#    still special-cases `nproc_per_node=1` for that path.
# 3. noexec /tmp: Pegasus mounts /tmp as a 1 GB noexec tmpfs. Triton/torch._inductor JIT-compile
#    a .so and mmap it with exec permission to load it -- impossible on a noexec filesystem, so
#    the very first training step fails with "ImportError: ...cuda_utils...so: failed to map
#    segment from shared object". Any box with a similarly restricted /tmp hits this; redirecting
#    the three cache-dir env vars below to a normal (non-noexec) filesystem fixes it regardless
#    of the underlying reason, so it's applied unconditionally, not just as a Pegasus special
#    case.
set -euo pipefail

usage() {
  echo "usage: $(basename "$0") <dataset-name> <output-dir> <num-steps> [nproc_per_node] [save-steps]" >&2
  exit 1
}

DATASET_NAME="${1:?$(usage)}"
OUTPUT_DIR="${2:?$(usage)}"
NUM_STEPS="${3:?$(usage)}"
NPROC_PER_NODE="${4:-1}"
SAVE_STEPS="${5:-$NUM_STEPS}"

OPENDM_REPO="${OPENDM_REPO:-/data/VLA/tingying/opendm}"
JSONL_DIR="${JSONL_DIR:-/data/VLA/tingying/datasets/pourwater/jsonl/}"
IMAGE_DIR="${IMAGE_DIR:-/data/VLA/tingying/datasets/pourwater/}"
OPENDM_DATA_PATH="${OPENDM_DATA_PATH:-/data/VLA/tingying/dm05_dataset_configs}"
COMPUTE_NORM_STATS_MAX_BATCHES="${COMPUTE_NORM_STATS_MAX_BATCHES:-1}"
USE_LORA="${USE_LORA:-1}"
PRECISION_POLICY="${PRECISION_POLICY:-auto}"
LORA_DUMP_PATH="${LORA_DUMP_PATH:-$OUTPUT_DIR/lora_trainable_summary.json}"
TMPDIR_BASE="${TMPDIR_BASE:-$OPENDM_REPO/../tmp_build}"
# 29500 is torchrun's own default and Pegasus is a shared, non-containerized box -- another
# user's unrelated single-node torchrun job (also defaulting to 29500) can already be bound to
# it, which fails this job's rendezvous with EADDRINUSE and looks like a training crash, not a
# port collision (found 2026-09-23, task 11's first real dm05 launch: /data/VLA/OpenWAM's own
# job had held 29500 since Sep 19). Default to a less-common port; still overridable.
MASTER_PORT="${MASTER_PORT:-29601}"

EXTRA_ARGS=()

if [[ "$USE_LORA" == "1" ]]; then
  EXTRA_ARGS+=(--use-lora True --trainer-config.fsdp1 False
               --model-config.lora-config.dump-trainable-path "$LORA_DUMP_PATH")
  if [[ "$PRECISION_POLICY" == "auto" ]]; then
    PRECISION_POLICY="bf16_mixed"   # matches OpenDM's own SO101 LoRA reference recipe
  fi
else
  if [[ "$PRECISION_POLICY" == "auto" ]]; then
    if [[ "$NPROC_PER_NODE" -eq 1 ]]; then
      PRECISION_POLICY="bf16_mixed"     # see "Single-GPU / non-FSDP + fp32_mixed" above
    else
      PRECISION_POLICY=""                # let OpenDM's own fp32_mixed default apply under FSDP
    fi
  fi
fi

if [[ -n "$PRECISION_POLICY" ]]; then
  EXTRA_ARGS+=(--model-config.precision-policy "$PRECISION_POLICY")
fi

export OPENDM_DATA_PATH
export TMPDIR="$TMPDIR_BASE"
export TORCHINDUCTOR_CACHE_DIR="$TMPDIR_BASE/inductor"
export TRITON_CACHE_DIR="$TMPDIR_BASE/triton"
mkdir -p "$TORCHINDUCTOR_CACHE_DIR" "$TRITON_CACHE_DIR"

if [[ ! -d "$OPENDM_REPO" ]]; then
  echo "launch_lora.sh: OPENDM_REPO not found: $OPENDM_REPO" >&2
  exit 1
fi
if [[ ! -x "$OPENDM_REPO/.venv/bin/python" ]]; then
  echo "launch_lora.sh: no Python env at $OPENDM_REPO/.venv (see this script's header for setup)" >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$OPENDM_REPO/.venv/bin/activate"
cd "$OPENDM_REPO"

exec script/dm05_launcher.sh \
  --exp playground/dm05_sft_demo.py \
  --nproc_per_node "$NPROC_PER_NODE" \
  --master_port "$MASTER_PORT" \
  --task train \
  --data-config.dataset-name "$DATASET_NAME" \
  --data-config.jsonl-dir "$JSONL_DIR" \
  --data-config.image-dir "$IMAGE_DIR" \
  --model-config.model-name-or-path "$OPENDM_REPO/checkpoints/DM05" \
  --data-config.compute-norm-stats-max-batches "$COMPUTE_NORM_STATS_MAX_BATCHES" \
  --trainer-config.num-train-steps "$NUM_STEPS" \
  --trainer-config.save-steps "$SAVE_STEPS" \
  --trainer-config.output-dir "$OUTPUT_DIR" \
  "${EXTRA_ARGS[@]}"
