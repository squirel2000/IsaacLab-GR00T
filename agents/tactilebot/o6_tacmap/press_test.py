"""Press test (windowed Isaac Lab): a kinematic plate penetrates an O6 fingertip pad by known depths; record the TacMap.

Run (4090, windowed):  DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES /home/asus/miniforge3/envs/env_b2d/bin/python \
    agents/tactilebot/o6_tacmap/press_test.py --side right --finger index
"""
import argparse
import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--side", default="right", choices=["right", "left"])
ap.add_argument("--finger", default="index", choices=["thumb", "index", "middle", "ring", "little"])
ap.add_argument("--deltas-mm", type=float, nargs="+", default=[-2.0, 0.0, 1.0, 2.0, 3.0, 4.5, 6.0, 10.0, 15.0, 20.0])
ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "var/press"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
simulation_app = AppLauncher(args).app                       # windowed unless --headless is passed

import numpy as np                                           # noqa: E402
import torch                                                 # noqa: E402
import isaaclab.sim as sim_utils                             # noqa: E402
from isaaclab.actuators import ImplicitActuatorCfg           # noqa: E402
from isaaclab.assets import Articulation, ArticulationCfg, RigidObject, RigidObjectCfg   # noqa: E402

from o6_tacmap import naming                                 # noqa: E402
from o6_tacmap import o6_tacmap_adapter as adapter           # noqa: E402
from o6_tacmap.paths import ASSETS_DIR, O6_URDF_DIR          # noqa: E402

ROBOT_PATH = "/World/Objects/GlobalRobot"
PLATE_PATH = "/World/Objects/Plate"
PLATE_T = 0.01


def quat_from_z_to(n):
    """Quaternion (w, x, y, z) rotating +z onto unit vector n."""
    z = np.array([0.0, 0.0, 1.0]); n = n / np.linalg.norm(n)
    axis = np.cross(z, n); s = np.linalg.norm(axis); c = float(z @ n)
    if s < 1e-9:
        return np.array([1.0, 0, 0, 0]) if c > 0 else np.array([0.0, 1.0, 0, 0])
    axis /= s; ang = np.arctan2(s, c)
    return np.concatenate([[np.cos(ang / 2)], axis * np.sin(ang / 2)])


def quat_mul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1*w2 - x1*x2 - y1*y2 - z1*z2, w1*x2 + x1*w2 + y1*z2 - z1*y2,
                     w1*y2 - x1*z2 + y1*w2 + z1*x2, w1*z2 + x1*y2 - y1*x2 + z1*w2])


def rotate(q, v):
    w, x, y, z = q
    R = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                  [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                  [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    return R @ v


def main():
    cfg = naming.load_config()
    group = "thumb" if args.finger == "thumb" else "four"
    stem = naming.group_stem(args.side, group)
    points_link = np.load(ASSETS_DIR / f"{stem}_point.npy").reshape(-1, 3) / 1000.0       # mm -> m, link frame
    normals_in = np.load(ASSETS_DIR / f"{stem}_normal.npy").reshape(-1, 3)
    n_out = -normals_in.mean(axis=0); n_out /= np.linalg.norm(n_out)                       # official normals face inward
    s_all = points_link @ n_out
    ref = float(s_all.max())                                                               # outermost pad point along n_out
    centroid = points_link.mean(axis=0)
    tangential = centroid - (centroid @ n_out) * n_out

    key = adapter.register_o6(cfg, sides=[args.side])
    site = naming.site_name(args.side, args.finger)
    link = naming.link_name(args.side, args.finger, cfg)

    sim = sim_utils.SimulationContext(sim_utils.SimulationCfg(dt=1.0 / 120.0, device="cuda:0"))
    sim_utils.GroundPlaneCfg().func("/World/ground", sim_utils.GroundPlaneCfg())
    sim_utils.DomeLightCfg(intensity=2000.0).func("/World/Light", sim_utils.DomeLightCfg(intensity=2000.0))
    urdf = O6_URDF_DIR / args.side / f"linkerhand_o6_{args.side}.urdf"
    hand = Articulation(ArticulationCfg(
        prim_path=ROBOT_PATH,
        spawn=sim_utils.UrdfFileCfg(
            asset_path=str(urdf), fix_base=True, make_instanceable=False,
            joint_drive=sim_utils.UrdfConverterCfg.JointDriveCfg(
                gains=sim_utils.UrdfConverterCfg.JointDriveCfg.PDGainsCfg(stiffness=50.0, damping=1.0))),
        init_state=ArticulationCfg.InitialStateCfg(pos=(0.0, 0.0, 0.3)),
        actuators={"all": ImplicitActuatorCfg(joint_names_expr=[".*"], stiffness=50.0, damping=1.0)}))
    plate = RigidObject(RigidObjectCfg(
        prim_path=PLATE_PATH,
        spawn=sim_utils.CuboidCfg(size=(0.2, 0.2, PLATE_T),
                                  rigid_props=sim_utils.RigidBodyPropertiesCfg(kinematic_enabled=True),
                                  collision_props=sim_utils.CollisionPropertiesCfg(collision_enabled=False),
                                  visual_material=sim_utils.PreviewSurfaceCfg(diffuse_color=(0.2, 0.5, 0.9))),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(0.0, 0.0, 1.0))))
    from collector.tacmap_rig import TacMapRig                    # official, after the registry injection
    rig = TacMapRig(robot_key=key, object_prim_paths={"plate": PLATE_PATH}, robot_prim_path=ROBOT_PATH,
                    resolution_step=1, max_distance=cfg["max_distance_m"], sensor_map_dir=str(ASSETS_DIR))
    sim.reset()                                                   # sensors initialise on the PLAY event
    rig.initialize_after_reset(hand)

    body_idx = hand.body_names.index(link)
    dt = sim.get_physics_dt()
    q_align = quat_from_z_to(n_out)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    depth, tacmap, mask, results = [], [], [], []
    for delta_mm in args.deltas_mm:
        delta = delta_mm / 1000.0
        hand.write_data_to_sim(); sim.step(); hand.update(dt)
        pos = hand.data.body_pos_w[0, body_idx].cpu().numpy().astype(np.float64)
        quat = hand.data.body_quat_w[0, body_idx].cpu().numpy().astype(np.float64)       # (w, x, y, z)
        # plate inner face is `delta` inside the outermost pad point; the plate body extends outward
        center_link = tangential + n_out * (ref - delta + PLATE_T / 2.0)
        center_w = pos + rotate(quat, center_link)
        quat_w = quat_mul(quat, q_align)
        pose = torch.tensor([[*center_w, *quat_w]], dtype=torch.float32, device=sim.device)
        plate.write_root_pose_to_sim(pose); plate.update(dt)
        for _ in range(3):
            sim.step(); hand.update(dt); plate.update(dt)
        payload = rig.capture(dt)
        depth.append(payload["distance_along_normal_m"][site]); tacmap.append(payload["tacmap"][site])
        mask.append(payload["contact_mask"][site])
        print(f"delta={delta_mm:5.1f} mm  peak={float(depth[-1].max())*1000:7.3f} mm  nonzero={float((depth[-1] > 1e-6).mean()):.4f}", flush=True)
    np.savez_compressed(out / f"payloads_{args.side}_{args.finger}.npz", deltas_m=np.asarray(args.deltas_mm) / 1000.0,
                        depth_m=np.stack(depth), tacmap=np.stack(tacmap), contact_mask=np.stack(mask),
                        site=site, robot_key=key, max_distance_m=cfg["max_distance_m"])
    (out / f"scene_{args.side}_{args.finger}.json").write_text(json.dumps(
        {"site": site, "link": link, "pad_ref_outer_m": ref, "n_out_link": n_out.tolist()}, indent=2))
    rig.close(); adapter.unregister_o6(key)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                       # simulation_app.close() hangs after the results are saved; exit directly


if __name__ == "__main__":
    main()
