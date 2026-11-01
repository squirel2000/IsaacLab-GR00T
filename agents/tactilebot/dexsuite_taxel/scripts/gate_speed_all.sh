#!/usr/bin/env bash
# 4096 envs, 30 iterations per arm; records steps/s (Computation line)
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
mkdir -p $D/var/gates
: > $D/var/gates/speed.txt
for a in R1 R2 R3 R4; do
  bash $D/scripts/gate_speed.sh $a 4096 30 $PWD/$D/var/gates/speed_$a.log
  echo "$a $(grep -a 'Computation' $D/var/gates/speed_$a.log | tail -1 | sed 's/\x1b\[[0-9;]*m//g')" >> $D/var/gates/speed.txt
done
echo SPEED_DONE >> $D/var/gates/speed.txt
