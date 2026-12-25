"""The work cell in Isaac Lab 3.1: both Marvin arms at an office desk, socket, plug in the gripper, three cameras. Newton + OVRTX.

G1 state: the plug is fixed to the gripper and has no contacts; contacts and grip come with the integration (G3).
"""
from contextlib import contextmanager
from types import SimpleNamespace

import isaaclab.sim as sim_utils
import numpy as np
import torch
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.app import launch_simulation
from isaaclab.assets import ArticulationCfg, AssetBaseCfg
from isaaclab.scene import InteractiveSceneCfg
from isaaclab.sensors import CameraCfg
from isaaclab.utils import configclass, instantiate
from isaaclab_newton.physics import MJWarpSolverCfg, NewtonCfg
from isaaclab_ov.renderers import OVRTXRendererCfg
from scipy.spatial.transform import Rotation

from hdmi_env.assets.build import build
from hdmi_env.assets.connector import housing, shell_length
from hdmi_env.config.load import load
from hdmi_env.env import linkage
from hdmi_env.env.arm import Arm
from hdmi_env.sensors.fingers import OUTWARD, Fingers
from hdmi_env.sensors.touch import Body
from hdmi_env.sensors.view import intrinsics

DT, SUBSTEPS = 0.002, 4
CAMERAS = ("head", "left_wrist", "right_wrist")
CHECK_BLOCKS = {"head": ((0.50, -0.24), 0.16), "wrist": ((0.45, 0.02), 0.04)}  # red cubes for testing the camera model: x, y and side
ENV = "{ENV_REGEX_NS}"


def _still(path, file, pos=(0, 0, 0), turn=0.0):
    """A model that only has a look."""
    rot = tuple(map(float, Rotation.from_euler("z", turn, degrees=True).as_quat()))
    return AssetBaseCfg(prim_path=path, spawn=sim_utils.UsdFileCfg(usd_path=str(file)), init_state=AssetBaseCfg.InitialStateCfg(pos=tuple(pos), rot=rot))


def _camera(path, size, hfov, pos, turn: Rotation, near):
    width = 20.955  # mm; only the ratio to the focal length matters
    lens = sim_utils.PinholeCameraCfg(focal_length=float(width / 2 / np.tan(np.radians(hfov) / 2)), horizontal_aperture=width,
                                      clipping_range=(near, 20.0))
    return CameraCfg(prim_path=path, renderer_cfg=OVRTXRendererCfg(), update_period=0.0, update_latest_camera_pose=True,
                     width=size[0], height=size[1], data_types=["rgb", "distance_to_image_plane"], spawn=lens,
                     offset=CameraCfg.OffsetCfg(pos=tuple(map(float, pos)), rot=tuple(map(float, turn.as_quat())), convention="ros"))


def scene_cfg(r: dict, cam: dict, files: dict, check_blocks: bool, overview: bool):
    side, other = r["side"], "right" if r["side"] == "left" else "left"
    joints = {f"tianji_{s}_joint{i + 1}": q for s, k in ((side, "start_joints"), (other, "parked_joints")) for i, q in enumerate(r[k])}
    joints |= linkage.joints(side, r["plug_half_thickness"]) | linkage.joints(other, 0.03)
    by_joint = lambda key: {f"tianji_.*_joint{i + 1}": float(v) for i, v in enumerate(r[key])}
    look_down = Rotation.from_euler("y", cam["head_tilt"], degrees=True) * Rotation.from_matrix([[0, 0, 1], [-1, 0, 0], [0, -1, 0]])
    tilt = Rotation.from_euler("x", cam["wrist_tilt"], degrees=True)
    size, (x, y), top, look = cam["size"], r["socket_xy"], r["table_top"], load("room")

    @configclass
    class Scene(InteractiveSceneCfg):
        class_type = "isaaclab.scene.interactive_scene:InteractiveScene"  # the inherited name is looked up next to this file
        sky = AssetBaseCfg(prim_path="/World/sky", spawn=sim_utils.DomeLightCfg(intensity=look["light"]["room"], texture_file=str(files["sky"])))
        ceiling = AssetBaseCfg(prim_path="/World/ceiling", spawn=sim_utils.DiskLightCfg(radius=0.35, intensity=look["light"]["ceiling"]),
                               init_state=AssetBaseCfg.InitialStateCfg(pos=(0.7, -0.5, 2.6)))
        room = _still(f"{ENV}/Room", files["room"])
        socket = _still(f"{ENV}/Socket", files["socket"], (x, y, top + r["socket_height"]))
        robot = ArticulationCfg(
            prim_path=f"{ENV}/Robot", spawn=sim_utils.UsdFileCfg(usd_path=str(files["robot"])),
            init_state=ArticulationCfg.InitialStateCfg(pos=(0, 0, r["base_height"]), joint_pos=joints),
            actuators={
                "arm": ImplicitActuatorCfg(joint_names_expr=["tianji_.*"], stiffness=by_joint("arm_stiffness"),
                                           damping=by_joint("arm_damping"), armature=r["arm_armature"]),
                "finger": ImplicitActuatorCfg(joint_names_expr=[".*finger_joint1"], stiffness=r["finger_stiffness"],
                                              damping=r["finger_damping"], joint_effort_limit=r["finger_force"]),
                "linkage": ImplicitActuatorCfg(joint_names_expr=[".*finger_joint2", ".*motor_joint", ".*link_joint."], stiffness=0.0, damping=0.0),
            })
        plug = _still(f"{ENV}/Robot/{side}_gripper_base/plug", files["plug"], (0, 0, r["plug_z"]))
        head = _camera(f"{ENV}/Head", size, cam["head_hfov"][cam["head_model"]], np.add(cam["head_position"], (0, 0, r["base_height"])),
                       look_down, 0.05)
        left_wrist = _camera(f"{ENV}/Robot/left_gripper_camera_optical_frame/cam", size, cam["wrist_hfov"], (0, 0, 0), tilt, 0.01)
        right_wrist = _camera(f"{ENV}/Robot/right_gripper_camera_optical_frame/cam", size, cam["wrist_hfov"], (0, 0, 0), tilt, 0.01)

    scene = Scene(num_envs=1, env_spacing=3.0)
    for name, (file, ox, oy, turn) in (look["objects"] | {"plant": (None, *look["plant"])}).items():
        setattr(scene, name, _still(f"{ENV}/{name}", files["objects"].get(name, files["plant"]), (ox, oy, top), turn))
    if check_blocks:
        red = sim_utils.PreviewSurfaceCfg(diffuse_color=(0.8, 0.03, 0.03), roughness=0.9)
        for name, ((bx, by), side_length) in CHECK_BLOCKS.items():
            setattr(scene, f"check_{name}", AssetBaseCfg(
                prim_path=f"{ENV}/check_{name}", spawn=sim_utils.CuboidCfg(size=(side_length,) * 3, visual_material=red),
                init_state=AssetBaseCfg.InitialStateCfg(pos=(bx, by, top + side_length / 2))))
    if overview:
        eye, at = np.array([-0.75, 1.35, 1.95]), np.array([0.55, 0.0, 0.85])
        z = (at - eye) / np.linalg.norm(at - eye)
        right = np.cross(z, (0, 0, 1)) / np.linalg.norm(np.cross(z, (0, 0, 1)))
        scene.overview = _camera(f"{ENV}/Overview", (1280, 720), 60.0, eye, Rotation.from_matrix(np.stack((right, np.cross(z, right), z), 1)), 0.05)
    return scene


class Cell:
    def __init__(self, sim, scene, r, c, cam, files):
        self.sim, self.scene, self.r, self.c, self.cam = sim, scene, r, c, cam
        self.robot = scene["robot"]
        self.arm = Arm(files["robot"], r["side"])
        names = self.robot.joint_names
        self.arm_ids = [names.index(n) for n in self.arm.names]
        self.names = names
        self.held = [i for i, n in enumerate(names) if n.startswith("tianji_")]
        self.target = self.robot.data.default_joint_pos.torch.clone()
        self.k = {n: intrinsics(cam["head_hfov"][cam["head_model"]] if n == "head" else cam["wrist_hfov"], cam["size"]) for n in CAMERAS}
        self.fingers, self.plug = Fingers(str(self.target.device)), Body(*housing(), str(self.target.device))
        self.teleport(self.target)

    # --- motion
    def teleport(self, joints):
        self.target = joints.clone()
        self.robot.write_joint_position_to_sim_index(position=self.target)
        self.robot.write_joint_velocity_to_sim_index(velocity=torch.zeros_like(self.target))

    def place(self, q=None, opening=None, side=None):
        """Set arm angles and finger opening at once, without moving there."""
        t = self.target.clone()
        if q is not None:
            t[0, self.arm_ids] = torch.as_tensor(np.asarray(q), dtype=t.dtype, device=t.device)
        if opening is not None:
            for n, v in linkage.joints(side or self.r["side"], opening).items():
                t[0, self.names.index(n)] = v
        self.teleport(t)

    def aim(self, q):
        """New target angles of the operating arm; the arm moves there during the next steps."""
        self.target[0, self.arm_ids] = torch.as_tensor(np.asarray(q), dtype=self.target.dtype, device=self.target.device)

    def step(self, n: int = 1):
        """Advance n steps of DT. Gravity is compensated as on the real robot."""
        command = self.robot.actuators.target_command
        for _ in range(n):
            hold = torch.zeros_like(self.target)
            hold[:, self.held] = self.robot.data.gravity_compensation_forces.torch[:, self.held]
            command.set_position_index(value=self.target)
            command.set_effort_index(value=hold)
            self.scene.write_data_to_sim()
            before, speed = self.robot.actuators.applied_effort.torch.clone(), self.robot.data.joint_vel.torch.clone()
            self.sim.step(render=False)
            self.scene.update(DT)
        d, ids = self.robot.data, self.arm_ids
        after = d.joint_stiffness.torch * (self.target - d.joint_pos.torch) - d.joint_damping.torch * d.joint_vel.torch + hold
        self.torque = ((before + after) / 2)[0, ids].cpu().numpy().astype(float)  # the target jumps at the start of a step; use the mean
        self.acceleration = ((d.joint_vel.torch - speed) / DT)[0, ids].cpu().numpy().astype(float)

    def push(self, force=(0, 0, 0), torque=(0, 0, 0)):
        """Known outside load at the TCP in world axes, until it is changed. For checking the force estimate."""
        row = lambda v: torch.as_tensor(np.asarray(v), dtype=self.target.dtype, device=self.target.device).reshape(1, 1, 3)
        side = self.r["side"]
        self.robot.permanent_wrench_composer.set_forces_and_torques_index(
            forces=row(force), torques=row(torque), positions=row(self.body_pose(f"{side}_gripper_tcp")[:3, 3]),
            body_ids=[self.robot.body_names.index(f"{side}_gripper_base")], is_global=True)

    # --- readings
    def joints(self) -> np.ndarray:
        return self.robot.data.joint_pos.torch[0].cpu().numpy().astype(float)

    def arm_state(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Angles, torques and accelerations of the operating arm; torques and accelerations are means over the last step."""
        return self.joints()[self.arm_ids], self.torque, self.acceleration

    def body_pose(self, name: str) -> np.ndarray:
        i, t = self.robot.body_names.index(name), np.eye(4)
        t[:3, 3] = self.robot.data.body_link_pos_w.torch[0, i].cpu().numpy()
        t[:3, :3] = Rotation.from_quat(self.robot.data.body_link_quat_w.torch[0, i].cpu().numpy()).as_matrix()
        return t

    def camera_pose(self, name: str) -> np.ndarray:
        """Camera in the world, computed from the configured mount and the robot pose."""
        if name == "head":
            t = np.eye(4)
            t[:3, 3] = np.add(self.cam["head_position"], (0, 0, self.r["base_height"]))
            t[:3, :3] = Rotation.from_euler("y", self.cam["head_tilt"], degrees=True).as_matrix() @ [[0, 0, 1], [-1, 0, 0], [0, -1, 0]]
            return t
        t = self.body_pose(f"{name.split('_')[0]}_gripper_camera_optical_frame")
        t[:3, :3] = t[:3, :3] @ Rotation.from_euler("x", self.cam["wrist_tilt"], degrees=True).as_matrix()
        return t

    def image(self, name: str, warm: int = 0) -> tuple[np.ndarray, np.ndarray]:
        """RGB (h, w, 3) uint8 and ideal depth (h, w) in m. warm = extra steps first, so that a still picture gets clear."""
        for _ in range(warm):
            self.step()
            self.scene[name].data.output["rgb"]
        out = self.scene[name].data.output
        rgb, depth = (getattr(out[k], "torch", out[k])[0].cpu().numpy() for k in ("rgb", "distance_to_image_plane"))
        return rgb[..., :3].astype(np.uint8), depth.squeeze().astype(float)

    def gels(self) -> list[float]:
        """y of both undeformed gel surfaces in the gripper base frame, mm."""
        q = self.joints()
        return [-n * q[self.names.index(f"{self.r['side']}_gripper_finger_joint{i + 1}")] * 1e3 for i, n in enumerate(OUTWARD)]

    def touch(self, grip: float | None = None, load=(0, 0, 0), noise: bool = True) -> list:
        """Pictures and truth of both GF220 fingers holding the plug (sensors/fingers.Touch).

        The plug has no contacts yet (G3), so its forces are given here: grip per finger [N], by default 20 N once the fingers have
        closed on it, and an outside load on the plug in world axes [N], shared equally by both fingers."""
        half = self.r["plug_half_thickness"] * 1e3
        if grip is None:
            grip = self.r["finger_force"] / 2 if max(map(abs, self.gels())) <= half + 0.1 else 0.0
        pose = np.eye(4)
        pose[2, 3] = self.r["plug_z"] * 1e3
        pull = self.body_pose(f"{self.r['side']}_gripper_base")[:3, :3].T @ np.asarray(load, float) / 2 if grip > 0 else np.zeros(3)
        return self.fingers.read(self.plug, pose, self.gels(), [pull * (1, 0, 1) + (0, -n * grip, 0) for n in OUTWARD], noise=noise)

    # --- targets
    def mouth(self) -> np.ndarray:
        """Centre of the socket opening in the world."""
        return np.array([*self.r["socket_xy"], self.r["table_top"] + self.r["socket_height"]])

    def reach(self) -> float:
        """Distance from the TCP to the plug tip."""
        return self.r["plug_z"] + shell_length(self.c) * 1e-3 - self.arm_tool

    @property
    def arm_tool(self) -> float:
        base, tcp = (self.arm.frame(f"{self.r['side']}_gripper_{n}", self.r["start_joints"]) for n in ("base", "tcp"))
        return float((np.linalg.inv(base) @ tcp)[2, 3])

    def angles_at(self, depth: float, seed=None) -> np.ndarray:
        """Arm angles that put the plug tip this far (m) below the mouth, gripper straight down, wrist camera on the outer side."""
        t = np.eye(4)
        t[:3, :3] = np.array([[-1, 0, 0], [0, 1, 0], [0, 0, -1]])
        t[:3, 3] = self.mouth() + (0, 0, self.reach() - depth - self.r["base_height"])
        return self.arm.solve(t, self.r["start_joints"] if seed is None else seed)


@contextmanager
def open_cell(launch_args, check_blocks: bool = False, overview: bool = False):
    r, c, cam, files = load("robot"), load("connector"), load("cameras"), build()
    launch_args.enable_cameras = True
    solver = MJWarpSolverCfg(njmax=300, nconmax=150, integrator="implicitfast")
    sim_cfg = sim_utils.SimulationCfg(dt=DT, physics=NewtonCfg(solver_cfg=solver, num_substeps=SUBSTEPS))
    cfg = scene_cfg(r, cam, files, check_blocks, overview)
    with launch_simulation(SimpleNamespace(sim=sim_cfg, scene=cfg), launch_args):
        sim = sim_utils.SimulationContext(sim_cfg)
        scene = instantiate(cfg)
        sim.reset()
        yield Cell(sim, scene, r, c, cam, files)
