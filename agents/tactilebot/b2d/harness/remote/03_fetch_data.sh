#!/usr/bin/env bash
# Pegasus: download + deep-validate the training prerequisites (replay data of task 06 and nvidia/GR00T-N1.5-3B at the pinned revision).
# b2d_fetch.py imports fetch_univtac/validate_h5 from a sibling "harness" dir (the bootstrap resolves parents[2]/harness), so mirror the layout.
set -euo pipefail
B=/data/VLA/tingying/b2d
export HF_HUB_DISABLE_XET=1 HF_HOME=$B/.cache/huggingface
export PATH=/home/gallop/.local/bin:$PATH UV_CACHE_DIR=$B/.cache/uv
# independent of the GR00T venv (which is still being built): a throw-away uv environment with just the download deps
PYRUN="uv run --no-project --python 3.10 --with huggingface_hub --with h5py --with numpy --with pyyaml python"
mkdir -p $B/agents/tactilebot/b2d/harness $B/agents/tactilebot/harness
cp -f $B/harness/b2d_fetch.py $B/harness/b2d_audit.py $B/harness/b2d_tactile.py $B/agents/tactilebot/b2d/harness/
cp -f $B/harness/fetch_univtac.py $B/harness/validate_h5.py $B/agents/tactilebot/harness/
cd $B/agents/tactilebot/b2d/harness
$PYRUN b2d_fetch.py --what base --workers 3 --min-free-gb 100 --dest $B/.cache/GR00T-N1.5-3B
$PYRUN b2d_fetch.py --what teleop --task 06_fruit_bowl_loading --workers 3 --min-free-gb 100 --dest $B/teleopdata
echo PEGASUS_DATA_DONE
