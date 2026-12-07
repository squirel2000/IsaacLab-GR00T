#!/bin/bash
# Seed 1: S0 then accepted S1(a), squeeze x grasp angle; failed conditions do not stop the queue.
cd "$(dirname "$0")/.." || exit 1
COMMON="--eps-velocity 1e-3 --arm-stiffness 1.25e6 --arm-damping 2500 --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2"
SKILL="--skill --grasp-depth-mm 0.05 --g2c-stop-n 40 --g2c-cap-n 45"
mkdir -p var/hdmi_gates/skill
for stage in s0 s1a; do
  oracle=none
  if [ "$stage" = s1a ]; then oracle=tilt; fi
  for q in 40 60 100; do
    for r in 0 -5 5; do
      # Wait rather than compete with an independently launched HDMI job.
      while ps -ef | grep "[h]dmi_lab.py" > /dev/null; do sleep 30; done
      out="var/hdmi_gates/skill/grid_${stage}/q${q}_r${r}"
      mkdir -p "$out"
      echo "QUEUE_START stage=$stage squeeze=$q rot=$r seed=1 out=$out"
      hdmi_gates/run_lab.sh g2b $SKILL --skill-oracle "$oracle" --seeds 1 --grasp-rot-deg "$r" --g2c-squeeze-n "$q" $COMMON --out "$out" > "var/hdmi_gates/skill/grid_${stage}_s1_r${r}_q${q}.log" 2>&1
      code=$?
      printf '%s\t%s\t%s\t%s\t%s\n' "$stage" "$q" "$r" "$code" "$out" >> var/hdmi_gates/skill/grid_queue.tsv
      echo "QUEUE_END stage=$stage squeeze=$q rot=$r exit=$code results=$out/results.json"
    done
  done
done
echo QUEUE_DONE
