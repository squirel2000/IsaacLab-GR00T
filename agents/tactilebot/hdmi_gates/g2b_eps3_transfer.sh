#!/bin/bash
# 11-17: G3 runs at eps 3e-3 (eps 1e-3 wedges even when aligned). Transfer check: 4 G2b grasps at eps 3e-3,
# evaluated with models trained on full_v2 (eps 1e-3). Same probe protocol as full_v2.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 3e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
for s in 0 1 2 3; do
  hdmi_gates/run_lab.sh g2b --seeds $s --grasp-rot-deg 0 --grasp-depth-mm 0.05 $COMMON --out var/hdmi_gates/g2b/eps3_transfer > var/hdmi_gates/g2b/eps3_transfer_s$s.log 2>&1
done
echo QUEUE_DONE
