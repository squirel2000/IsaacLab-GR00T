#!/bin/bash
# 11-17: transfer full_v2 (eps 1e-3) -> eps 3e-3 failed (state3 .81, offset MAE .83 mm). Recollect the full_v2 grasp set at
# eps 3e-3 for G3: rot 0 s4-s7, rot +-5 s0-s7 (rot 0 s0-s3 hardlinked from eps3_transfer). One retry per grasp.
cd "$(dirname "$0")/.."
COMMON="--eps-velocity 3e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
run() {
  f=var/hdmi_gates/g2b/eps3_full/g2b_rot$1.0_dx0.0_nNone_s$2_d0.05.npy
  [ -f "$f" ] && return
  hdmi_gates/run_lab.sh g2b --seeds $2 --grasp-rot-deg $1 --grasp-depth-mm 0.05 $COMMON --out var/hdmi_gates/g2b/eps3_full > var/hdmi_gates/g2b/eps3_full_r$1_s$2.log 2>&1
  [ -f "$f" ] || hdmi_gates/run_lab.sh g2b --seeds $2 --grasp-rot-deg $1 --grasp-depth-mm 0.05 $COMMON --out var/hdmi_gates/g2b/eps3_full > var/hdmi_gates/g2b/eps3_full_r$1_s$2_retry.log 2>&1
}
for s in 4 5 6 7; do run 0 $s; done
for s in 0 1 2 3 4 5 6 7; do run -5 $s; run 5 $s; done
echo QUEUE_DONE
