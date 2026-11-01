#!/usr/bin/env bash
# Pegasus G7 variance run: OFFICIAL train.sh 06 with all official defaults except --seed and --tag.
# usage: 09_train_seed.sh <tactile|control> <gpu> <seed>
set -euo pipefail
VARIANT=${1:?tactile|control}; GPU=${2:?gpu index}; SEED=${3:?seed}
B=/data/VLA/tingying/b2d
TAG=bs64_step20000_gpu1_lr1_seed${SEED}
export PATH=/home/gallop/.local/bin:$PATH GR00T_VENV=$B/venv_b2d_gr00t HF_HUB_DISABLE_XET=1
cd $B/Bench2Dex
source $B/venv_b2d_gr00t/bin/activate
case "$VARIANT" in
  tactile)
    bash policy/GR00T_n15_Tactile_Cross/train.sh 06 --gpu $GPU --seed $SEED --tag $TAG --no-tmux ;;
  control)
    G=$(PYTHONPATH=$PWD/policy/GR00T_n15/src:$PWD python -c "import gr00t;print(gr00t.__file__)" 2>/dev/null | tail -1)
    echo "gr00t imported from: $G"
    case "$G" in $PWD/policy/GR00T_n15/src/*) ;; *) echo "ABORT: gr00t not from policy/GR00T_n15/src"; exit 3;; esac
    if PYTHONPATH=$PWD/policy/GR00T_n15/src:$PWD python -c "import gr00t.model.action_head.tactile_token_encoder" 2>/dev/null; then echo "ABORT: tactile module importable in control env"; exit 4; fi
    bash policy/GR00T_n15/train.sh 06 --gpu $GPU --seed $SEED --tag $TAG --no-tmux ;;
  *) echo "unknown variant $VARIANT"; exit 2 ;;
esac
echo PEGASUS_SEED_DONE
