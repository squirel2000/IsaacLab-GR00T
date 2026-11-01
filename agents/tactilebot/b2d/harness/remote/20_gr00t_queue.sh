#!/usr/bin/env bash
# Pegasus: sequential GR00T training queue on one GPU. usage: 20_gr00t_queue.sh <gpu> <task_num> <variant:seed> [<variant:seed> ...]
# Waits until the GPU holds < 5 GB; aborts the chain on the first failure; never deletes anything.
set -uo pipefail
GPU=${1:?gpu}; TASKN=${2:?task}; shift 2
B=/data/VLA/tingying/b2d
until [ "$(nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader,nounits | tr -d ' ')" -lt 5000 ]; do echo "[gr00t-queue] GPU $GPU busy ($(date -u +%T)), waiting"; sleep 300; done
for JOB in "$@"; do
  V=${JOB%%:*}; S=${JOB##*:}
  echo "[gr00t-queue] $V seed=$S start $(date -u +%m-%dT%T)"
  bash $B/remote/19_train_gr00t_task.sh $V $GPU $TASKN $S > $B/runs/gr00t_t${TASKN}_${V}_s${S}.log 2>&1 || { echo "[gr00t-queue] $V seed=$S FAILED $(date -u +%T)"; exit 1; }
  echo "[gr00t-queue] $V seed=$S done $(date -u +%m-%dT%T)"
done
echo GR00T_QUEUE_DONE
