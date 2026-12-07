#!/bin/bash
# 11-16: G2c-0b. The indentation threshold does not set the grip (~100 N/pad at 0.01-0.05 mm) and the
# 25 N stop ended every push 1.4-3.6 mm into the 9.9 mm hole. Squeeze servo levels x push stop 40 N.
# Runs after the G2b fix2 re-collection (PID passed as $1); one Isaac process at a time.
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 20; done
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
G2C="--g2c --seeds 0 --grasp-rot-deg 0 --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
O=var/hdmi_gates/g2c
hdmi_gates/run_lab.sh g2b $G2C $COMMON --out $O/sweep1 > $O/sweep1_q100.log 2>&1
for q in 40 20; do
  hdmi_gates/run_lab.sh g2b $G2C --g2c-squeeze-n $q $COMMON --out $O/sweep1 > $O/sweep1_q$q.log 2>&1
done
echo QUEUE_DONE
