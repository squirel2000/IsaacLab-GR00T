#!/usr/bin/env bash
# Local: fetch the official GR00T N1.5 (non-tactile) baseline checkpoint of Bench2Dex task 34 (UR5 + RH5DG2).
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness
LOG=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/var/act/fetch_gr00t34.log
HF_HUB_DISABLE_XET=1 /home/asus/miniforge3/envs/env_b2d/bin/python b2d_fetch.py --what ckpt --task 34_fridge_wine_interhand_pour \
  --embodiment multi_ur5_rh5dg2_with_flange --workers 3 --min-free-gb 50 \
  --dest /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/policy_ckpt > "$LOG" 2>&1
echo "exit=$?" >> "$LOG"
