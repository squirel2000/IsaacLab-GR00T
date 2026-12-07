#!/bin/bash
# G2 rim presses: 15 grasps (rot -10..10 x dx -2/0/2), 8 dirs x 3 offsets each, one Isaac process.
cd "$(dirname "$0")/.."
OUT=var/hdmi_gates/g2/press
mkdir -p $OUT
for r in -10 -5 0 5 10; do for d in -2 0 2; do
  o=$OUT/r${r}_d${d}
  [ -f "$o/results.json" ] && { echo "SKIP $o"; continue; }
  echo "START $o $(date +%T)"
  bash hdmi_gates/run_lab.sh press --seeds 0 --eps-velocity 1e-3 --grasp-rot-deg $r --grasp-dx-mm $d --out $o > $o.log 2>&1
  echo "END $o rc=$? tracebacks=$(grep -c Traceback $o.log)"
done; done
echo QUEUE_DONE
