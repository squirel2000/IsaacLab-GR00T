#!/bin/bash
# 11-16: re-collect G2b -5 deg seed 0 with a slowed free-space placement (the plug turned 3.7 deg in hand
# between probes in fix2) and the per-placement in-hand trace. Waits for PID $1; one Isaac at a time.
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 20; done
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
hdmi_gates/run_lab.sh g2b --seeds 0 --grasp-rot-deg -5 --grasp-depth-mm 0.05 $COMMON --g2b-placement-dilation 0.25 \
  --out var/hdmi_gates/g2b/full_fix3 > var/hdmi_gates/g2b/full_fix3_m5.log 2>&1
echo QUEUE_DONE
