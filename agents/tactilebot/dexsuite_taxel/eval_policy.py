"""Evaluate a trained policy: fraction of episodes ending in success (official Dexsuite criterion), fixed seed, no learning.

Success: at the last step before an episode terminates or times out, position_error < 0.05 (and orientation_error < 0.5
for Reorient), read from the command manager's metrics (they are reset together with the env)."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--task", required=True, choices=["Reorient", "Lift", "LiftBlind", "LiftNoisyPos", "LiftHidden"])
ap.add_argument("--arm", required=True, choices=["R0", "R1", "R2", "R3", "R4", "R1b"])
ap.add_argument("--ckpt", required=True)
ap.add_argument("--seed", type=int, default=100)
ap.add_argument("--num_envs", type=int, default=2048)
ap.add_argument("--episodes", type=int, default=None, help="first episodes to score, one per env (default: num_envs)")
ap.add_argument("--train_seed", type=int, required=True)
ap.add_argument("--out", required=True)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
from rsl_rl.runners import OnPolicyRunner                                        # noqa: E402

from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper                                # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import load_cfg_from_registry                # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402


def main():
    register.register_all()
    tid = register.env_id(args.task, args.arm)
    env_cfg = load_cfg_from_registry(tid, "env_cfg_entry_point")
    agent_cfg = load_cfg_from_registry(tid, "rsl_rl_cfg_entry_point")
    env_cfg.scene.num_envs = args.num_envs
    env_cfg.seed = args.seed
    adr = env_cfg.curriculum.adr.params                      # like the official *_PLAY cfgs: evaluate at the final ADR difficulty (gravity, noise)
    adr["init_difficulty"] = adr["max_difficulty"]
    env_cfg.sim.device = args.device or env_cfg.sim.device
    agent_cfg.device = env_cfg.sim.device
    env = gym.make(tid, cfg=env_cfg)
    base = env.unwrapped
    env = RslRlVecEnvWrapper(env, clip_actions=agent_cfg.clip_actions)
    runner = OnPolicyRunner(env, agent_cfg.to_dict(), log_dir=None, device=agent_cfg.device)
    runner.load(args.ckpt)
    policy = runner.get_inference_policy(device=base.device)
    obs = env.get_observations()
    cmd = base.command_manager.get_term("object_pose")
    reorient = args.task == "Reorient"            # Lift and LiftBlind are position-only

    def success_now() -> torch.Tensor:
        ok = cmd.metrics["position_error"] < 0.05
        if reorient:
            ok &= cmd.metrics["orientation_error"] < 0.5
        return ok

    n_target = args.episodes or base.num_envs
    assert n_target <= base.num_envs, "score at most one (the first) episode per env: later episodes of early-terminated envs are biased to failures"
    finished = succeeded = 0
    lengths = []
    ep_len = torch.zeros(base.num_envs, device=base.device)
    first_done = torch.zeros(base.num_envs, dtype=torch.bool, device=base.device)
    with torch.inference_mode():
        while finished < n_target:
            actions = policy(obs)
            ok_before = success_now()                                              # metrics of the state the action is taken in
            obs, _, dones, _ = env.step(actions)
            ep_len += 1
            new = dones.bool() & ~first_done
            if new.any():
                finished += int(new.sum())
                succeeded += int((ok_before & new).sum())
                lengths += ep_len[new].tolist()
            first_done |= dones.bool()
            ep_len[dones.bool()] = 0
    res = {"task": args.task, "arm": args.arm, "seed": args.train_seed, "eval_seed": args.seed, "ckpt": args.ckpt,
           "episodes": finished, "adr_init_difficulty": adr["init_difficulty"], "success_rate": succeeded / finished, "mean_len": float(sum(lengths) / len(lengths))}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, indent=2) + "\n")
    print("EVAL_DONE", json.dumps(res), flush=True)
    env.close()


if __name__ == "__main__":
    main()
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)
