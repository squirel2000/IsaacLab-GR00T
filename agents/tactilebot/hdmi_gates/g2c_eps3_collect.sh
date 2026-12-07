#!/bin/bash
# 11-16: G2c v2 (user: depth + slip gates, eps 3e-3). Aligned only, align tol 0.1 deg.
# Squeeze {100,60,40,20} x seeds 1-4; s1 q100/q20 copied from eps3_smoke.
cd "$(dirname "$0")/.."
COMMON="--arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--eps-velocity 3e-3 --g2c --g2c-states aligned --g2c-align-tol-deg 0.1 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for s in 1 2 3 4; do
  for q in 100 60 40 20; do
    f=var/hdmi_gates/g2c/eps3/g2b_rot0.0_dx0.0_nNone_s${s}_d0.05_q${q}_a0.1.npy
    [ -f "$f" ] && continue
    hdmi_gates/run_lab.sh g2b $G2C --seeds $s --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/eps3 > var/hdmi_gates/g2c/eps3_s${s}_q$q.log 2>&1
    [ -f "$f" ] || hdmi_gates/run_lab.sh g2b $G2C --seeds $s --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/eps3 > var/hdmi_gates/g2c/eps3_s${s}_q${q}_retry.log 2>&1
  done
done
echo QUEUE_DONE
