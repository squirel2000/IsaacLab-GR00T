"""Train one (task, arm, seed) with RSL-RL. Ported from IsaacLab scripts/reinforcement_learning/rsl_rl/train.py without hydra,
so that our gym ids can be registered after the app launch."""
import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--task", required=True, choices=["Reorient", "Lift", "LiftBlind", "LiftNoisyPos", "LiftHidden"])
ap.add_argument("--arm", required=True, choices=["R0", "R1", "R2", "R3", "R4", "R1b"])
ap.add_argument("--seed", type=int, required=True)
ap.add_argument("--num_envs", type=int, default=None)
ap.add_argument("--max_iterations", type=int, default=None)
ap.add_argument("--log_root", default=str(Path(__file__).resolve().parent / "var/runs"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
from rsl_rl.runners import OnPolicyRunner                                        # noqa: E402

from isaaclab.utils.dict import print_dict                                       # noqa: E402,F401
from isaaclab.utils.io import dump_yaml                                          # noqa: E402
from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper                                # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import load_cfg_from_registry                # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402

torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True


def main():
    register.register_all()
    task_id = register.env_id(args.task, args.arm)
    env_cfg = load_cfg_from_registry(task_id, "env_cfg_entry_point")
    agent_cfg = load_cfg_from_registry(task_id, "rsl_rl_cfg_entry_point")
    env_cfg.scene.num_envs = args.num_envs or env_cfg.scene.num_envs
    env_cfg.sim.device = args.device or env_cfg.sim.device
    env_cfg.seed = args.seed
    agent_cfg.seed = args.seed
    agent_cfg.device = env_cfg.sim.device
    if args.max_iterations is not None:
        agent_cfg.max_iterations = args.max_iterations
    agent_cfg.run_name = f"{args.task}_{args.arm}_s{args.seed}"
    log_dir = os.path.join(args.log_root, agent_cfg.experiment_name, datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + "_" + agent_cfg.run_name)
    env_cfg.log_dir = log_dir
    env = gym.make(task_id, cfg=env_cfg)
    env = RslRlVecEnvWrapper(env, clip_actions=agent_cfg.clip_actions)
    runner = OnPolicyRunner(env, agent_cfg.to_dict(), log_dir=log_dir, device=agent_cfg.device)
    dump_yaml(os.path.join(log_dir, "params", "env.yaml"), env_cfg)
    dump_yaml(os.path.join(log_dir, "params", "agent.yaml"), agent_cfg)
    t0 = time.time()
    runner.learn(num_learning_iterations=agent_cfg.max_iterations, init_at_random_ep_len=True)
    print(f"TRAIN_DONE {task_id} seed={args.seed} log_dir={log_dir} seconds={time.time() - t0:.0f}", flush=True)
    env.close()


if __name__ == "__main__":
    main()
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                                       # avoid a hang in simulation_app.close()
