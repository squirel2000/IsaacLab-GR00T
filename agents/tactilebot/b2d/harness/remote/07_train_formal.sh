#!/usr/bin/env bash
# Pegasus G5 formal run: OFFICIAL train.sh 06 with ALL official defaults (lr 1e-4, 20k steps, batch 64, save 1000, workers 12, seed 42), only --gpu given.
set -euo pipefail
GPU=${1:?gpu index}
B=/data/VLA/tingying/b2d
export GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
bash policy/GR00T_n15_Tactile_Cross/train.sh 06 --gpu $GPU --no-tmux
echo PEGASUS_FORMAL_DONE
