#!/usr/bin/env bash
# one process per arm (see ledger)
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
: > $D/var/smoke_all.log
for a in R0 R1 R2 R3 R4 R1b; do
  bash $D/scripts/run_logged.sh $PWD/$D/var/smoke_$a.log 600 $D/scripts/smoke_arms.py --headless --num_envs 64 --arm $a
  grep -a "^ARM\|SMOKE_OK\|Error:\|exit=" $D/var/smoke_$a.log >> $D/var/smoke_all.log
done
echo ALLDONE >> $D/var/smoke_all.log
