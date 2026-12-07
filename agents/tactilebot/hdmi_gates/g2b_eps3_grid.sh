#!/bin/bash
# 11-18 B (G3 round 2): eps 3e-3 kept (C: eps3_full models transfer to 1.5e-3 with state3 1.00 / dir 8-11 deg, and
# tactile does not beat ft at any eps in the G3 readout, so 1.5e-3 buys nothing and 3e-3 keeps the 24 eps3_full
# grasps). New grasps add the missing offset magnitudes 0.5-3 mm at random directions, 2 probes per state.
# Seeds 8-15 (eps3_full used 0-7), rot 0/-5/+5 interleaved so a partial set stays balanced. ~30 min/grasp.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 3e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 2 --g2b-radii 0.5 1 1.5 2 2.5 3 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
OUT=var/hdmi_gates/g2b/eps3_grid
run() {
  f=$OUT/g2b_rot$1.0_dx0.0_nNone_s$2_d0.05.npy
  [ -f "$f" ] && return
  hdmi_gates/run_lab.sh g2b --seeds $2 --grasp-rot-deg $1 --grasp-depth-mm 0.05 $COMMON --out $OUT > ${OUT}_r$1_s$2.log 2>&1
  [ -f "$f" ] || hdmi_gates/run_lab.sh g2b --seeds $2 --grasp-rot-deg $1 --grasp-depth-mm 0.05 $COMMON --out $OUT > ${OUT}_r$1_s$2_retry.log 2>&1
}
for s in 8 9 10 11 12 13 14 15; do run 0 $s; run -5 $s; run 5 $s; done
echo QUEUE_DONE
