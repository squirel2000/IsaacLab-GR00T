"""Spike: which side of each Allegro link_3 is the pad? Flex the distal joints and report the tip displacement in the link_3 frame."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import torch                                                                     # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                      # noqa: E402
from isaaclab.utils.math import quat_apply_inverse                               # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=2)
env = ManagerBasedRLEnv(cfg)
env.reset()
robot = env.scene["robot"]
print("JOINT_NAMES", robot.joint_names, flush=True)
zero = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
for _ in range(30):
    env.step(zero)
base_q = robot.data.joint_pos.clone()
tip_names = [n for n in robot.body_names if n.endswith("_tip")]
print("TIP_BODIES", tip_names, flush=True)
for finger in ("index", "middle", "ring", "thumb"):
    link = f"{finger}_link_3"
    bi = robot.body_names.index(link)
    p0 = robot.data.body_link_pos_w[0, bi].clone(); q0 = robot.data.body_link_quat_w[0, bi].clone()
    tip_i = robot.body_names.index(f"{finger}_biotac_tip")
    t0 = robot.data.body_link_pos_w[0, tip_i].clone()
    q = base_q.clone()
    for jn in ((f"{finger}_joint_2", f"{finger}_joint_3") if finger == "thumb" else (f"{finger}_joint_1", f"{finger}_joint_2", f"{finger}_joint_3")):
        ji = robot.joint_names.index(jn)
        lo, hi = robot.data.soft_joint_pos_limits[0, ji]
        q[:, ji] = lo + 0.6 * (hi - lo)
    print(f"TIPPOS {finger} tip_in_link3_frame = {[round(float(x), 4) for x in quat_apply_inverse(q0, t0 - p0)]}", flush=True)
    robot.write_joint_state_to_sim(q, torch.zeros_like(q))
    robot.set_joint_position_target(q)
    robot.write_data_to_sim()
    for _ in range(10):
        env.sim.step(render=False)
        env.scene.update(env.physics_dt)
    t1 = robot.data.body_link_pos_w[0, tip_i].clone()
    d_l0 = quat_apply_inverse(q0, t1 - t0)
    print(f"PADFLEX {finger} tip_displacement_in_link3_frame_at_q0 = {[round(float(x), 4) for x in d_l0]}", flush=True)
    robot.write_joint_state_to_sim(base_q, torch.zeros_like(base_q))
    robot.set_joint_position_target(base_q); robot.write_data_to_sim()
    for _ in range(10):
        env.sim.step(render=False)
        env.scene.update(env.physics_dt)
sys.stdout.flush(); os._exit(0)
