#!/usr/bin/env bash
set -euo pipefail
GPU=${1:?gpu}; MODEL=${2:?model dir}
B=/data/VLA/tingying/b2d
S=$B/replay_check_subset/06_fruit_bowl_loading/replay-generalization
mkdir -p $S
for i in 0 1 2; do ln -sfn $B/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization/episode_00000$i.hdf5 $S/episode_00000$i.hdf5; done
source $B/venv_b2d_gr00t/bin/activate
export CUDA_VISIBLE_DEVICES=$GPU PYTHONPATH=$B/Bench2Dex/policy/GR00T_n15_Tactile_Cross/src:$B/Bench2Dex HF_HOME=$B/.cache/huggingface
cd $B/Bench2Dex
python $B/harness/g5_grad_check.py $MODEL $S
