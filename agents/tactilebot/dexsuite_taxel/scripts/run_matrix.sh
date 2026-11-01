#!/usr/bin/env bash
# usage: run_matrix.sh <gpu> <task> <iters|full> <arm:seed> [<arm:seed> ...]
# Trains and then evaluates each (arm, seed) sequentially on one GPU. Aborts on the first failure. Skips finished evaluations.
set -euo pipefail
GPU=${1:?gpu}; TASK=${2:?task}; ITERS=${3:?iters}; shift 3
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
D=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel
cd /home/asus/Gits/IsaacLab-GR00T
EVAL_DIR=${EVAL_DIR:-$D/var/eval}                                  # gates use a separate directory
mkdir -p $EVAL_DIR $D/var/logs
for JOB in "$@"; do
  ARM=${JOB%%:*}; SEED=${JOB##*:}
  OUT=$EVAL_DIR/${TASK}_${ARM}_s${SEED}.json
  [ -f "$OUT" ] && { echo "[matrix] skip $JOB (done)"; continue; }
  echo "[matrix] $TASK $ARM seed=$SEED train start $(date +%T)"
  EXTRA=(); [ "$ITERS" != full ] && EXTRA=(--max_iterations "$ITERS")
  CUDA_VISIBLE_DEVICES=$GPU OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/train_taxel.py --task $TASK --arm $ARM --seed $SEED --headless "${EXTRA[@]}" > $D/var/logs/train_${TASK}_${ARM}_s${SEED}.log 2>&1
  RUN=$(ls -d $D/var/runs/dexsuite_kuka_allegro/*_${TASK}_${ARM}_s${SEED} | sort | tail -1)
  CK=$(ls $RUN/model_*.pt | sort -V | tail -1)       # not 'ls -t | head -1': head closes the pipe early and pipefail+set -e then aborted the script silently
  echo "[matrix] eval $CK"
  CUDA_VISIBLE_DEVICES=$GPU OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/eval_policy.py --task $TASK --arm $ARM --ckpt $CK --train_seed $SEED --out $OUT --headless > $D/var/logs/eval_${TASK}_${ARM}_s${SEED}.log 2>&1
  echo "[matrix] $TASK $ARM seed=$SEED done $(date +%T): $(python3 -c "import json;print(json.load(open('$OUT'))['success_rate'])")"
done
echo MATRIX_DONE
