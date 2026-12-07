#!/bin/bash
# 11-18 C: eps 1.5e-3 aligned pushes bottom (9.37/9.45 mm) like 2e-3/3e-3, and axial-push marker shear is the same
# across eps (~0.125 marker units/N), so the friction effect must show in the lateral near-hole probes. Collect the
# eps3_transfer grasp set (rot 0 s0-s3) at 1.5e-3 and compare tactile vs ft offset/direction with eps3_full models.
# Waits for the round-2 queue (PID $1) so only one Isaac runs.
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 30; done
COMMON="--eps-velocity 1.5e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
for s in 0 1 2 3; do
  hdmi_gates/run_lab.sh g2b --seeds $s --grasp-rot-deg 0 --grasp-depth-mm 0.05 $COMMON --out var/hdmi_gates/g2b/eps15_transfer > var/hdmi_gates/g2b/eps15_transfer_s$s.log 2>&1
done
echo QUEUE_DONE
