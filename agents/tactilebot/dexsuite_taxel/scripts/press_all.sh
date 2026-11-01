#!/usr/bin/env bash
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
rm -f $D/var/press/press_*.npz
for f in index middle ring thumb; do
  bash $D/scripts/run_logged.sh $PWD/$D/var/press_$f.log 300 $D/press_test.py --finger $f --headless
  bash $D/scripts/run_logged.sh $PWD/$D/var/press_${f}_pad.log 300 $D/press_test.py --finger $f --headless --plate_dir pad
done
echo PRESS_DONE > $D/var/press_all_done.txt
