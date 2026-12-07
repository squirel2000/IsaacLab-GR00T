#!/bin/bash
# 11-16: re-collect the G2b grasps that had dither caps / invalid placements (near-cap stall fix), then the
# G2c-0 grip sweep smoke. One Isaac process at a time; windowed via run_lab.sh.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
O=var/hdmi_gates/g2b
hdmi_gates/run_lab.sh g2b --seeds 0,1,5,6 --grasp-rot-deg -5 --grasp-depth-mm 0.05 $COMMON --out $O/full_fix > $O/full_fix_m5.log 2>&1
hdmi_gates/run_lab.sh g2b --seeds 6 --grasp-rot-deg 0 --grasp-depth-mm 0.05 $COMMON --out $O/full_fix > $O/full_fix_0.log 2>&1
hdmi_gates/run_lab.sh g2b --seeds 5,7 --grasp-rot-deg 5 --grasp-depth-mm 0.05 $COMMON --out $O/full_fix > $O/full_fix_p5.log 2>&1
hdmi_gates/run_lab.sh g2b --g2c --seeds 0 --grasp-rot-deg 0 --grasp-depth-mm 0.05 0.02 0.01 $COMMON --out var/hdmi_gates/g2c/sweep0 > var/hdmi_gates/g2c_sweep0.log 2>&1
echo QUEUE_DONE
