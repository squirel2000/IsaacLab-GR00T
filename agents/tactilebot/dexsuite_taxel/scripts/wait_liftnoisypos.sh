#!/usr/bin/env bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel/var
while true; do
  grep -q MATRIX_DONE gates/liftnoisypos_matrix.log && { echo LIFTNOISYPOS_DONE; break; }
  pgrep -f "scripts/run_matrix.sh 0 LiftNoisyPos 3000" > /dev/null || { echo LIFTNOISYPOS_PROCESS_GONE; break; }
  grep -aq Traceback logs/train_LiftNoisyPos_R1_s1.log logs/train_LiftNoisyPos_R0_s1.log 2>/dev/null && { echo LIFTNOISYPOS_TRACEBACK; break; }
  last=$(ls -t logs/train_LiftNoisyPos_R1_s1.log logs/train_LiftNoisyPos_R0_s1.log logs/eval_LiftNoisyPos_R1_s1.log logs/eval_LiftNoisyPos_R0_s1.log 2>/dev/null | head -1)
  [ -n "$last" ] && [ $(( $(date +%s) - $(stat -c %Y "$last") )) -gt 1800 ] && { echo "LIFTNOISYPOS_STALL $last"; break; }
  sleep 120
done
tail -3 gates/liftnoisypos_matrix.log | cut -c1-200
