#!/bin/bash
# 11-16: G2b -5 deg seed 0 with raise-before-reorient placement (fix4), then G2c sweep2: squeeze 40/20 N
# (loosen up to 1.5 mm), stop 40 N, jam 20 N. One Isaac process at a time.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
hdmi_gates/run_lab.sh g2b --seeds 0 --grasp-rot-deg -5 --grasp-depth-mm 0.05 $COMMON --out var/hdmi_gates/g2b/full_fix4 > var/hdmi_gates/g2b/full_fix4_m5.log 2>&1
G2C="--g2c --seeds 0 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for q in 40 20; do
  hdmi_gates/run_lab.sh g2b $G2C --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/sweep2 > var/hdmi_gates/g2c/sweep2_q$q.log 2>&1
done
echo QUEUE_DONE
