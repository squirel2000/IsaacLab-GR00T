#!/usr/bin/env bash
# Pegasus: dedicated Isaac Sim 5.1 + Isaac Lab v2.3.2 environment mirroring the local env_b2d, then a camera render test.
# Does NOT touch the shared env_isaaclab. usage: 13_h100_render_setup.sh <gpu>
set -euo pipefail
GPU=${1:?gpu}
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y MPLBACKEND=Agg
V=$B/venv_b2d_isaac
[ -x $V/bin/python ] || uv venv --python 3.11 $V
if [ ! -f $V/.deps_installed ]; then
  # the frozen list is a complete closed set (it contains the known fastapi/starlette pin conflict that pip tolerates and uv rejects) -> --no-deps
  # flatdict is an sdist that imports pkg_resources without declaring setuptools as a build dependency (pip builds it with the env's setuptools)
  uv pip install --python $V/bin/python "setuptools==80.9.0" wheel
  uv pip install --python $V/bin/python --no-deps -r $B/harness/remote/b2d_isaac_requirements.txt \
     --no-build-isolation-package flatdict \
     --extra-index-url https://pypi.nvidia.com --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
  touch $V/.deps_installed
fi
if [ ! -d $B/IsaacLab ]; then
  git clone --branch v2.3.2 --depth 1 https://github.com/isaac-sim/IsaacLab.git $B/IsaacLab
fi
for p in isaaclab isaaclab_assets isaaclab_contrib isaaclab_mimic isaaclab_rl isaaclab_tasks; do
  uv pip install --python $V/bin/python --no-deps -e $B/IsaacLab/source/$p
done
cd $B/harness
CUDA_VISIBLE_DEVICES=$GPU $V/bin/python -c "import isaaclab, torch; print('isaaclab', isaaclab.__file__, 'torch', torch.__version__)"
CUDA_VISIBLE_DEVICES=$GPU $V/bin/python h100_render_test.py --out $B/render_test.png --frames 20
echo SETUP_AND_RENDER_DONE
