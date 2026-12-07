#!/bin/bash
# 11-16: eps 1e-3 -> almost always wedges (1/15 bottomed); eps 1e-2 -> always bottoms (q20 slides 2.1 mm in hand).
# eps 3e-3 also always bottoms (q20 slides 1.3 mm); try eps 2e-3 at q100 / q20.
cd "$(dirname "$0")/.."
COMMON="--arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--eps-velocity 2e-3 --g2c --g2c-states aligned --g2c-align-tol-deg 0.1 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for q in 100 20; do
  hdmi_gates/run_lab.sh g2b $G2C --seeds 1 --g2c-squeeze-n $q $COMMON --out var/hdmi_gates/g2c/eps2_smoke > var/hdmi_gates/g2c/eps2_smoke_s1_q$q.log 2>&1
done
echo QUEUE_DONE
