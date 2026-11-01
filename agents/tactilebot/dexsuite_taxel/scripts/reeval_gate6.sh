#!/usr/bin/env bash
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
for a in R1 R0; do
  CK=$(ls -t $D/var/runs/dexsuite_kuka_allegro/*Reorient_${a}_s1/model_2999.pt | head -1)
  bash $D/scripts/run_logged.sh $PWD/$D/var/gates/reeval_$a.log 900 $D/eval_policy.py --task Reorient --arm $a --ckpt $PWD/$CK --num_envs 2048 --train_seed 1 --out $PWD/$D/var/gates/eval6b/Reorient_${a}_s1.json --headless
done
echo REEVAL_DONE > $D/var/gates/reeval_done.txt
