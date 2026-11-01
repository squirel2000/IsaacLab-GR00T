"""Gate 3: per-fingertip resultant force of the taxel model (R1b) vs the official ContactSensor (R1), in the same env."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=256)
ap.add_argument("--steps", type=int, default=2000)
ap.add_argument("--ckpt", default=None, help="policy checkpoint driving the env (contact-rich rollouts); random actions otherwise")
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "var/gates/r1b_vs_r1.json"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import numpy as np                                                               # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab.utils.math import quat_apply_inverse                               # noqa: E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import register, taxel_obs                                   # noqa: E402

register.register_all()
tid = register.env_id("Reorient", "R1b")
cfg = parse_env_cfg(tid, device="cuda:0", num_envs=args.num_envs)
genv = gym.make(tid, cfg=cfg)
env = genv.unwrapped
policy = None
if args.ckpt:
    from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper
    from isaaclab_tasks.utils.parse_cfg import load_cfg_from_registry
    from rsl_rl.runners import OnPolicyRunner
    acfg = load_cfg_from_registry(tid, "rsl_rl_cfg_entry_point")
    wrapped = RslRlVecEnvWrapper(genv, clip_actions=acfg.clip_actions)
    runner = OnPolicyRunner(wrapped, acfg.to_dict(), log_dir=None, device="cuda:0")
    runner.load(args.ckpt)
    policy = runner.get_inference_policy(device=env.device)
    obs = wrapped.get_observations()
else:
    env.reset()
names = ["index_link_3", "middle_link_3", "ring_link_3", "thumb_link_3"]
official, taxel = [], []
act_dim = env.action_manager.total_action_dim
for t in range(args.steps):
    if policy is not None:
        with torch.inference_mode():
            obs, *_ = wrapped.step(policy(obs))
    else:
        env.step(torch.randn(env.num_envs, act_dim, device=env.device) * 0.5)
    robot = env.scene["robot"]
    f_off = torch.stack([env.scene.sensors[f"{n}_object_s"].data.force_matrix_w.view(env.num_envs, 3) for n in names], dim=1)
    f_off = quat_apply_inverse(robot.data.root_link_quat_w.unsqueeze(1).expand(-1, 4, -1), f_off)
    f_tax = taxel_obs.taxel_forces_b(env).sum(dim=2)
    official.append(f_off.cpu().numpy()); taxel.append(f_tax.cpu().numpy())
o = np.concatenate(official).reshape(-1, 4, 3); x = np.concatenate(taxel).reshape(-1, 4, 3)
res = {"criteria": "per finger, both active and |F_official| <= 20 N (inside the sensor range): pearson>=0.99, median ratio in [0.95,1.05]; coverage(taxel active | official active)>=0.5"}
Path(args.out).parent.mkdir(parents=True, exist_ok=True)
np.savez_compressed(Path(args.out).with_suffix('.npz'), official=o[::7], taxel=x[::7])
ok_all = True
for fi, n in enumerate(names):
    on, xn = np.linalg.norm(o[:, fi], axis=1), np.linalg.norm(x[:, fi], axis=1)
    off_act, tax_act = on > 1e-3, xn > 1e-3
    both = off_act & tax_act
    cov = float(both.sum() / max(1, off_act.sum()))
    inr = both & (on <= 20.0)
    if inr.sum() > 10:
        pear = float(np.corrcoef(on[inr], xn[inr])[0, 1]); ratio = float(np.median(xn[inr] / on[inr]))
    else:
        pear, ratio = None, None
    ok = bool(pear is not None and pear >= 0.99 and 0.95 <= ratio <= 1.05 and cov >= 0.5)
    ok_all &= ok
    res[n] = {"official_active": int(off_act.sum()), "both_active": int(both.sum()), "in_range_samples": int(inr.sum()), "coverage": cov, "pearson_norm": pear,
              "median_ratio": ratio, "pass": ok}
res["pass"] = bool(ok_all)
Path(args.out).write_text(json.dumps(res, indent=2) + "\n")
print("GATE3", json.dumps(res), flush=True)
import os; sys.stdout.flush(); os._exit(0)
