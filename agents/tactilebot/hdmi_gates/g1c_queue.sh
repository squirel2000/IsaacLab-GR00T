#!/bin/bash
# G1 rerun with the calibrated in-hand prior + proprioceptive gripper-centre correction (2026-11-09).
cd "$(dirname "$0")/.."
OUT=var/hdmi_gates/g1c
mkdir -p $OUT
for n in 0 1 2 3; do
  o=$OUT/blind_n$n
  [ -f "$o/results.json" ] && [ "$(python3 -c "import json;print(len(json.load(open('$o/results.json'))))")" = 15 ] && { echo "SKIP $o"; continue; }
  echo "START $o $(date +%T)"
  bash hdmi_gates/run_lab.sh blind --seeds 0 --eps-velocity 1e-3 --noise-mm $n --grasp-rot-deg -10 -5 0 5 10 --grasp-dx-mm -2 0 2 --out $o > $o.log 2>&1
  echo "END $o rc=$? tracebacks=$(grep -c Traceback $o.log)"
done
echo QUEUE_DONE
