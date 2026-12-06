#!/usr/bin/env bash
# Pegasus-side FluxVLA setup for the pour-water parity run. Idempotent. Mirrors this repo's
# layout under the Pegasus workspace (same convention as engines/vla/Isaac-GR00T/.venv):
#   $WS/engines/vla/FluxVLA          FluxVLA @ 3fe5d10, venv at .venv
#   $WS/engines/vla/fluxvla_openarm  our overlay (uploaded with pegasus.py put)
#   $WS/artifacts/checkpoints/fluxvla/<model>/<run>   training work dirs
# Run detached, then poll the log for "SETUP DONE" / "SETUP FAILED":
#   $PEG run "nohup bash $WS/engines/vla/fluxvla_openarm/tools/pegasus_setup.sh > $WS/engines/vla/fluxvla_openarm/pegasus_setup.log 2>&1 &"
# Pegasus has no conda binary (only uv), so the env is a uv venv seeded with pip, and the
# build tools install_env.sh wants from conda (cmake<4, ninja) are pip-installed into it.
set -euo pipefail
trap 'echo "== $(date) SETUP FAILED (line $LINENO)"' ERR
WS=/data/VLA/tingying/IsaacLab-GR00T
REPO=$WS/engines/vla/FluxVLA
OVERLAY=$WS/engines/vla/fluxvla_openarm
ENV=$REPO/.venv
N17_SNAPSHOT=/data/.cache/huggingface/models--nvidia--GR00T-N1.7-3B/snapshots/2fc962b973bccdd5d8ce4f67cc63b264d6886495
export TMPDIR=/data/tmp TMP=/data/tmp TEMP=/data/tmp XDG_CACHE_HOME=/data/.cache HF_HOME=/data/.cache/huggingface
export UV_CACHE_DIR=/data/.cache/uv PIP_CACHE_DIR=/data/.cache/pip PATH="$HOME/.local/bin:$PATH"
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$WS/artifacts/checkpoints/fluxvla/gr00t_n17"

echo "== $(date) repo"
[ -d "$REPO/.git" ] || git clone https://github.com/FluxVLA/FluxVLA.git "$REPO"
git -C "$REPO" fetch --quiet origin && git -C "$REPO" checkout --quiet 3fe5d10
git -C "$REPO" rev-parse --short HEAD

echo "== $(date) venv"
[ -x "$ENV/bin/python" ] || uv venv --seed --python 3.10 "$ENV"
source "$ENV/bin/activate"
python -m pip install --quiet "cmake<4" ninja
cd "$REPO"
if ! python -c "import fluxvla, flash_attn" 2>/dev/null; then
  echo "== $(date) install_env.sh"
  bash scripts/install_env.sh real-only --skip-robocasa --skip-egl-setup --skip-build-tools --profile auto   # cmake<4/ninja pip-installed above (installer rejects python-wrapped cmake)
fi
python -m pip install --quiet pyzmq msgpack

echo "== $(date) init weights"
mkdir -p checkpoints
[ -e checkpoints/GR00T-N1.7-3B ] || ln -s "$N17_SNAPSHOT" checkpoints/GR00T-N1.7-3B
ls checkpoints/GR00T-N1.7-3B/config.json

echo "== $(date) data view"
VIEW=/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21
[ -d "$VIEW" ] || python "$OVERLAY/tools/make_lerobot_v21_view.py" /data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 "$VIEW"

python -c "import fluxvla, torch, flash_attn; print('fluxvla', fluxvla.__file__, 'cuda', torch.cuda.is_available(), torch.__version__, 'flash_attn', flash_attn.__version__)"
echo "== $(date) SETUP DONE"
