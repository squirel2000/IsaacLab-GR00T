#!/usr/bin/env bash
# Pegasus: 30-step tactile GR00T smoke on a task (checks the tactile variant builds and trains on this robot). usage: <gpu> <task_num> <batch>
set -euo pipefail
GPU=${1:?gpu}; TASKN=${2:?task}; BATCH=${3:-4}
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
source $B/venv_b2d_gr00t/bin/activate
bash policy/GR00T_n15_Tactile_Cross/train.sh $TASKN --gpu $GPU --steps 30 --save-steps 30 --batch $BATCH --workers 4 --tag smoke_tactile --no-tmux
echo PEGASUS_SMOKE_TACTILE_DONE
