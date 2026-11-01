"""Smoke: every arm builds, steps, and exposes the expected proprio.contact dimension x history length."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=64)
ap.add_argument("--arm", required=True)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402

register.register_all()
HIST = 5                                                                         # observation history length
EXPECT = {"R0": 0, "R1": 12 * HIST, "R2": 208 * HIST, "R3": 624 * HIST, "R4": 20 * HIST, "R1b": 12 * HIST}
for arm, dim in [(args.arm, EXPECT[args.arm])]:
    cfg = parse_env_cfg(register.env_id("Reorient", arm), device="cuda:0", num_envs=args.num_envs)
    env = gym.make(register.env_id("Reorient", arm), cfg=cfg).unwrapped
    obs, _ = env.reset()
    act = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    for _ in range(5):
        obs, *_ = env.step(act)
    term = env.observation_manager.active_terms["proprio"]
    dims = dict(zip(term, env.observation_manager.group_obs_term_dim["proprio"]))
    got = dims.get("contact", (0,))[-1] if "contact" in dims else 0
    ok = bool(torch.isfinite(obs["proprio"]).all())
    print(f"ARM {arm} expected={dim} got={got} finite={ok}", flush=True)
    assert got == dim and ok, (arm, dims)
print("SMOKE_OK", flush=True)
import os; sys.stdout.flush(); os._exit(0)                                    # a 2nd env in one process hangs; one arm per process
