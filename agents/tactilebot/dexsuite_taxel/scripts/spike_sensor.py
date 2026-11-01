"""Spike: (a) print Allegro fingertip link frames/collision shapes; (b) verify the official TacmapSensor works as a scene sensor
in the Dexsuite env with many envs and the multi-asset object. Run headless in env_dexsuite."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, "/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex")
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=64)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import torch                                                                    # noqa: E402
from pxr import Usd, UsdGeom                                                         # noqa: E402
import omni.usd                                                                 # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                     # noqa: E402
import isaaclab_tasks                                                           # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                        # noqa: E402

cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=args.num_envs)
print("STAGE env creating", flush=True)
env = ManagerBasedRLEnv(cfg)
print("STAGE env created", flush=True)
env.reset()
print("STAGE env reset", flush=True)
robot = env.scene["robot"]
print("BODY_NAMES", robot.body_names, flush=True)
stage = omni.usd.get_context().get_stage()
for link in ("index_link_3", "middle_link_3", "ring_link_3", "thumb_link_3"):
    path = f"/World/envs/env_0/Robot/ee_link/{link}"
    prim = stage.GetPrimAtPath(path)
    print("LINK", link, "valid", prim.IsValid(), flush=True)
    for p in Usd.PrimRange(prim, Usd.TraverseInstanceProxies()):
        if p.GetTypeName() in ("Cube", "Sphere", "Capsule", "Cylinder"):
            attrs = {a.GetName(): a.Get() for a in p.GetAttributes() if a.GetName() in ("radius", "height", "size", "axis")}
            xf = UsdGeom.Xformable(p)
            tm = xf.ComputeLocalToWorldTransform(0.0)
            print("  PRIM", p.GetTypeName(), str(p.GetPath()).split("/")[-1], attrs, "xformOps", [(o.GetOpName(), o.Get()) for o in xf.GetOrderedXformOps()], flush=True)
        if p.GetTypeName() in ("Mesh", "Cube", "Sphere", "Capsule", "Cylinder"):
            bbox = UsdGeom.Imageable(p).ComputeLocalBound(0.0, "default").ComputeAlignedBox()
            print("  SHAPE", str(p.GetPath()).split("/")[-1], p.GetTypeName(), "min", tuple(round(x, 4) for x in bbox.GetMin()),
                  "max", tuple(round(x, 4) for x in bbox.GetMax()), flush=True)
body_idx = robot.body_names.index("index_link_3")
print("INDEX_LINK3_POS_B", (robot.data.body_link_pos_w[0, body_idx] - robot.data.root_link_pos_w[0]).tolist())
print("INDEX_LINK3_QUAT_W", robot.data.body_link_quat_w[0, body_idx].tolist())
import os; sys.stdout.flush(); os._exit(0)
