#!/usr/bin/env bash
# Pegasus: tiny non-tactile GR00T N1.5 control run on a given task, only to obtain experiment_cfg/metadata.json (normalisation statistics
# of THIS task's data) for the published baseline checkpoint, which ships without it. usage: 18_smoke_task_control.sh <gpu> <task_num> <batch> <steps> <tag>
set -euo pipefail
GPU=${1:?gpu}; TASKN=${2:?task number}; BATCH=${3:-4}; STEPS=${4:-30}; TAG=${5:-smoke_meta}
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
source $B/venv_b2d_gr00t/bin/activate
G=$(PYTHONPATH=$PWD/policy/GR00T_n15/src:$PWD python -c "import gr00t;print(gr00t.__file__)" 2>/dev/null | tail -1)
case "$G" in $PWD/policy/GR00T_n15/src/*) ;; *) echo "ABORT: gr00t not from policy/GR00T_n15/src"; exit 3;; esac
bash policy/GR00T_n15/train.sh $TASKN --gpu $GPU --steps $STEPS --save-steps $STEPS --batch $BATCH --workers 4 --tag $TAG --no-tmux
echo PEGASUS_SMOKE_META_DONE
