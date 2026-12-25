"""The work cell in Isaac Lab 3.1: both Marvin arms at an office desk, socket, plug in the gripper, three cameras. Newton + OVRTX.

The plug is a free body. It is held by friction between two springy gel pads (assets/hand.py), touches the socket walls, and feels the
latch springs of the socket in every solver substep (physics/plug_force.py).
"""
from contextlib import contextmanager
from types import SimpleNamespace

import isaaclab.sim as sim_utils
import numpy as np
import torch
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.app import launch_simulation
from isaaclab.assets import ArticulationCfg, AssetBaseCfg, RigidObjectCfg
from isaaclab.scene import InteractiveSceneCfg
from isaaclab.sensors import CameraCfg
from isaaclab.utils import configclass, instantiate
from isaaclab_newton.physics import MJWarpSolverCfg, NewtonCfg, NewtonCollisionPipelineCfg, NewtonShapeCfg
from isaaclab_ov.renderers import OVRTXRendererCfg
from scipy.spatial.transform import Rotation

from hdmi_env.assets.build import build
from hdmi_env.assets.hand import PAD
from hdmi_env.assets.connector import housing, shell_length
from hdmi_env.assets.draw import SOLIMP, SOLREF
from hdmi_env.config.load import load
from hdmi_env.env import linkage
from hdmi_env.env.arm import G, Arm
from hdmi_env.env.grading import PlugState
from hdmi_env.physics.joint_path import JointPath
from hdmi_env.physics.plug_force import PlugForce
from hdmi_env.sensors.fingers import OUTWARD, Fingers
from hdmi_env.sensors.touch import Body
from hdmi_env.sensors.view import intrinsics

DT, SUBSTEPS = 0.002, 8
FINGER_END = 0.1655  # m, end of the fingers in the gripper base frame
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
                "gel": ImplicitActuatorCfg(joint_names_expr=[f"{side}_gel.*"], stiffness=None, damping=None),
            })
        plug = RigidObjectCfg(prim_path=f"{ENV}/Plug", spawn=sim_utils.UsdFileCfg(usd_path=str(files["plug"])),
                              init_state=RigidObjectCfg.InitialStateCfg(pos=(x, y, top + 0.3)))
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
    def __init__(self, sim, scene, r, c, cam, files, second_edge=False):
        self.second_edge = second_edge
        self.sim, self.scene, self.r, self.c, self.cam = sim, scene, r, c, cam
        self.robot, self.plug = scene["robot"], scene["plug"]
        self.arm = Arm(files["robot"], r["side"])
        self.names = names = self.robot.joint_names
        self.arm_ids = [names.index(n) for n in self.arm.names]
        self.held = [i for i, n in enumerate(names) if n.startswith("tianji_")]
        side, d = r["side"], self.robot.data
        self.bodies = {n: i for i, n in enumerate(self.robot.body_names)}
        self.finger = names.index(f"{side}_gripper_finger_joint1")
        self.pads = [[names.index(f"{side}_gel{i}:{k}") for k in range(6)] for i in (1, 2)]
        self.pad_k, self.pad_d = (x.torch[0, self.pads].cpu().numpy().astype(float) for x in (d.joint_stiffness, d.joint_damping))
        self.target = d.default_joint_pos.torch.clone()
        self.extra = torch.zeros_like(self.target)  # torque commands on top of the drives
        self.k = {n: intrinsics(cam["head_hfov"][cam["head_model"]] if n == "head" else cam["wrist_hfov"], cam["size"]) for n in CAMERAS}
        self.fingers, self.housing = Fingers(str(self.target.device)), Body(*housing(), str(self.target.device))
        self.tip = shell_length(c) * 1e-3
        manager = sim.backend_manager
        model = manager.backend.model
        body = next(i for i, n in enumerate(model.body_label) if n.endswith("/Plug"))
        self.latch = PlugForce(model, body, self.tip, self.mouth(), c)
        manager.register_state_force_callback(self.latch)
        self.path = JointPath(model, self.arm.names, SUBSTEPS)
        manager.register_state_force_callback(self.path)
        solver = manager.backend.solver
        solver = getattr(solver, "solver", solver)
        for name, value in (("eq_solref", SOLREF), ("eq_solimp", SOLIMP)):  # the crank pins; the default lets the fingers part by 2 mm at 20 N
            rows = getattr(solver.mjw_model, name)
            rows.assign(np.broadcast_to(np.float32(value), rows.numpy().shape))
        self.time, self.hand_ref, self._seen = 0.0, np.eye(4), None
        self.teleport(self.target)

    # --- motion
    def teleport(self, joints):
        self.target = joints.clone()
        self.extra[:] = 0
        self.robot.write_joint_position_to_sim_index(position=self.target)
        self.robot.write_joint_velocity_to_sim_index(velocity=torch.zeros_like(self.target))
        self._seen = None

    def place(self, q=None, opening=None, side=None):
        """Set arm angles and finger opening at once, without moving there."""
        t = self.target.clone()
        if q is not None:
            t[0, self.arm_ids] = torch.as_tensor(np.asarray(q), dtype=t.dtype, device=t.device)
        if opening is not None:
            for n, v in linkage.joints(side or self.r["side"], opening).items():
                t[0, self.names.index(n)] = v
        self.teleport(t)

    def hold(self, q, in_hand=None, grip: float | None = None, settle: float = 0.2):
        """Start with the plug between the closed fingers. in_hand = 4 x 4 displacement of the plug in the gripper base frame [m]."""
        self.place(q, self.r["plug_half_thickness"])
        base = np.eye(4)
        base[:3, 3] = 0, 0, self.r["base_height"]
        nominal = np.eye(4)
        nominal[2, 3] = self.r["plug_z"]
        self.put_plug(base @ self.arm.frame(f"{self.r['side']}_gripper_base", q) @ (np.eye(4) if in_hand is None else in_hand) @ nominal)
        self.grip(self.r["finger_force"] / 2 if grip is None else grip)
        self.step(int(round(settle / DT)))
        self.hand_ref = self.in_hand()

    def put_plug(self, pose: np.ndarray):
        row = torch.as_tensor(np.r_[pose[:3, 3], Rotation.from_matrix(pose[:3, :3]).as_quat()], dtype=self.target.dtype, device=self.target.device)
        self.plug.write_root_link_pose_to_sim_index(root_pose=row[None])
        self.plug.write_root_com_velocity_to_sim_index(root_velocity=torch.zeros_like(row[None, :6]))
        self._seen = None
        self.latch.reset(self.mouth()[2] - (pose @ np.r_[0, 0, self.tip, 1])[2])

    def grip(self, force: float):
        """Squeeze the plug with this force per finger [N]. The one motor closes both fingers, which share its force."""
        self.target[0, self.finger] = self.r["plug_half_thickness"] - 2 * force / self.r["finger_stiffness"]

    def release(self, opening: float = 0.02):
        self.target[0, self.finger] = opening

    def aim(self, q):
        """New target angles of the operating arm; the arm moves there during the next steps."""
        self.target[0, self.arm_ids] = torch.as_tensor(np.asarray(q), dtype=self.target.dtype, device=self.target.device)

    def drive(self, on: bool):
        """Position following on or off. Off = the arm only holds its weight and follows twist()."""
        k, d = ([self.r[n] if on else [0.0] * 7] for n in ("arm_stiffness", "arm_damping"))
        row = lambda v: torch.as_tensor(v, dtype=self.target.dtype, device=self.target.device)
        self.robot.write_joint_stiffness_to_sim_index(stiffness=row(k), joint_ids=self.arm_ids)
        self.robot.write_joint_damping_to_sim_index(damping=row(d), joint_ids=self.arm_ids)
        self.extra[:] = 0
        self.aim(self.joints()[self.arm_ids])

    def twist(self, torque):
        """Joint torques of the operating arm on top of its weight [N m]."""
        self.extra[0, self.arm_ids] = torch.as_tensor(np.asarray(torque), dtype=self.target.dtype, device=self.target.device)

    def step(self, n: int = 1):
        """Advance n steps of DT. Gravity is compensated as on the real robot."""
        command = self.robot.actuators.target_command
        for _ in range(n):
            hold = self.extra.clone()
            hold[:, self.held] += self.robot.data.gravity_compensation_forces.torch[:, self.held]
            command.set_position_index(value=self.target)
            command.set_effort_index(value=hold)
            self.scene.write_data_to_sim()
            speed = self.robot.data.joint_vel.torch.clone()
            self.path.reset()
            self.sim.step(render=False)
            self.scene.update(DT)
        d, ids = self.robot.data, self.arm_ids
        q, qd = self.path.mean()
        qd = qd + (d.joint_vel.torch[0, ids] - speed[0, ids]) / SUBSTEPS  # the solver damps with the speed after each substep
        torque = d.joint_stiffness.torch[0, ids] * (self.target[0, ids] - q) - d.joint_damping.torch[0, ids] * qd + hold[0, ids]
        both = torch.stack((torque, (d.joint_vel.torch - speed)[0, ids] / DT))
        self.torque, self.acceleration = both.cpu().numpy().astype(float)
        self._seen = None
        self.time += n * DT

    def push(self, force=(0, 0, 0), torque=(0, 0, 0)):
        """Known outside load at the TCP in world axes, until it is changed. For checking the force estimate."""
        row = lambda v: torch.as_tensor(np.asarray(v), dtype=self.target.dtype, device=self.target.device).reshape(1, 1, 3)
        side = self.r["side"]
        self.robot.permanent_wrench_composer.set_forces_and_torques_index(
            forces=row(force), torques=row(torque), positions=row(self.body_pose(f"{side}_gripper_tcp")[:3, 3]),
            body_ids=[self.bodies[f"{side}_gripper_base"]], is_global=True)

    # --- readings
    def _now(self) -> SimpleNamespace:
        """State of the last step, copied from the GPU once."""
        if self._seen is None:
            d, p = self.robot.data, self.plug.data
            parts = (d.joint_pos, d.joint_vel, d.body_link_pos_w, d.body_link_quat_w, p.root_link_pos_w, p.root_link_quat_w)
            parts = [x.torch[0] for x in parts]
            flat = torch.cat([x.reshape(-1) for x in parts]).cpu().numpy().astype(float)
            cut = np.split(flat, np.cumsum([x.numel() for x in parts])[:-1])
            q, qd, pos, quat, plug_pos, plug_quat = (c.reshape(x.shape) for c, x in zip(cut, parts))
            self._seen = SimpleNamespace(q=q, qd=qd, pos=pos, turn=Rotation.from_quat(quat).as_matrix(), plug=self._pose(plug_pos, Rotation.from_quat(plug_quat).as_matrix()))
        return self._seen

    @staticmethod
    def _pose(p, turn) -> np.ndarray:
        t = np.eye(4)
        t[:3, 3], t[:3, :3] = p, turn
        return t

    def joints(self) -> np.ndarray:
        return self._now().q

    def arm_state(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Angles, torques and accelerations of the operating arm; torques and accelerations are means over the last step."""
        return self.joints()[self.arm_ids], self.torque, self.acceleration

    def speeds(self) -> np.ndarray:
        """Joint speeds of the operating arm, rad/s."""
        return self._now().qd[self.arm_ids]

    def body_pose(self, name: str) -> np.ndarray:
        i = self.bodies[name]
        return self._pose(self._now().pos[i], self._now().turn[i])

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

    def opening(self) -> float:
        return float(self.joints()[self.finger])

    def plug_pose(self) -> np.ndarray:
        """Plug in the world, m; +z towards its tip, origin at the front of the overmold."""
        return self._now().plug.copy()

    def in_hand(self) -> np.ndarray:
        """Plug in the gripper base frame, m."""
        return np.linalg.inv(self.body_pose(f"{self.r['side']}_gripper_base")) @ self.plug_pose()

    def pad_loads(self) -> tuple[np.ndarray, np.ndarray]:
        """What the plug does to each gel, in gripper base axes: force (2 x 3) [N] and moment about y (2) [N m]. From the pad springs."""
        load = self.pad_k * self._now().q[self.pads] + self.pad_d * self._now().qd[self.pads]
        up = self.body_pose(f"{self.r['side']}_gripper_base")[2, :3]
        return load[:, :3] + PAD[0] * G * up, load[:, 4]

    def plug_state(self) -> PlugState:
        """Truth for scoring and labels, mm, deg, N. Shift and turn are against the pose right after gripping."""
        t, mouth = self.plug_pose(), self.mouth()
        tip = (t @ np.r_[0, 0, self.tip, 1])[:3]
        load, _ = self.pad_loads()
        axes = self.body_pose(f"{self.r['side']}_gripper_base")[:3, :3]
        moved = np.linalg.inv(self.hand_ref) @ self.in_hand()
        lost = np.linalg.norm(moved[:3, 3]) > 0.005 or np.abs(load[:, 1]).min() < 0.2
        return PlugState(t=self.time, depth=float(mouth[2] - tip[2]) * 1e3, lateral=float(np.hypot(*(tip - mouth)[:2])) * 1e3,
                         tilt=float(np.degrees(np.arccos(np.clip(-t[2, 2], -1, 1)))), push=float((axes @ load.sum(0))[2] + self.c["plug_mass"] * G),
                         in_hand=not lost, shift=float(np.linalg.norm(moved[:3, 3])) * 1e3,
                         turn=float(np.degrees(Rotation.from_matrix(moved[:3, :3]).magnitude())))

    def slip(self) -> float:
        """Truth: how far the plug has moved over the gel surfaces since gripping [mm]; the give of the gels under load does not count."""
        moved = (np.linalg.inv(self.hand_ref) @ self.in_hand())[:3, 3]
        return float(np.linalg.norm(moved - self._now().q[self.pads][:, :3].mean(0))) * 1e3

    def offset(self) -> np.ndarray:
        """Truth: plug tip minus socket centre in the plane of the socket face, mm."""
        return ((self.plug_pose() @ np.r_[0, 0, self.tip, 1])[:3] - self.mouth())[:2] * 1e3

    def load_on_hand(self) -> np.ndarray:
        """Truth: force of the socket on the hand through the plug, world axes [N]."""
        load, _ = self.pad_loads()
        return self.body_pose(f"{self.r['side']}_gripper_base")[:3, :3] @ load.sum(0) + (0, 0, self.c["plug_mass"] * G)

    def touch(self, noise: bool = True) -> list:
        """Pictures and truth of both GF220 fingers (sensors/fingers.Touch) for the present contact."""
        pose = self.in_hand()
        pose[:3, 3] *= 1e3
        force, moment = self.pad_loads()
        return self.fingers.read(self.housing, pose, self.gels(), force, moment * 1e3, noise=noise)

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

    def tip_clearance(self) -> float:
        """Room between the finger tips and the socket face when a well held plug is seated [m]."""
        return shell_length(self.c) * 1e-3 + self.r["plug_z"] - FINGER_END - self.c["insertion_depth"] * 1e-3

    def tip_gap(self) -> float:
        """Truth: height of the finger tips above the socket face [m]."""
        base = self.body_pose(f"{self.r['side']}_gripper_base")
        return float((base @ np.r_[0, 0, FINGER_END, 1])[2] - self.mouth()[2])

    def grasp(self) -> tuple[float, float, bool]:
        """Truth: how the plug is held against a perfect grasp: distance [mm], angle [deg], turned over."""
        now = self.in_hand()
        now[2, 3] -= self.r["plug_z"]
        flipped = bool(now[0, 0] < 0)
        turn = now[:3, :3] @ np.diag([-1.0, -1.0, 1.0]) if flipped else now[:3, :3]
        return float(np.linalg.norm(now[:3, 3])) * 1e3, float(np.degrees(Rotation.from_matrix(turn).magnitude())), flipped

    def angles_at(self, depth: float, seed=None, at=(0.0, 0.0)) -> np.ndarray:
        """Arm angles that put the plug tip this far (m) below the mouth and `at` (m) beside its centre, gripper straight down,
        wrist camera on the outer side."""
        t = np.eye(4)
        t[:3, :3] = np.array([[-1, 0, 0], [0, 1, 0], [0, 0, -1]])
        t[:3, 3] = self.mouth() + (*at, self.reach() - depth - self.r["base_height"])
        return self.arm.solve(t, self.r["start_joints"] if seed is None else seed)


@contextmanager
def open_cell(launch_args, check_blocks: bool = False, overview: bool = False, second_edge: bool = False, connector: dict | None = None,
              cameras: bool = True):
    """second_edge = socket with an inner rim that can stop the plug; connector = values that replace those of config/connector.yaml;
    cameras = False starts faster and also runs on the processor (launch_args.device = "cpu"), for tests of motion and force."""
    r, c, cam, files = load("robot"), load("connector") | (connector or {}), load("cameras"), build(second_edge)
    launch_args.enable_cameras = cameras
    solver = MJWarpSolverCfg(njmax=400, nconmax=120, integrator="implicitfast", cone="elliptic", impratio=1000.0, tolerance=1e-8,
                             use_mujoco_contacts=False)
    sim_cfg = sim_utils.SimulationCfg(dt=DT, device=launch_args.device or "cuda:0", physics=NewtonCfg(
        solver_cfg=solver, num_substeps=SUBSTEPS, collision_decimation=1, collision_cfg=NewtonCollisionPipelineCfg(),
        default_shape_cfg=NewtonShapeCfg(gap=0.0005)))
    cfg = scene_cfg(r, cam, files, check_blocks, overview)
    if not cameras:
        cfg.head = cfg.left_wrist = cfg.right_wrist = None
    with launch_simulation(SimpleNamespace(sim=sim_cfg, scene=cfg), launch_args):
        sim = sim_utils.SimulationContext(sim_cfg)
        scene = instantiate(cfg)
        sim.reset()
        yield Cell(sim, scene, r, c, cam, files, second_edge)
