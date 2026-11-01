#!/usr/bin/env bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel/var
while true; do
  grep -q MATRIX_DONE gates/lift_probe_matrix.log && { echo LIFT_PROBE_DONE; break; }
  pgrep -f "scripts/run_matrix.sh 0 Lift 3000" > /dev/null || { echo LIFT_PROCESS_GONE; break; }
  grep -aq Traceback logs/train_Lift_R0_s1.log 2>/dev/null && { echo LIFT_TRACEBACK; break; }
  last=$(ls -t logs/train_Lift_R0_s1.log logs/eval_Lift_R0_s1.log 2>/dev/null | head -1)
  [ -n "$last" ] && [ $(( $(date +%s) - $(stat -c %Y "$last") )) -gt 1800 ] && { echo "LIFT_STALL $last"; break; }
  sleep 120
done
tail -3 gates/lift_probe_matrix.log | cut -c1-200
