#!/usr/bin/env bash
# usage: run_logged.sh <log> <timeout_s> <python script> [args...]   -- runs a script in env_dexsuite headless, writes exit=<code> to the log
LOG=$1; TMO=$2; shift 2
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
cd /home/asus/Gits/IsaacLab-GR00T
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y timeout "$TMO" "$E" -u "$@" > "$LOG" 2>&1
echo "exit=$?" >> "$LOG"
