#!/bin/bash
# 11-16: redo the two G2c q40 runs that died in TacEx init (s2 attachment timeout, s3 marker hull).
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--g2c --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for s in 2 3; do
  hdmi_gates/run_lab.sh g2b $G2C --seeds $s --g2c-squeeze-n 40 $COMMON --out var/hdmi_gates/g2c/collect > var/hdmi_gates/g2c/collect_s${s}_q40_redo.log 2>&1
done
echo QUEUE_DONE
