#!/bin/bash
# 11-16: G2c collection. sweep2 showed squeeze <= 40 N gives in-hand tilt (~0.4 deg) at entry -> jam at 7.2-7.7 mm
# with gc travel 8.5-9.3 mm (proprio reads "bottomed") and 0.2-0.5 mm residual slip. Squeeze {100,60,40,20} x seeds 1-3.
# One Isaac process at a time.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--g2c --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for s in 1 2 3; do
  for q in 100 60 40 20; do
    hdmi_gates/run_lab.sh g2b $G2C --seeds $s --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/collect > var/hdmi_gates/g2c/collect_s${s}_q$q.log 2>&1
  done
done
echo QUEUE_DONE
