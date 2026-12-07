#!/usr/bin/env bash
# Separate S3 staging workspace; never deploy over running S2 training/collection.
set -euo pipefail
GPU_UUID=${1:?GPU UUID} SHARD_INDEX=${2:?shard index} SHARD_COUNT=${3:?shard count}
S3_WORK=${4:?isolated workspace} S3_BUNDLE=${5:?absolute bundle directory or joblib}
S3_PORT=/data/VLA/tingying/univtac_h100
export CUDA_VISIBLE_DEVICES="$GPU_UUID" OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
export S2_RENDER_GPU
S2_RENDER_GPU=$(nvidia-smi -i "$GPU_UUID" --query-gpu=index --format=csv,noheader,nounits)
export HDMI_MAX_CONCURRENT=1 HDMI_MIN_FREE_MIB=12000
# Overlay has sklearn/joblib; retained simulator environment is read-only.
# Retained Python activates simulator editable-install .pth hooks. Overlay only
# the readout packages; never alter either environment.
export PYTHONPATH="/data/VLA/tingying/s2_readouts_env/lib/python3.11/site-packages${PYTHONPATH:+:$PYTHONPATH}"
export S2_SIM_PYTHON="$S3_PORT/env/bin/python"
export S2_TASK_RUNNER="$S3_PORT/task_runner.py"
export VK_ICD_FILENAMES=/data/VLA/tingying/vulkan_icd/nvidia_icd.json
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y MPLBACKEND=Agg
export LD_LIBRARY_PATH=/usr/local/cuda/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export XDG_CACHE_HOME="$S3_WORK/cache_$SHARD_INDEX" TMPDIR="$S3_WORK/tmp_$SHARD_INDEX"
export XDG_CONFIG_HOME="$S3_WORK/config_$SHARD_INDEX" S2_KIT_ROOT="$S3_WORK/kit_$SHARD_INDEX"
export CUDA_CACHE_PATH="$XDG_CACHE_HOME/cuda" TORCH_EXTENSIONS_DIR="$XDG_CACHE_HOME/torch"
export __GL_SHADER_DISK_CACHE_PATH="$XDG_CACHE_HOME/gl"
mkdir -p "$XDG_CACHE_HOME" "$TMPDIR" "$XDG_CONFIG_HOME"
cd "$S3_WORK/agents/tactilebot"
exec "$S2_SIM_PYTHON" hdmi_gates/skill_s3_gate.py run --headless \
  --manifest "$S3_WORK/manifest.json" --s2-manifest "$S3_WORK/s2_manifest.json" \
  --output-root "$S3_WORK/data" --bundle "$S3_BUNDLE" \
  --shard-index "$SHARD_INDEX" --shards "$SHARD_COUNT" "${@:6}"
