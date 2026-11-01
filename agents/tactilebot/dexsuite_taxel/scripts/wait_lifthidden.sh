#!/usr/bin/env bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel/var
while true; do
  grep -q MATRIX_DONE gates/lifthidden_matrix.log && { echo LIFTHIDDEN_DONE; break; }
  pgrep -f "scripts/run_matrix.sh 0 LiftHidden 3000" > /dev/null || { echo LIFTHIDDEN_PROCESS_GONE; break; }
  grep -aq Traceback logs/train_LiftHidden_R1_s1.log logs/train_LiftHidden_R0_s1.log 2>/dev/null && { echo LIFTHIDDEN_TRACEBACK; break; }
  last=$(ls -t logs/train_LiftHidden_R1_s1.log logs/train_LiftHidden_R0_s1.log logs/eval_LiftHidden_R1_s1.log logs/eval_LiftHidden_R0_s1.log 2>/dev/null | head -1)
  [ -n "$last" ] && [ $(( $(date +%s) - $(stat -c %Y "$last") )) -gt 1800 ] && { echo "LIFTHIDDEN_STALL $last"; break; }
  sleep 120
done
tail -3 gates/lifthidden_matrix.log | cut -c1-200
