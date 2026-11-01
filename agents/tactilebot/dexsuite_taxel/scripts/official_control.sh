#!/usr/bin/env bash
# B1 baseline control: the UNMODIFIED official IsaacLab rsl_rl train.py on Isaac-Dexsuite-Kuka-Allegro-Reorient-v0, same seed and
# settings as our R1 run, logging under var/official_ctrl (cwd) so the IsaacLab tree stays clean. usage: official_control.sh <iters>
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel/var/official_ctrl
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
R=/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/IsaacLab
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $R/scripts/reinforcement_learning/rsl_rl/train.py \
  --task Isaac-Dexsuite-Kuka-Allegro-Reorient-v0 --headless --num_envs 4096 --max_iterations "$1" --seed 1 > official_ctrl_train.log 2>&1
echo "exit=$?" >> official_ctrl_train.log
