#!/bin/bash
# 11-16: diagnose grip_loosen_failed (sweep1 q40/q20) with the loosen log. Waits for PID $1.
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 20; done
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
hdmi_gates/run_lab.sh g2b --g2c --seeds 0 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45 \
  --g2c-squeeze-n 40 $COMMON --out var/hdmi_gates/g2c/loosen_test > var/hdmi_gates/g2c/loosen_test.log 2>&1
echo QUEUE_DONE
