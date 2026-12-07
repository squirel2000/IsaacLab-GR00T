#!/usr/bin/env bash
# Run on Pegasus after staging the hdmi_gates Python sources and manifest.
# One shard per freshly idle card; call once per GPU UUID with distinct shard indices.
# Example: bash hdmi_gates/skill_s2_h100.sh GPU-... 0 2 /data/VLA/tingying/s2_work
set -euo pipefail
GPU_UUID=${1:?GPU UUID} DIRECTION=${2:?cardinal direction}
SHARD_INDEX="smoke_$DIRECTION"
S2_WORK=${3:?isolated workspace containing agents/tactilebot/hdmi_gates and engines symlink}
S2_PORT=/data/VLA/tingying/univtac_h100
export CUDA_VISIBLE_DEVICES="$GPU_UUID" OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
# Vulkan renderer uses the physical adapter index; CUDA is remapped to cuda:0.
if [[ -n "${S2_PROBE_CLEAR_BUNDLE:-}" ]]; then
    export PYTHONPATH="/data/VLA/tingying/s2_readouts_env/lib/python3.11/site-packages${PYTHONPATH:+:$PYTHONPATH}"
fi
export S2_RENDER_GPU
S2_RENDER_GPU=$(nvidia-smi -i "$GPU_UUID" --query-gpu=index --format=csv,noheader,nounits)
export HDMI_MAX_CONCURRENT=1 HDMI_MIN_FREE_MIB=12000
export S2_SIM_PYTHON="${S2_PROBE_PYTHON:-$S2_PORT/env/bin/python}" S2_TASK_RUNNER="$S2_PORT/task_runner.py"
export VK_ICD_FILENAMES=/data/VLA/tingying/vulkan_icd/nvidia_icd.json
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y MPLBACKEND=Agg
export LD_LIBRARY_PATH=/usr/local/cuda/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export XDG_CACHE_HOME="$S2_WORK/cache_$SHARD_INDEX" TMPDIR="$S2_WORK/tmp_$SHARD_INDEX"
export XDG_CONFIG_HOME="$S2_WORK/config_$SHARD_INDEX" S2_KIT_ROOT="$S2_WORK/kit_$SHARD_INDEX"
export CUDA_CACHE_PATH="$XDG_CACHE_HOME/cuda" TORCH_EXTENSIONS_DIR="$XDG_CACHE_HOME/torch"
export __GL_SHADER_DISK_CACHE_PATH="$XDG_CACHE_HOME/gl"
mkdir -p "$XDG_CACHE_HOME" "$TMPDIR" "$XDG_CONFIG_HOME"
cd "$S2_WORK/agents/tactilebot"
S2_SMOKE_SCRIPT=hdmi_gates/skill_s2c_smoke.py
if [[ "$DIRECTION" == *,* ]]; then S2_SMOKE_SCRIPT=hdmi_gates/skill_s2c2_smoke_batch.py; fi
exec "$S2_SIM_PYTHON" "$S2_SMOKE_SCRIPT" --headless \
    --root "$S2_WORK/smokes" --direction "$DIRECTION" "${@:4}"
