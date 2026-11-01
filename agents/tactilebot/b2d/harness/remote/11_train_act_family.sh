#!/usr/bin/env bash
# Pegasus: OFFICIAL ACT and ACT-Tactile training, all official defaults (6000 epochs, batch 32, lr 1e-5, chunk 30,
# hidden 512, kl 10), sequential on one GPU. ABORTS the whole chain if any run fails. Never deletes anything:
# checkpoints are downloaded, verified and removed by the operator afterwards.
# usage: 11_train_act_family.sh <gpu> <seed1> [<seed2> ...]   (runs ACT then ACT-Tactile for each seed)
set -euo pipefail
GPU=${1:?gpu}; shift
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH MPLBACKEND=Agg PYTHONPATH=$B/harness/shims:$B/Bench2Dex
source $B/venv_b2d_gr00t/bin/activate
DS=$B/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization
RK=multi_ur5_rh56dfx_with_flange
OUT=$B/act_runs; mkdir -p $OUT
nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader
for SEED in "$@"; do
  echo "[queue] ACT seed=$SEED start $(date -u +%T)"
  (cd $B/Bench2Dex/policy/ACT && CUDA_VISIBLE_DEVICES=$GPU python imitate_episodes.py --task 06_fruit_bowl_loading --policy_class ACT \
     --kl_weight 10 --chunk_size 30 --hidden_dim 512 --batch_size 32 --dim_feedforward 3200 --num_epochs 6000 --lr 1e-5 \
     --state_dim 24 --use_active_dof --robot_key $RK --step_delay 0.12 --seed $SEED --dataset_dir $DS --ckpt_dir $OUT/act_s$SEED) \
     > $OUT/act_s$SEED.log 2>&1
  echo "[queue] ACT seed=$SEED done $(date -u +%T)"
  echo "[queue] ACT-Tactile seed=$SEED start $(date -u +%T)"
  (cd $B/Bench2Dex && CUDA_VISIBLE_DEVICES=$GPU python $B/harness/act_tactile_train_launcher.py --dataset-dir $DS --ckpt-dir $OUT/acttac_s$SEED \
     --chunk-size 30 --backbone resnet18 --epochs 6000 --batch-size 32 --num-workers 8 --robot-key $RK --seed $SEED) \
     > $OUT/acttac_s$SEED.log 2>&1
  echo "[queue] ACT-Tactile seed=$SEED done $(date -u +%T)"
done
echo QUEUE_DONE
