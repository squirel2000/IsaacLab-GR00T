#!/usr/bin/env bash
# Pegasus G7 control: OFFICIAL non-tactile policy/GR00T_n15/train.sh 06, all official defaults
# (lr 1e-4, 20k steps, batch 64, save 1000, workers 12, seed 42), same data + same base model as the tactile run.
# Only local-path patch 0002 is applied (conda line + base_model_path). Aborts if gr00t is not imported from GR00T_n15/src.
set -euo pipefail
GPU=${1:?gpu index}
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
if ! grep -q 'GR00T_VENV' policy/GR00T_n15/train.sh; then
  git apply --check $B/patches/0002-local-paths-gr00t-n15.patch
  git apply $B/patches/0002-local-paths-gr00t-n15.patch
fi
sed -i -E "s#^base_model_path: .*#base_model_path: $B/.cache/GR00T-N1.5-3B#" policy/GR00T_n15/deploy_policy.yml
grep -n "^base_model_path" policy/GR00T_n15/deploy_policy.yml
source $B/venv_b2d_gr00t/bin/activate
G=$(PYTHONPATH=$PWD/policy/GR00T_n15/src:$PWD python -c "import gr00t,sys;print(gr00t.__file__)" 2>/dev/null | tail -1)
echo "gr00t imported from: $G"
case "$G" in $PWD/policy/GR00T_n15/src/*) ;; *) echo "ABORT: gr00t not from policy/GR00T_n15/src"; exit 3;; esac
if PYTHONPATH=$PWD/policy/GR00T_n15/src:$PWD python -c "import gr00t.model.action_head.tactile_token_encoder" 2>/dev/null; then echo "ABORT: tactile module importable in control env"; exit 4; fi
bash policy/GR00T_n15/train.sh 06 --gpu $GPU --no-tmux
echo PEGASUS_CONTROL_DONE
