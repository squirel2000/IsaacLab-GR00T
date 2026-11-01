#!/usr/bin/env bash
# Pegasus G5 smoke: the OFFICIAL train.sh (patched paths only), tiny step count, on the idle GPU given as $1, batch size $2.
set -euo pipefail
GPU=${1:?gpu index}; BATCH=${2:-8}; STEPS=${3:-30}; TAG=${4:-smoke}
B=/data/VLA/tingying/b2d
mkdir -p $B/policy_ckpt
export GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
bash policy/GR00T_n15_Tactile_Cross/train.sh 06 --gpu $GPU --steps $STEPS --save-steps 15 --batch $BATCH --workers 8 --tag $TAG --no-tmux
echo PEGASUS_SMOKE_DONE
