"""Press test (headless Isaac Lab, env_dexsuite): a kinematic plate approaches an Allegro fingertip at known gaps; record the
sensor's depth map. Run: python press_test.py --finger index --headless"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--finger", default="index", choices=["index", "middle", "ring", "thumb"])
ap.add_argument("--plate_dir", default="mean", choices=["mean", "pad"], help="mean: along the mean normal (the finger axis for the wrapped layout, presses the apex); pad: along the pad direction (presses the cylinder taxels)")
ap.add_argument("--gaps-mm", type=float, nargs="+", default=[5.0, 2.0, 1.5, 1.0, 0.5, 0.0, -0.5])
ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "var/press"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import numpy as np                                                               # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab.sim as sim_utils                                                 # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                      # noqa: E402
from isaaclab.assets import RigidObject, RigidObjectCfg                          # noqa: E402
from isaaclab.utils.math import quat_apply, quat_mul                             # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import env_cfg as ec                                         # noqa: E402
from dexsuite_taxel.paths import ASSETS                                          # noqa: E402

PLATE_T = 0.01


def quat_z_to(n):
    z = np.array([0.0, 0.0, 1.0]); n = n / np.linalg.norm(n)
    ax = np.cross(z, n); s = np.linalg.norm(ax); c = float(z @ n)
    if s < 1e-9:
        return np.array([1.0, 0, 0, 0]) if c > 0 else np.array([0.0, 1.0, 0, 0])
    ax /= s; ang = np.arctan2(s, c)
    return np.concatenate([[np.cos(ang / 2)], ax * np.sin(ang / 2)])


def main():
    cfg = ec.load_cfg()
    finger = args.finger
    lay = np.load(ASSETS / "taxel_layout.npz")
    pts = lay[f"{finger}_points"].reshape(-1, 3)                                  # link frame, m
    nrm_out = lay[f"{finger}_normals_out"].reshape(-1, 3)
    if args.plate_dir == "pad":
        sh = cfg["shape"].get(finger, cfg["shape"]["default"])
        n_pl = np.asarray(sh["pad_dir"], dtype=np.float64)
    else:
        n_pl = nrm_out.mean(axis=0)
    n_pl = n_pl / np.linalg.norm(n_pl)                                            # plate normal (outward) in the link frame
    z_ref = float((pts @ n_pl).max())                                             # outermost shell point along the plate normal

    env_cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=1)
    setattr(env_cfg.scene, ec.sensor_name(finger), ec.taxel_sensor_cfg(finger, cfg))
    env_cfg.scene.plate = RigidObjectCfg(
        prim_path="{ENV_REGEX_NS}/Plate",
        spawn=sim_utils.CuboidCfg(size=(0.3, 0.3, PLATE_T), rigid_props=sim_utils.RigidBodyPropertiesCfg(kinematic_enabled=True),
                                  collision_props=sim_utils.CollisionPropertiesCfg(collision_enabled=False)),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(0.0, 0.0, 2.0)))
    # the sensor must ray cast against the plate instead of the multi-asset object
    sname = ec.sensor_name(finger)
    getattr(env_cfg.scene, sname).mesh_prim_paths = [type(getattr(env_cfg.scene, sname)).RaycastTargetCfg(
        prim_expr="{ENV_REGEX_NS}/Plate", track_mesh_transforms=True)]
    env = ManagerBasedRLEnv(env_cfg)
    env.reset()
    robot, plate, sensor = env.scene["robot"], env.scene["plate"], env.scene.sensors[sname]
    link = cfg["link_for"][finger]
    bi = robot.body_names.index(link)
    zero = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    q_align = torch.tensor(quat_z_to(n_pl), dtype=torch.float32, device=env.device).unsqueeze(0)
    out_depth, gaps = [], []
    for g_mm in args.gaps_mm:
        g = g_mm / 1000.0
        env.step(zero)
        pos = robot.data.body_link_pos_w[:, bi]; quat = robot.data.body_link_quat_w[:, bi]
        # plate inner face at (z_ref + g) along the plate normal; the plate body extends outward
        centre_l = torch.tensor(n_pl * (z_ref + g + PLATE_T / 2.0), dtype=torch.float32, device=env.device).unsqueeze(0)
        centre_w = pos + quat_apply(quat, centre_l)
        pose = torch.cat([centre_w, quat_mul(quat, q_align)], dim=-1)
        plate.write_root_pose_to_sim(pose)
        for _ in range(3):
            env.step(zero)
        d = sensor.data.output["distance_along_normal_m"].view(-1, 8, 8).cpu().numpy()[0]
        out_depth.append(d); gaps.append(g)
        print(f"gap={g_mm:5.2f} mm peak={d.max()*1000:7.3f} mm nonzero={float((d > 1e-6).mean()):.3f}", flush=True)
    outp = Path(args.out); outp.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(outp / (f"press_{finger}.npz" if args.plate_dir == "mean" else f"press_{finger}_pad.npz"), gaps_m=np.array(gaps), depth_m=np.stack(out_depth), skin_h=cfg["skin_h"],
                        plate_normal_link=n_pl, plate_z_ref=z_ref, pts_link=pts, nrm_in_link=-nrm_out,
                        max_dist=cfg["max_distance"])
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                                      # simulation_app.close() can hang after the results are saved


if __name__ == "__main__":
    main()
