#!/usr/bin/env bash
# evaluate the finished R1 s1 15000-it checkpoint (final ADR difficulty, 2048 envs), then train + evaluate R0 s1 via run_matrix.sh
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
RUN=$(ls -d $D/var/runs/dexsuite_kuka_allegro/*_Reorient_R1_s1 | sort | tail -1)
CK=$(ls $RUN/model_*.pt | sort -V | tail -1)
mkdir -p $D/var/eval
bash $D/scripts/run_logged.sh $PWD/$D/var/logs/eval_Reorient_R1_s1.log 1800 $D/eval_policy.py --task Reorient --arm R1 --ckpt $PWD/$CK --train_seed 1 --out $PWD/$D/var/eval/Reorient_R1_s1.json --headless
echo "[matrix] R1 s1 eval done $(date +%T): $CK" >> $D/var/matrix_full_R1R0.log
bash $D/scripts/run_matrix.sh 0 Reorient full R1:1 R0:1 >> $D/var/matrix_full_R1R0.log 2>&1
