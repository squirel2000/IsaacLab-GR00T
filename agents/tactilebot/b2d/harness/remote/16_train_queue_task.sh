#!/usr/bin/env bash
# Pegasus: official ACT / ACT-Tactile training queue for any Bench2Dex task (same settings as 12_train_queue.sh).
# usage: 16_train_queue_task.sh <gpu> <task_dir_name> <robot_key> <state_dim> <job> [<job> ...]   job = act:<seed> | acttac:<seed>
# Waits until the GPU holds < 5 GB (nobody else on it); aborts the chain if a run fails; never deletes anything.
set -euo pipefail
GPU=${1:?gpu}; TASK=${2:?task}; RK=${3:?robot_key}; SD=${4:?state_dim}; shift 4
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH MPLBACKEND=Agg PYTHONPATH=$B/harness/shims:$B/Bench2Dex
source $B/venv_b2d_gr00t/bin/activate
DS=$B/teleopdata/dataset/$TASK/replay-generalization
TN=${TASK%%_*}
OUT=$B/act_runs_t$TN; mkdir -p $OUT
until [ "$(nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader,nounits | tr -d ' ')" -lt 5000 ]; do echo "[queue] GPU $GPU busy ($(date -u +%T)), waiting"; sleep 300; done
for JOB in "$@"; do
  KIND=${JOB%%:*}; SEED=${JOB##*:}
  echo "[queue] $KIND seed=$SEED start $(date -u +%T)"
  if [ "$KIND" = act ]; then
    (cd $B/Bench2Dex/policy/ACT && CUDA_VISIBLE_DEVICES=$GPU python imitate_episodes.py --task $TASK --policy_class ACT \
       --kl_weight 10 --chunk_size 30 --hidden_dim 512 --batch_size 32 --dim_feedforward 3200 --num_epochs 6000 --lr 1e-5 \
       --state_dim $SD --use_active_dof --robot_key $RK --step_delay 0.12 --seed $SEED --dataset_dir $DS --ckpt_dir $OUT/act_s$SEED) \
       > $OUT/act_s$SEED.log 2>&1
  else
    (cd $B/Bench2Dex && CUDA_VISIBLE_DEVICES=$GPU python $B/harness/act_tactile_train_launcher.py --dataset-dir $DS --ckpt-dir $OUT/acttac_s$SEED \
       --chunk-size 30 --backbone resnet18 --epochs 6000 --batch-size 32 --num-workers 8 --robot-key $RK --seed $SEED) \
       > $OUT/acttac_s$SEED.log 2>&1
  fi
  echo "[queue] $KIND seed=$SEED done $(date -u +%T)"
done
echo QUEUE_DONE
