#!/bin/bash
# A1b for insert_hole only: vision_only first; once its checkpoint exists, run univtac then tactile
# in a second sweep (staggered so process_data / SIM_TASK_CONFIGS.json are never written concurrently).
cd "$(dirname "$0")"
PY="conda run -n env_gr00t --no-capture-output python"
CK=../../../engines/sim/UniVTAC/policy/ACT/act_ckpt/act-insert_hole/clean51-50/tb_vision_only_head/policy_last.ckpt
$PY sweep.py configs/a1b.yaml --only task=insert_hole variant=vision_only > ../var/logs/a1b_ih_vision_only.log 2>&1 &
A=$!
until [ -f "$CK" ] || ! kill -0 $A 2>/dev/null; do sleep 15; done
sleep 20
($PY sweep.py configs/a1b.yaml --only task=insert_hole variant=univtac > ../var/logs/a1b_ih_univtac.log 2>&1; \
 $PY sweep.py configs/a1b.yaml --only task=insert_hole variant=tactile > ../var/logs/a1b_ih_tactile.log 2>&1) &
B=$!
wait $A; RA=$?
wait $B; RB=$?
echo "vision_only rc=$RA ; univtac+tactile rc=$RB"
