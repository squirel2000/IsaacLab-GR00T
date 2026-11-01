#!/usr/bin/env bash
# Pegasus: GR00T N1.5 Tactile Cross env as a uv venv (Pegasus has no conda). Same pins as the official `[base]` extra
# (setup_env.sh does `pip install -e policy/GR00T_n15_Tactile_Cross[base] modelscope`) + the flash-attn wheel that the
# official base extra omits. Stops at the first error.
set -euo pipefail
export PATH=/home/gallop/.local/bin:$PATH
B=/data/VLA/tingying/b2d
export UV_CACHE_DIR=$B/.cache/uv HF_HOME=$B/.cache/huggingface HF_HUB_CACHE=$B/.cache/huggingface/hub
export HF_MODULES_CACHE=$B/.cache/huggingface/modules TORCH_HOME=$B/.cache/torch WANDB_DIR=$B/.cache/wandb
mkdir -p $UV_CACHE_DIR
VENV=$B/venv_b2d_gr00t
[ -d $VENV ] || uv venv --python 3.10 $VENV
source $VENV/bin/activate
cd $B/Bench2Dex
PYTHONNOUSERSITE=1 uv pip install -e "policy/GR00T_n15_Tactile_Cross[base]" modelscope
PYTHONNOUSERSITE=1 uv pip install --no-deps "https://github.com/Dao-AILab/flash-attention/releases/download/v2.7.1.post4/flash_attn-2.7.1.post4+cu12torch2.5cxx11abiFALSE-cp310-cp310-linux_x86_64.whl"
export PYTHONPATH=$B/Bench2Dex:$B/Bench2Dex/policy/GR00T_n15_Tactile_Cross/src
python - <<'PY'
import torch, transformers, flash_attn
from policy.GR00T_n15_Tactile_Cross.gr00t_dex2bench_config import Dex2BenchGR00TDataConfig
print("torch", torch.__version__, "cuda", torch.version.cuda, "avail", torch.cuda.is_available(), "n", torch.cuda.device_count())
print("transformers", transformers.__version__, "flash_attn", flash_attn.__version__, "dims", Dex2BenchGR00TDataConfig().max_state_dim)
PY
echo PEGASUS_ENV_DONE
