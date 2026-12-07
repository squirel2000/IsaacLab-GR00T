#!/bin/bash
# S0 then S1(a); one Isaac process at a time. Usage: bash skill_s0s1_queue.sh PID
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 60; done
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
SKILL="--skill --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
for stage in s0 s1a; do
  oracle=none
  if [ "$stage" = s1a ]; then oracle=tilt; fi
  mkdir -p "var/hdmi_gates/skill/$stage"
  for s in 1 2 3 4; do
    for r in 0; do
      for q in 40; do
        hdmi_gates/run_lab.sh g2b $SKILL --skill-oracle "$oracle" --seeds "$s" --grasp-rot-deg "$r" --g2c-squeeze-n "$q" $COMMON --out "var/hdmi_gates/skill/$stage" > "var/hdmi_gates/skill/${stage}_s${s}_r${r}_q${q}.log" 2>&1
      done
    done
  done
done
echo QUEUE_DONE
