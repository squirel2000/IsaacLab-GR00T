#!/usr/bin/env bash
# Pegasus: short, real-data benchmark of the OFFICIAL ACT and ACT-Tactile trainers (speed + peak GPU memory).
# usage: 10_act_bench.sh <gpu> <epochs>
set -uo pipefail
GPU=${1:?gpu}; EP=${2:-40}
B=/data/VLA/tingying/b2d
export PATH=/home/gallop/.local/bin:$PATH
source $B/venv_b2d_gr00t/bin/activate
DS=$B/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization
OUT=$B/act_bench; mkdir -p $OUT
RK=multi_ur5_rh56dfx_with_flange
export MPLBACKEND=Agg PYTHONPATH=$B/harness/shims:$B/Bench2Dex
# patch 0004 (ACT-Tactile syntax fix) – apply once on the Pegasus clone
if grep -q "num_queries=args.chunk_size$" $B/Bench2Dex/policy/ACT-Tactile/act/detr/models/detr_vae.py; then
  (cd $B/Bench2Dex && git apply --check $B/patches/0004-act-tactile-syntax-fix.patch && git apply $B/patches/0004-act-tactile-syntax-fix.patch && echo "patch 0004 applied")
fi
peak() { # sample GPU memory every 2 s while pid $1 lives
  local m=0; while kill -0 $1 2>/dev/null; do v=$(nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader,nounits | tr -d ' '); [ "$v" -gt "$m" ] && m=$v; sleep 2; done; echo $m; }
run() { # name, command...
  local name=$1; shift; local t0=$(date +%s)
  "$@" > $OUT/$name.log 2>&1 & local pid=$!
  local pk=$(peak $pid); wait $pid; local rc=$?
  echo "RESULT $name rc=$rc seconds=$(( $(date +%s) - t0 )) peak_gpu_mib=$pk epochs=$EP"
}
cd $B/Bench2Dex/policy/ACT
CUDA_VISIBLE_DEVICES=$GPU run act python imitate_episodes.py --task 06_fruit_bowl_loading --policy_class ACT --kl_weight 10 --chunk_size 30 --hidden_dim 512 --batch_size 32 --dim_feedforward 3200 --num_epochs $EP --lr 1e-5 --state_dim 24 --use_active_dof --robot_key $RK --step_delay 0.12 --seed 0 --dataset_dir $DS --ckpt_dir $OUT/act_ckpt
cd $B/Bench2Dex
CUDA_VISIBLE_DEVICES=$GPU run act_tactile python $B/harness/act_tactile_train_launcher.py --dataset-dir $DS --ckpt-dir $OUT/acttac_ckpt --chunk-size 30 --backbone resnet18 --epochs $EP --batch-size 32 --num-workers 8 --robot-key $RK --seed 0
echo BENCH_DONE
