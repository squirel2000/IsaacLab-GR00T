#!/bin/bash
# 11-18 round 2 (user: A+C, then B).
# C smoke: eps 1.5e-3 aligned pushes -- 1e-3 wedges, 2e-3 always bottoms; does the middle bottom yet keep shear?
# A: G3 seed 1 with the policy fix (no repeat upright, 0.7 gain, backoff), eps 3e-3 models; same seed as round 1.
cd "$(dirname "$0")/.."
COMMON="--arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--eps-velocity 1.5e-3 --g2c --g2c-states aligned --g2c-align-tol-deg 0.1 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for q in 100 20; do
  hdmi_gates/run_lab.sh g2b $G2C --seeds 1 --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/eps15_smoke > var/hdmi_gates/g2c/eps15_smoke_s1_q$q.log 2>&1
done
echo C_SMOKE_DONE
export G3_TRAIN_DIR=$PWD/var/hdmi_gates/g2b/eps3_full
for p in tactile ft; do
  hdmi_gates/g3_run.sh $p 1 10 var/hdmi_gates/g3/fixA > var/hdmi_gates/g3/fixA_${p}_s1.log 2>&1
done
echo QUEUE_DONE
