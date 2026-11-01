#!/usr/bin/env bash
# usage: spike_baseline.sh <num_envs> <iterations> <out_log>
set -euo pipefail
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
R=/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/IsaacLab
cd $R
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E scripts/reinforcement_learning/rsl_rl/train.py \
  --task Isaac-Dexsuite-Kuka-Allegro-Reorient-v0 --headless --num_envs "$1" --max_iterations "$2" --seed 1 > "$3" 2>&1
