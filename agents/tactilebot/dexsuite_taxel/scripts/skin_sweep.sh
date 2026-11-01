#!/usr/bin/env bash
# skin_h sweep for the press test: usage skin_sweep.sh   (index + thumb, skin_h in 0.5/3.0 mm; the 1.5 mm default is the main run)
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
for sk in 0.0005 0.003; do
  for f in index thumb; do
    TAXEL_SKIN_H=$sk bash $D/scripts/run_logged.sh $PWD/$D/var/press_sweep_${sk}_$f.log 300 $D/press_test.py --finger $f --headless --out $PWD/$D/var/press_sweep_$sk
  done
done
echo SWEEP_DONE > $D/var/press_sweep_done.txt
