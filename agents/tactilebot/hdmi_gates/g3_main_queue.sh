#!/bin/bash
# 11-17: G3 main comparison at eps 3e-3, models trained on eps3_full. tactile vs ft, 3 seeds x 10 episodes each,
# alternating policies per seed so partial results stay balanced. ~10 min/episode.
cd "$(dirname "$0")/.."
export G3_TRAIN_DIR=$PWD/var/hdmi_gates/g2b/eps3_full
for s in 1 2 3; do
  for p in tactile ft; do
    hdmi_gates/g3_run.sh $p $s 10 var/hdmi_gates/g3/main > var/hdmi_gates/g3/main_${p}_s$s.log 2>&1
  done
done
echo QUEUE_DONE
