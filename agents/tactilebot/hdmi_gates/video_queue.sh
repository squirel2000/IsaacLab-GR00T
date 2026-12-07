#!/bin/bash
# Two dashboard-video recordings (after the G2 queue): G1 blind push at 0 mm, G2 presses in 4 directions.
cd "$(dirname "$0")/.."
OUT=var/hdmi_gates/videos
mkdir -p $OUT
echo "START blind $(date +%T)"
bash hdmi_gates/run_lab.sh blind --seeds 0 --eps-velocity 1e-3 --noise-mm 0 --grasp-rot-deg 0 --grasp-dx-mm 0 --video-every 2 --out $OUT/rec_blind > $OUT/rec_blind.log 2>&1
echo "END blind rc=$? tracebacks=$(grep -c Traceback $OUT/rec_blind.log)"
echo "START press $(date +%T)"
bash hdmi_gates/run_lab.sh press --seeds 0 --eps-velocity 1e-3 --grasp-rot-deg 0 --grasp-dx-mm 0 --press-dirs 4 --press-offsets-mm 2.5 --video-every 2 --out $OUT/rec_press > $OUT/rec_press.log 2>&1
echo "END press rc=$? tracebacks=$(grep -c Traceback $OUT/rec_press.log)"
echo QUEUE_DONE
