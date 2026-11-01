#!/usr/bin/env bash
# usage: gate_speed.sh <arm> <num_envs> <iters> <log>   -- throughput of an arm vs the R1 baseline (30 iterations)
set -euo pipefail
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
D=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel
cd /home/asus/Gits/IsaacLab-GR00T
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/train_taxel.py --task Reorient --arm "$1" --seed 1 --num_envs "$2" --max_iterations "$3" --headless > "$4" 2>&1
