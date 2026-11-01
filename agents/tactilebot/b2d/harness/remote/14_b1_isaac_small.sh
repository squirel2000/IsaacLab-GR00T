#!/usr/bin/env bash
# Pegasus feasibility test for B1: the UNMODIFIED official IsaacLab rsl_rl train.py on Dexsuite Reorient, headless, one GPU.
# usage: 14_b1_isaac_small.sh <gpu> <num_envs> <iters>   (logs under $B/b1_test; hard timeout; leftover processes are killed by PID at the end)
set -uo pipefail
GPU=${1:?gpu}; ENVS=${2:?envs}; ITERS=${3:?iters}
B=/data/VLA/tingying/b2d
mkdir -p $B/b1_test && cd $B/b1_test
export PATH=/home/gallop/.local/bin:$PATH OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y MPLBACKEND=Agg CUDA_VISIBLE_DEVICES=$GPU
nvidia-smi -i $GPU --query-gpu=memory.used,memory.total --format=csv,noheader
timeout -k 20 1500 $B/venv_b2d_isaac/bin/python $B/IsaacLab/scripts/reinforcement_learning/rsl_rl/train.py \
  --task Isaac-Dexsuite-Kuka-Allegro-Reorient-v0 --headless --num_envs $ENVS --max_iterations $ITERS --seed 1 > train_${ENVS}.log 2>&1 &
PID=$!
echo "pid=$PID" > train_${ENVS}.pid
wait $PID
echo "exit=$?" >> train_${ENVS}.log
# the official script ends with simulation_app.close(), which can hang: make sure nothing of ours is left on the GPU
for p in $(pgrep -f "rsl_rl/train.py --task Isaac-Dexsuite" ); do kill -9 $p 2>/dev/null; done
sleep 5
nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader >> train_${ENVS}.log
echo B1_SMALL_DONE >> train_${ENVS}.log
