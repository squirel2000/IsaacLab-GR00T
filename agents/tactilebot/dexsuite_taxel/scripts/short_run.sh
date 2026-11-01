#!/usr/bin/env bash
# usage: short_run.sh <arm> <num_envs> <iters> <episodes>  -- train a few iterations then evaluate, smoke only
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
A=$1
bash $D/scripts/run_logged.sh $PWD/$D/var/short_train_$A.log 900 $D/train_taxel.py --task Reorient --arm $A --seed 1 --num_envs $2 --max_iterations $3 --headless
CK=$(ls -t $D/var/runs/dexsuite_kuka_allegro/*Reorient_${A}_s1/model_*.pt 2>/dev/null | head -1)
echo "CKPT=$CK" >> $D/var/short_train_$A.log
[ -n "$CK" ] && bash $D/scripts/run_logged.sh $PWD/$D/var/short_eval_$A.log 900 $D/eval_policy.py --task Reorient --arm $A --ckpt $PWD/$CK --num_envs $2 --episodes $4 --train_seed 1 --out $PWD/$D/var/eval_smoke/${A}_s1.json --headless
echo SHORT_DONE > $D/var/short_done_$A.txt
