#!/usr/bin/env bash
# exits when the full-length R1/R0 matrix finishes, dies, or a training log stalls for 30 min
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel/var
while true; do
  grep -q MATRIX_DONE matrix_full_R1R0.log && { echo "MATRIX_FULL_DONE"; break; }
  pgrep -f "scripts/run_matrix.sh 0 Reorient full" > /dev/null || { echo "MATRIX_PROCESS_GONE"; break; }
  if grep -aq "Traceback" logs/train_Reorient_R1_s1.log logs/train_Reorient_R0_s1.log 2>/dev/null; then echo "TRAIN_TRACEBACK"; break; fi
  last=$(ls -t logs/train_Reorient_R1_s1.log logs/train_Reorient_R0_s1.log logs/eval_Reorient_R1_s1.log logs/eval_Reorient_R0_s1.log 2>/dev/null | head -1)
  [ -n "$last" ] && [ $(( $(date +%s) - $(stat -c %Y "$last") )) -gt 1800 ] && { echo "STALL $last"; break; }
  sleep 120
done
tail -3 matrix_full_R1R0.log | cut -c1-160
