#!/bin/bash
# G2 shallow-press smoke: 1 grasp (0 deg, 0 mm) x 24 presses at two press depths past the rim top.
cd "$(dirname "$0")/.."
for d in 0.3 0.0; do
  o=var/hdmi_gates/g2s/smoke_d$d
  mkdir -p var/hdmi_gates/g2s
  echo "START $o $(date +%T)"
  bash hdmi_gates/run_lab.sh press --seeds 0 --eps-velocity 1e-3 --grasp-rot-deg 0 --grasp-dx-mm 0 --press-depth-mm $d --out $o > $o.log 2>&1
  echo "END $o rc=$? tracebacks=$(grep -c Traceback $o.log)"
done
echo QUEUE_DONE
