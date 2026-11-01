#!/usr/bin/env bash
# Pegasus GPU1: after the control s43 run finishes, train the control s44 run (third seed of the non-tactile arm) on the same GPU.
# User approved the third seed on 2026-10-26. The GPU must hold < 5 GB before the run starts.
B=/data/VLA/tingying/b2d
until grep -q PEGASUS_GR00T_DONE $B/runs/gr00t_t34_control_s43.log 2>/dev/null; do sleep 60; done
until [ "$(nvidia-smi -i 1 --query-gpu=memory.used --format=csv,noheader,nounits | tr -d ' ')" -lt 5000 ]; do sleep 60; done
bash $B/remote/19_train_gr00t_task.sh control 1 34 44 > $B/runs/gr00t_t34_control_s44.log 2>&1
