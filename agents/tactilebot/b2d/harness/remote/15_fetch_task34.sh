#!/usr/bin/env bash
# Pegasus: download + validate task 34 replay data (18 GB). Needs >= 100 GB free (checked).
set -euo pipefail
B=/data/VLA/tingying/b2d
export HF_HUB_DISABLE_XET=1 HF_HOME=$B/.cache/huggingface PATH=/home/gallop/.local/bin:$PATH UV_CACHE_DIR=$B/.cache/uv
free=$(df -BG --output=avail /data | tail -1 | tr -dc 0-9); [ "$free" -ge 100 ] || { echo "only ${free} GB free"; exit 1; }
uv run --no-project --python 3.10 --with huggingface_hub --with h5py --with numpy python $B/remote/fetch_task34_pegasus.py
