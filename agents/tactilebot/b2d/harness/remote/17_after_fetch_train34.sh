#!/usr/bin/env bash
# waits for the task-34 data download, then runs the ACT / ACT-Tactile queue on task 34 (GPU 1)
B=/data/VLA/tingying/b2d
until grep -q "PEGASUS_TASK34_DONE files=100 bad=\[\]" $B/runs/fetch34.log 2>/dev/null; do
  grep -q "Traceback\|only .* GB free" $B/runs/fetch34.log 2>/dev/null && { echo "fetch failed"; exit 1; }
  sleep 60
done
bash $B/remote/16_train_queue_task.sh 1 34_fridge_wine_interhand_pour multi_ur5_rh5dg2_with_flange 38 act:42 acttac:42 act:43 acttac:43
