#!/bin/bash
# 11-18 G3 round 3: wait for the B collection (PID $1), then train on eps3_full + eps3_grid and rerun G3 with the
# fixed policy, seeds 1-3 x 10 episodes, policies alternating per seed (same inits as rounds 1-2).
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 60; done
export G3_TRAIN_DIR=$PWD/var/hdmi_gates/g2b/eps3_full G3_TRANSFER_DIR=$PWD/var/hdmi_gates/g2b/eps3_grid
for s in 1 2 3; do
  for p in tactile ft; do
    hdmi_gates/g3_run.sh $p $s 10 var/hdmi_gates/g3/round3 > var/hdmi_gates/g3/round3_${p}_s$s.log 2>&1
  done
done
echo QUEUE_DONE
