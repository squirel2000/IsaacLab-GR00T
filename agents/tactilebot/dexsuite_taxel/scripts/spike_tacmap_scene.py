"""Spike: the official TacmapSensor as a scene sensor of the Dexsuite env with many envs and the multi-asset object."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=256)
ap.add_argument("--steps", type=int, default=100)
ap.add_argument("--no_sensors", action="store_true")
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import time                                                                      # noqa: E402
import torch                                                                     # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                      # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import env_cfg as ec                                         # noqa: E402

cfg = ec.load_cfg()
env_cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=args.num_envs)
for f in ([] if args.no_sensors else cfg["fingers"]):
    setattr(env_cfg.scene, ec.sensor_name(f), ec.taxel_sensor_cfg(f, cfg))
env = ManagerBasedRLEnv(env_cfg)
env.reset()
for f in ([] if args.no_sensors else cfg["fingers"]):
    sn = env.scene.sensors[ec.sensor_name(f)]
    print("DEBUG", f, type(sn).__name__, "init", sn.is_initialized, "has_output", hasattr(sn._data, "output"), "data_type", type(sn._data).__name__, flush=True)
act = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
t0 = time.time()
nonzero = 0.0
for _ in range(args.steps):
    env.step(act)
    for f in ([] if args.no_sensors else cfg["fingers"]):
        d = env.scene.sensors[ec.sensor_name(f)].data.output["distance_along_normal_m"]
        assert d.shape == (env.num_envs, 64, 1), d.shape
        assert torch.isfinite(d).all()
        nonzero += float((d > 1e-6).float().mean())
dt = time.time() - t0
print(f"SPIKE_OK envs={args.num_envs} steps={args.steps} sps={args.steps * args.num_envs / dt:.0f} mean_nonzero={nonzero / (4 * args.steps):.4f} sensors={not args.no_sensors}")
app.close()
