"""Minimal Isaac Lab camera render test: does RTX camera rendering work headless on this GPU (H100: no RT cores)?
Spawns a ground plane, light and a cube, renders N frames with an RGB camera, saves a PNG and prints image statistics."""
import argparse, sys
from isaaclab.app import AppLauncher
ap = argparse.ArgumentParser(); ap.add_argument("--out", default="render_test.png"); ap.add_argument("--frames", type=int, default=20)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
args.enable_cameras = True; args.headless = True
app = AppLauncher(args).app

import numpy as np, torch, time
import isaaclab.sim as sim_utils
from isaaclab.sensors import Camera, CameraCfg
sim = sim_utils.SimulationContext(sim_utils.SimulationCfg(dt=0.01, device="cuda:0"))
sim_utils.GroundPlaneCfg().func("/World/ground", sim_utils.GroundPlaneCfg())
sim_utils.DomeLightCfg(intensity=2500.0, color=(0.9, 0.9, 0.9)).func("/World/Light", sim_utils.DomeLightCfg(intensity=2500.0, color=(0.9, 0.9, 0.9)))
sim_utils.CuboidCfg(size=(0.3, 0.3, 0.3), visual_material=sim_utils.PreviewSurfaceCfg(diffuse_color=(0.8, 0.1, 0.1))).func(
    "/World/Cube", sim_utils.CuboidCfg(size=(0.3, 0.3, 0.3), visual_material=sim_utils.PreviewSurfaceCfg(diffuse_color=(0.8, 0.1, 0.1))), translation=(0.0, 0.0, 0.15))
cam = Camera(CameraCfg(prim_path="/World/Camera", update_period=0, height=480, width=640, data_types=["rgb"],
    spawn=sim_utils.PinholeCameraCfg(focal_length=24.0, focus_distance=400.0, horizontal_aperture=20.955, clipping_range=(0.1, 1.0e5))))
sim.reset()
cam.set_world_poses_from_view(torch.tensor([[1.2, 1.2, 0.8]], device="cuda:0"), torch.tensor([[0.0, 0.0, 0.15]], device="cuda:0"))
t0 = time.time()
for i in range(args.frames):
    sim.step(); cam.update(0.01)
dt = time.time() - t0
rgb = cam.data.output["rgb"][0, ..., :3].cpu().numpy().astype(np.uint8)
import cv2; cv2.imwrite(args.out, rgb[..., ::-1])
red = ((rgb[..., 0] > 150) & (rgb[..., 1] < 80)).mean()
print(f"RENDER_RESULT shape={rgb.shape} mean={rgb.mean():.1f} std={rgb.std():.1f} red_fraction={red:.4f} fps={args.frames/dt:.1f} gpu={torch.cuda.get_device_name(0)}", flush=True)
app.close()
