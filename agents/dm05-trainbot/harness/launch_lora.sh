#!/usr/bin/env bash
# agents/dm05-trainbot/harness/launch_lora.sh
#
# Thin wrapper around OpenDM's own `script/dm05_launcher.sh`, wrapping the exact command
# shape verified end-to-end by task 7 (openarm_o6_pourwater 10-step smoke train, on
# Pegasus, 2026-09-05 — see .superpowers/sdd/tasks/task-7-report.md for the full record,
# including two real OpenDM bugs hit and worked around below, neither invented for this
# script).
#
# Usage:
#   launch_lora.sh <dataset-name> <output-dir> <num-steps> [nproc_per_node] [save-steps]
#
# Example (the exact smoke-test invocation from task 7.3, reproduced by this wrapper):
#   launch_lora.sh openarm_o6_pourwater ./user_checkpoints/pourwater_smoke 10 1 10
#
# Runs wherever OpenDM + its Python env are installed (Pegasus today: /data/VLA/tingying/opendm).
# Never SSH — dispatch this over agents/tools/common/pegasus.py, detached (setsid nohup ... &
# disown), because a 10-step smoke run takes minutes and a real LoRA run takes far longer; see
# that module's own docs and this repo's Pegasus-dispatch convention (task 7's brief) for why a
# synchronous wrapper call will falsely look like it hung or failed.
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
#   PRECISION_POLICY     Passed to --model-config.precision-policy. Default: auto -- resolves to
#                        "bf16_mixed" when nproc_per_node=1, otherwise left unset (so OpenDM's
#                        own default, fp32_mixed, applies). See "Single-GPU precision bug" below
#                        for why this isn't simply always one value.
#   TMPDIR_BASE          Base dir for TMPDIR/TORCHINDUCTOR_CACHE_DIR/TRITON_CACHE_DIR (default:
#                        $OPENDM_REPO/../tmp_build, i.e. a sibling of the OpenDM checkout). See
#                        "noexec /tmp" below for why these three are always redirected.
#
# Two real OpenDM (commit 1890b1dd) bugs found while verifying this command in task 7, both
# worked around here without touching OpenDM's own source:
#
# 1. noexec /tmp: Pegasus mounts /tmp as a 1 GB noexec tmpfs. Triton/torch._inductor JIT-compile
#    a .so and mmap it with exec permission to load it -- impossible on a noexec filesystem, so
#    the very first training step fails with "ImportError: ...cuda_utils...so: failed to map
#    segment from shared object". Any box with a similarly restricted /tmp hits this; redirecting
#    the three cache-dir env vars below to a normal (non-noexec) filesystem fixes it regardless
#    of the underlying reason, so it's applied unconditionally, not just as a Pegasus special
#    case.
# 2. Single-GPU precision bug: opendm/trainer/trainer.py's create_accelerator_and_postprocess()
#    unconditionally calls _configure_fsdp_precision()/_configure_fsdp_auto_wrap() whenever
#    precision_policy == "fp32_mixed" (playground/dm05_sft_demo.py's own default) -- both read
#    self.accelerator.state.fsdp_plugin, which only exists when trainer.py's _link_exp_config()
#    actually configured FSDP, which it only does when world_size > 1. With --nproc_per_node 1,
#    world_size is 1, fsdp_plugin was never attached, and reading it raises AttributeError before
#    training step 1. Forcing bf16_mixed for single-GPU runs sidesteps the crash (both methods
#    early-return unless precision_policy == fp32_mixed) without changing anything the smoke
#    gate actually checks (dataset loads, norm stats compute, model trains and checkpoints, loss
#    decreases). Left unset for nproc_per_node > 1, where FSDP + fp32_mixed is exactly the
#    production LoRA recipe this policy exists for and should work as OpenDM intends.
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
PRECISION_POLICY="${PRECISION_POLICY:-auto}"
TMPDIR_BASE="${TMPDIR_BASE:-$OPENDM_REPO/../tmp_build}"

if [[ "$PRECISION_POLICY" == "auto" ]]; then
  if [[ "$NPROC_PER_NODE" -eq 1 ]]; then
    PRECISION_POLICY="bf16_mixed"     # see "Single-GPU precision bug" above
  else
    PRECISION_POLICY=""               # let OpenDM's own fp32_mixed default apply under FSDP
  fi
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

EXTRA_ARGS=()
if [[ -n "$PRECISION_POLICY" ]]; then
  EXTRA_ARGS+=(--model-config.precision-policy "$PRECISION_POLICY")
fi

exec script/dm05_launcher.sh \
  --exp playground/dm05_sft_demo.py \
  --nproc_per_node "$NPROC_PER_NODE" \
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
