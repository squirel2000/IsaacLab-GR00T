"""F2b free-air RGB-D capture. The inherited lab CLI uses the probe selector."""
from collections import deque
import json

import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation
import torch

import hdmi_lab as lab
from f2b_registration import OPTICAL, outline_depth_gate, pitched_optical_mount, pose_errors, project
from skill_s1b_run import conditions

CONDITIONS = (
    "o0.5_d0_t0", "o1_d90_t0", "o1.5_d180_t0", "o0_t1_d0",
    "o1_d45_t1_d225", "o0.5_d270_t0",
)
FORCE_LIMIT_N = 0.2


def physx_pose(raw):
    raw = raw.cpu().numpy()
    return lab.Pose(raw[:3], raw[[6, 3, 4, 5]])


def live_hand(task):
    robot = task._robot_manager
    # Read PhysX directly. BaseTask updates its articulation caches after rendering.
    return physx_pose(robot.robot.root_physx_view.get_link_transforms()[0, robot._body_idx])


def relative(parent, child):
    return np.linalg.solve(parent.to_transformation_matrix(), child.to_transformation_matrix())


class CaptureTask(lab.LabTask):
    """Drive the optical prim explicitly for this capture entry point."""

    def _setup_scene(self):
        super()._setup_scene()
        self.wrist_mount = pitched_optical_mount(self.stock_wrist_in_hand, lab.args.wrist_cam_pitch_deg)
        from pxr import Gf, UsdGeom

        env_path = self.scene.env_prim_paths[0]
        self.wrist_body_path = env_path + "/Robot/WristCamera"
        self.authored_camera_path = self.wrist_body_path + "/Camera"
        stage = self.scene.stage
        wrist_body = stage.GetPrimAtPath(self.wrist_body_path)
        hand = stage.GetPrimAtPath(env_path + "/Robot/panda_hand")
        hand_world = np.asarray(UsdGeom.Xformable(hand).ComputeLocalToWorldTransform(0)).T
        self.wrist_body_mount = np.linalg.solve(
            hand_world, np.asarray(UsdGeom.Xformable(wrist_body).ComputeLocalToWorldTransform(0)).T
        )
        stock = UsdGeom.Camera.Get(stage, self.authored_camera_path)
        render_camera = UsdGeom.Camera.Define(stage, env_path + "/F2bWristCamera")
        for name in UsdGeom.Camera.GetSchemaAttributeNames(includeInherited=False):
            value = stock.GetPrim().GetAttribute(name).Get()
            if value is not None:
                render_camera.GetPrim().GetAttribute(name).Set(value)
        initial = lab.Pose.from_matrix(hand_world @ self.wrist_mount @ OPTICAL)
        render_camera.AddTranslateOp().Set(Gf.Vec3d(*initial.p))
        render_camera.AddOrientOp().Set(Gf.Quatf(float(initial.q[0]), Gf.Vec3f(*initial.q[1:])))
        wrist = next(cfg for cfg in self.cfg.cameras if cfg.name == "wrist")
        wrist.prim_path = "/World/envs/env_.*/F2bWristCamera"

    def _update_render(self):
        wrist = self._camera_manager.cameras.get("wrist")
        if wrist is not None:
            hand = live_hand(self)
            optical = lab.Pose.from_matrix(hand.to_transformation_matrix() @ self.wrist_mount)
            wrist.set_world_poses(optical.p[None].astype(np.float32),
                                  optical.q[None].astype(np.float32), convention="ros")
        super()._update_render()


def mount_check(task, hand, camera):
    actual = relative(hand, camera)
    errors = pose_errors(task.wrist_mount, actual)
    robot = task._robot_manager.robot
    expected_body = hand.to_transformation_matrix() @ task.wrist_body_mount
    body_diagnostics = {}
    if "WristCamera" in robot.body_names:
        raw = robot.root_physx_view.get_link_transforms()[0, robot.body_names.index("WristCamera")]
        body_diagnostics["physx"] = pose_errors(expected_body, physx_pose(raw).to_transformation_matrix())
    if task.cfg.sim.use_fabric:
        from usdrt import Sdf

        wrist = task._camera_manager.cameras["wrist"]
        hierarchy = wrist._view._get_fabric_hierarchy()
        matrix = np.asarray(hierarchy.get_world_xform(Sdf.Path(task.wrist_body_path))).T
        body_diagnostics["fabric"] = pose_errors(expected_body, matrix)
        authored = np.asarray(hierarchy.get_world_xform(Sdf.Path(task.authored_camera_path))).T @ OPTICAL
        body_diagnostics["authored_optical_fabric"] = pose_errors(
            hand.to_transformation_matrix() @ task.wrist_mount, authored)

    return dict(
        **errors, passed=all(np.isfinite(value) and value <= 0.5 for value in errors.values()),
        hand_world_wxyz=hand.tolist(), camera_world_wxyz=camera.tolist(),
        camera_in_hand_wxyz=lab.Pose.from_matrix(actual).tolist(),
        original_mount_diagnostics=body_diagnostics,
    )


def verify_pitch(task):
    task._step(is_save=False)
    task._update_render()
    result = mount_check(task, live_hand(task), lab.camera_pose_world(task, "wrist"))
    write_json(lab.args.out / "pitch_check.json", result)
    print(f"[F2B_PITCH] {json.dumps(result)}", flush=True)
    if not result["passed"]:
        raise RuntimeError("startup wrist transform gate failed")


class ContactGuard:
    """Read UIPC contact gradients after each physics step of free-air motion."""

    # The existing exporters return consecutive vertex rows for each primitive.
    WIDTH = {"PT": 4, "EE": 4, "PE": 3, "PP": 2, "PH": 1}

    def __init__(self, task):
        from uipc.core import ContactSystemFeature
        from uipc.geometry import Geometry

        self.task = task
        self.feature = task.uipc_sim.world.features().find(ContactSystemFeature)
        self.types = self.feature.contact_primitive_types()
        if not self.types:
            raise RuntimeError("no UIPC contact gradient exporters")
        self.gradients = Geometry()
        self.dt2 = float(task.uipc_sim.cfg.dt) ** 2
        self.grasp_ranges = [lab._geo_range(task, task.prism.body.obj_id)]
        for sensor in task._tactile_manager.tactiles.values():
            self.grasp_ranges.append(lab._geo_range(task, sensor.gelpad.obj_id))
        self.slot_range = lab._geo_range(task, task.slot.body.obj_id)
        self.peak = 0.0
        self.leg = "post_grasp"
        self.command = None

    def check(self):
        from uipc import view

        contact_forces, primitive_ids = [], []
        for kind in self.types:
            width = self.WIDTH[kind.split("+")[0]]
            self.feature.contact_gradient(kind, self.gradients)
            instances = self.gradients.instances()
            if not instances.size():
                continue
            ids = np.asarray(view(instances.find("i"))).reshape(-1, width)
            rows = -np.asarray(view(instances.find("grad"))).reshape(-1, width, 3) / self.dt2
            grasp = np.zeros(ids.shape, dtype=bool)
            for start, count in self.grasp_ranges:
                grasp |= (ids >= start) & (ids < start + count)
            start, count = self.slot_range
            slot = (ids >= start) & (ids < start + count)

            # Internal plug/gel grip forces are expected. Half-plane rows only
            # carry the interacting point, so the plane never appears in ids.
            external = grasp.any(axis=1) & (~grasp.all(axis=1) | (width == 1))
            on_grasp = (rows[external] * grasp[external, :, None]).sum(axis=1)
            slot_only = ~external & slot.any(axis=1)
            on_slot = (rows[slot_only] * slot[slot_only, :, None]).sum(axis=1)
            if len(on_grasp):
                contact_forces.append(on_grasp)
                primitive_ids.append((kind, ids[external].copy()))
            if len(on_slot):
                contact_forces.append(on_slot)
                primitive_ids.append((kind, ids[slot_only].copy()))
        if contact_forces:
            forces = np.concatenate(contact_forces)
            peak = max(np.linalg.norm(forces, axis=1).max(), np.linalg.norm(forces.sum(axis=0)))
            if not np.isfinite(peak) or peak > FORCE_LIMIT_N:
                self.report_trip(peak, contact_forces, primitive_ids)
                raise RuntimeError(f"external contact {peak:.3f} N exceeds {FORCE_LIMIT_N} N at "
                                   f"step {self.task.step_count} on {self.leg}")
            self.peak = max(self.peak, float(peak))


    def report_trip(self, peak, force_groups, primitive_ids):
        from uipc import builtin, view
        from uipc.geometry import Geometry

        scene = self.task.uipc_sim.scene
        ranges = []
        for object_id in range(1, scene.objects().size()):
            obj = scene.objects().find(object_id)
            for geometry_id in obj.geometries().ids():
                geo = scene.geometries().find(geometry_id)[0].geometry()
                offset = geo.meta().find(builtin.global_vertex_offset)
                if offset is None:
                    continue
                count = geo.vertices().size() if hasattr(geo, "vertices") else geo.instances().size()
                start = int(view(offset)[0])
                ranges.append((start, start + count, int(geometry_id)))

        def geometry_ids(vertices):
            return sorted({gid for v in vertices for start, end, gid in ranges if start <= v < end})

        pairs = []
        for forces, (kind, ids) in zip(force_groups, primitive_ids):
            planes = {}
            if kind.startswith("PH"):
                energy = Geometry()
                self.feature.contact_energy(kind, energy)
                topo = energy.instances().find("topo")
                if topo is not None:
                    for vertex, plane in np.asarray(view(topo)).reshape(-1, 2):
                        planes.setdefault(int(vertex), []).append(int(plane))
            for force, vertices in zip(forces, ids):
                if np.all(force == 0):
                    continue
                vertex_ids = vertices.tolist()
                if planes:
                    vertex_ids.extend(planes.get(vertex_ids[0], []))
                pairs.append(dict(primitive=kind, vertex_ids=vertex_ids,
                                  geometry_ids=geometry_ids(vertex_ids),
                                  force_n=[float(v) if np.isfinite(v) else None for v in force]))
        hand = live_hand(self.task)
        plug = self.task.prism.get_pose()
        record = dict(step=self.task.step_count, leg=self.leg, cap_n=FORCE_LIMIT_N,
                      peak_n=float(peak) if np.isfinite(peak) else None,
                      hand_world_wxyz=hand.tolist(), plug_world_wxyz=plug.tolist(),
                      commanded_hand_world_wxyz=self.command,
                      plug_in_hand_wxyz=lab.Pose.from_matrix(relative(hand, plug)).tolist(),
                      jaw_qpos_m=self.task._robot_manager.get_gripper_qpos_all().cpu().tolist(),
                      pairs=pairs)
        write_json(lab.args.out / "contact_trip.json", record)
        print(f"[F2B_CONTACT] {self.leg} step={self.task.step_count} peak_n={peak:.3f} "
              f"pairs={len(pairs)} see contact_trip.json", flush=True)


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def points_on_face(pose, polygon):
    return np.c_[polygon, np.zeros(len(polygon))] @ pose.R.T + pose.p


def quick_look(path, rgb, intrinsics, camera, opening_world, corners_world):
    image = Image.fromarray(rgb[..., :3])
    draw = ImageDraw.Draw(image)
    camera_world = camera.to_transformation_matrix()
    opening, _ = project(opening_world, intrinsics, camera_world)
    for a, b in zip(opening, np.roll(opening, -1, axis=0)):
        if np.isfinite([a, b]).all():
            draw.line([tuple(a), tuple(b)], fill="#00ffff", width=2)
    corners, _ = project(corners_world, intrinsics, camera_world)
    for index, (x, y) in enumerate(corners):
        if not np.isfinite([x, y]).all():
            continue
        color = "#ffca45" if index in (2, 3, 4, 5) else "#ef91ff"
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline=color, width=2)
        draw.text((x + 4, y - 9), str(index), fill=color)
    image.save(path)


def capture(task, path, target_tip, tip_local, geometry, guard, grasp, first):
    # visibility_report renders once. No physics advance occurs before the paired samples.
    visibility = lab.visibility_report(task, save_rgb=False)
    hand = live_hand(task)
    plug = task.prism.get_pose()
    tip = plug.add_bias(tip_local)
    opening = task.slot.get_pose().add_bias([0, 0, visibility["z_top_local"]])
    outline = points_on_face(opening, np.asarray(geometry["hole_polygon_mm"]) / 1000)
    corners = points_on_face(plug, np.asarray(geometry["plug_polygon_mm"]) / 1000)
    wrist = task._camera_manager.cameras["wrist"].data
    camera = lab.camera_pose_world(task, "wrist")
    rgb = wrist.output["rgb"][0].cpu().numpy()
    depth = wrist.output["depth"][0, :, :, 0].cpu().numpy()
    intrinsics = wrist.intrinsic_matrices[0].cpu().numpy()
    mount = mount_check(task, hand, camera)
    edge = outline_depth_gate(outline, depth, intrinsics, camera.to_transformation_matrix())
    passed = mount["passed"] and edge["passed"]
    frame = f"{path.parent.name}/{path.name}"
    registration = dict(frame=frame, passed=passed, mount=mount, depth_edge=edge,
                        grasp=grasp, step=task.step_count)

    path.mkdir(parents=True, exist_ok=True)
    if first:
        quick_look(path / "wrist_quicklook.png", rgb, intrinsics, camera, outline, corners)
    write_json(path / "registration.json", registration)
    print(f"[F2B_REGISTRATION] {frame} passed={passed} "
          f"angle_deg={mount['angle_error_deg']:.6f} position_mm={mount['position_error_mm']:.6f} "
          f"median_px={edge['median_pixel_error']} coverage={edge['outline_within_2px_fraction']:.3f}",
          flush=True)
    if not passed:
        if first:
            write_json(lab.args.out / "first_registration.json", registration)
        raise RuntimeError(f"wrist registration failed at {frame}")

    for name, sensor in task._camera_manager.cameras.items():
        data = sensor.data
        pose = camera if name == "wrist" else lab.camera_pose_world(task, name)
        np.savez_compressed(path / f"{name}_rgbd.npz",
                            rgb=data.output["rgb"][0].cpu().numpy(),
                            depth=data.output["depth"][0, :, :, 0].cpu().numpy(),
                            intrinsics=data.intrinsic_matrices[0].cpu().numpy(),
                            camera_to_world=pose.to_transformation_matrix())
    tip_error = (tip.p - target_tip.p) * 1000
    angle_error = pose_errors(target_tip.to_transformation_matrix(), tip.to_transformation_matrix())
    write_json(path / "labels.json", dict(
        truth_plug_tip_world_m_wxyz=tip.tolist(), truth_opening_world_m_wxyz=opening.tolist(),
        target_tip_world_m_wxyz=target_tip.tolist(), tip_error_world_mm=tip_error.tolist(),
        angle_error_deg=angle_error["angle_error_deg"], peak_external_contact_n=guard.peak,
        visibility_report=visibility, depth_convention="ROS optical Z in metres",
        grasp=grasp, step=task.step_count,
    ))
    if first:
        write_json(lab.args.out / "first_registration.json", registration)


class UnsafeObservationHeight(RuntimeError):
    """The full measured plug will not clear the rim at the observation height."""


class CaptureMotion:
    """Slow Cartesian observation legs with commanded and achieved clearance checks."""

    TRANSFER_HEIGHT_M = 0.036
    TRANSFER_CLEARANCE_M = 0.015
    LOW_CLEARANCE_M = 0.0005
    MAX_SPEED_M_S = 0.020
    COMMAND_ACCEL_M_S2 = 0.040

    def __init__(self, task, rim, guard):
        self.task = task
        self.rim = rim
        self.guard = guard
        self.robot = task._robot_manager
        self.view = self.robot.robot.root_physx_view
        self.dt = task.physics_dt
        self.kinematics = self.robot.planner.motion_gen.kinematics
        self.limits = self.robot.robot.data.soft_joint_pos_limits[0, self.robot._arm_ids].cpu().numpy()
        hand = live_hand(task)
        self.held_vertices = (task.prism.vertices - hand.p) @ hand.R

    def fk(self, joints):
        state = self.kinematics.get_state(torch.as_tensor(joints, dtype=torch.float32, device=self.task.device))
        position = state.ee_position.reshape(-1, 3).detach().cpu().numpy().astype(float)
        quat = state.ee_quaternion.reshape(-1, 4).detach().cpu().numpy()
        return position, Rotation.from_quat(quat[:, [1, 2, 3, 0]])

    def clearance(self):
        return float(np.min((self.task.prism.vertices - self.rim.p) @ self.rim.R[:, 2]))

    def plan(self, goal):
        hand = live_hand(self.task)
        q = self.view.get_dof_positions()[0, self.robot._arm_ids].cpu().numpy().astype(float)
        start, start_rotation = self.fk(q[None])
        start, start_rotation = start[0], start_rotation[0]
        # Register the planner's base frame to the actual hand at the first knot.
        world_from_fk = Rotation.from_matrix(hand.R) * start_rotation.inv()
        delta = world_from_fk.inv().apply(goal.p - hand.p)
        goal_rotation = world_from_fk.inv() * Rotation.from_matrix(goal.R)
        turn = (goal_rotation * start_rotation.inv()).as_rotvec()
        n = max(3, int(np.ceil(max(np.linalg.norm(delta) / 0.002, np.linalg.norm(turn) / 0.025))))
        fractions = np.linspace(0, 1, n + 1)
        knots = [q.copy()]
        perturb = np.vstack([np.zeros(7), np.eye(7) * 0.0005])
        for fraction in fractions[1:]:
            target = start + fraction * delta
            rotation = Rotation.from_rotvec(fraction * turn) * start_rotation
            for _ in range(5):
                positions, rotations = self.fk(q + perturb)
                error = np.r_[target - positions[0], (rotation * rotations[0].inv()).as_rotvec()]
                if np.linalg.norm(error) < 2e-5:
                    break
                angular = (rotations[1:] * rotations[0].inv()).as_rotvec()
                jacobian = np.column_stack((positions[1:] - positions[0], angular)).T / 0.0005
                q += jacobian.T @ np.linalg.solve(jacobian @ jacobian.T + 1e-7 * np.eye(6), error)
            knots.append(q.copy())

        spline = CubicSpline(fractions, knots)
        distance = np.linalg.norm(delta)
        duration = max(0.35, 1.875 * distance / 0.014,
                       np.sqrt(5.78 * distance / self.COMMAND_ACCEL_M_S2),
                       1.875 * np.linalg.norm(turn) / np.deg2rad(12))
        for _ in range(4):
            steps = int(np.ceil(duration / self.dt))
            t = np.linspace(0, 1, steps + 1)
            u = t**3 * (10 + t * (-15 + 6*t))
            dq_dt = spline(u, 1) * (30 * t**2 * (1-t)**2 / (steps * self.dt))[:, None]
            joints = spline(u)
            positions, rotations = self.fk(joints)
            speed = np.linalg.norm(np.diff(positions, axis=0), axis=1).max() / self.dt
            acceleration = np.linalg.norm(np.diff(positions, n=2, axis=0), axis=1).max() / self.dt**2
            if speed <= 0.015 and acceleration <= self.COMMAND_ACCEL_M_S2:
                break
            duration *= 1.1 * max(speed / 0.015, np.sqrt(acceleration / self.COMMAND_ACCEL_M_S2))
        else:
            raise RuntimeError("Cartesian speed/acceleration preflight failed")
        if not np.all((joints >= self.limits[:, 0]) & (joints <= self.limits[:, 1])):
            raise RuntimeError("Cartesian leg crosses a soft joint limit")
        error = np.linalg.norm(positions - (start + u[:, None] * delta), axis=1)
        rotation_error = (rotations * (Rotation.from_rotvec(u[:, None] * turn)
                                       * start_rotation).inv()).magnitude()
        if error.max() > 0.00015 or rotation_error.max() > np.deg2rad(0.15):
            raise RuntimeError("Cartesian leg deviates from its straight path")
        world_positions = hand.p + world_from_fk.apply(positions - start)
        world_rotations = world_from_fk * rotations
        # Evaluate the support vertex of the complete held mesh at every command.
        rim_normal = self.rim.R[:, 2]
        heights = (world_positions - self.rim.p) @ rim_normal
        normals = world_rotations.inv().apply(rim_normal)
        for index in range(len(heights)):
            heights[index] += np.min(self.held_vertices @ normals[index])
        return joints, dq_dt, world_positions, world_rotations, heights, speed, acceleration

    def check_descent_clearance(self, hand, goal):
        remaining = (goal.p - hand.p) @ self.rim.R[:, 2]
        predicted = self.clearance() + remaining
        if predicted < self.LOW_CLEARANCE_M + 0.0005:
            raise UnsafeObservationHeight(f"projected clearance at observation height {predicted*1000:.3f} mm")

    def move(self, goal, leg, minimum, *, descent=False):
        self.guard.leg = leg
        if descent:
            self.check_descent_clearance(live_hand(self.task), goal)
        joints, velocities, positions, rotations, heights, speed, acceleration = self.plan(goal)
        if heights.min() < minimum:
            raise RuntimeError(f"{leg}: planned held geometry clearance {heights.min()*1000:.3f} mm "
                               f"below {minimum*1000:.3f} mm")
        q = torch.as_tensor(joints, dtype=torch.float32, device=self.task.device)
        dq = torch.as_tensor(velocities, dtype=torch.float32, device=self.task.device)
        orientations = rotations.as_quat()[:, [3, 0, 1, 2]]
        previous = live_hand(self.task).p
        peak_speed, min_clearance = 0.0, self.clearance()
        for index in range(1, len(q)):
            self.guard.command = np.r_[positions[index], orientations[index]].tolist()
            self.robot.set_arm(q[index], dq[index], force=False)
            self.task._step(is_save=False)
            self.guard.check()
            achieved = live_hand(self.task)
            peak_speed = max(peak_speed, np.linalg.norm(achieved.p - previous) / self.dt)
            previous = achieved.p
            min_clearance = min(min_clearance, self.clearance())
            if descent and min_clearance >= minimum:
                self.check_descent_clearance(achieved, goal)
            if min_clearance < minimum or peak_speed > self.MAX_SPEED_M_S:
                print(f"[F2B_MOTION_GATE] {leg} planned_clearance_mm={heights[index]*1000:.3f} "
                      f"achieved_hand={achieved.tolist()} "
                      f"plug_in_hand={lab.Pose.from_matrix(relative(achieved, self.task.prism.get_pose())).tolist()}",
                      flush=True)
                raise RuntimeError(f"{leg}: achieved clearance {min_clearance*1000:.3f} mm "
                                   f"or speed {peak_speed*1000:.3f} mm/s failed motion gate")
        print(f"[F2B_LEG] {leg} clearance_mm={min_clearance*1000:.3f} "
              f"measured_speed_mm_s={peak_speed*1000:.3f} command_speed_mm_s={speed*1000:.3f} "
              f"command_accel_mm_s2={acceleration*1000:.3f}", flush=True)

    def settle(self, leg, minimum, goal):
        self.guard.leg = leg
        history = deque(maxlen=16)
        previous = live_hand(self.task)
        last = {}
        for _ in range(180):
            self.task._step(is_save=False)
            self.guard.check()
            hand = live_hand(self.task)
            if self.clearance() < minimum:
                raise RuntimeError(f"{leg}: held geometry clearance failed while settling")
            hand_delta = pose_errors(previous.to_transformation_matrix(), hand.to_transformation_matrix())
            previous = hand
            grasp = relative(hand, self.task.prism.get_pose())
            history.append((grasp, hand_delta["position_error_mm"] / self.dt,
                            hand_delta["angle_error_deg"] / self.dt))
            if len(history) < history.maxlen:
                continue
            drift = [pose_errors(history[0][0], sample[0]) for sample in history]
            last = dict(
                hand_speed_mm_s=max(sample[1] for sample in history),
                hand_angular_speed_deg_s=max(sample[2] for sample in history),
                grasp_drift_mm=max(item["position_error_mm"] for item in drift),
                grasp_drift_deg=max(item["angle_error_deg"] for item in drift),
                goal_error=pose_errors(goal.to_transformation_matrix(), hand.to_transformation_matrix()),
            )
            if (last["hand_speed_mm_s"] <= 1.0 and last["hand_angular_speed_deg_s"] <= 2.0
                    and last["grasp_drift_mm"] <= 0.05 and last["grasp_drift_deg"] <= 0.2):
                return True, grasp, last
        return False, grasp, last


def run(task, selected, geometry):
    task.lab = {"grasp_rot_deg": 0.0}
    task.reset(seed=lab.args.seeds[0])
    if not task.plan_success:
        raise RuntimeError("nominal grasp or lift failed")
    task.inhand_calibrated = task.inhand_after_grasp
    guard = ContactGuard(task)
    guard.check()
    _, rim_z_local = lab.slot_opening_points(task)
    rim = task.slot.get_pose().add_bias([0, 0, rim_z_local])
    tip_local = np.r_[np.asarray(geometry["tip_centroid_local_mm"])[:2] / 1000, 0.0]
    condition_by_name = {row[0]: row[1:] for row in conditions()}
    robot = task._robot_manager
    motion = CaptureMotion(task, rim, guard)
    baseline = relative(live_hand(task), task.prism.get_pose())
    previous_frame = None

    start = live_hand(task)
    initial_rise = max(0.0, motion.TRANSFER_HEIGHT_M - motion.clearance())
    if initial_rise > 0:
        motion.move(start.add_bias([0, 0, initial_rise], coord=rim),
                    "initial_lift", motion.clearance() - 0.0005)

    count = 0
    for condition in CONDITIONS:
        delta, rotvec = lab.SP.start_vectors(*condition_by_name[condition])
        plug_rotation = rim.R @ Rotation.from_rotvec(np.deg2rad(rotvec)).as_matrix()
        for index, row in enumerate(selected, 1):
            nominal = np.array([0., 0., row["height_mm"]])
            nominal[("short", "long").index(row["axis"])] = row["signed_offset_mm"]
            offset = (nominal + delta) / 1000
            target = lab.Pose(rim.p + rim.R @ offset, lab.t3d.quaternions.mat2quat(plug_rotation))
            plug = target.add_bias(-tip_local)
            goal = robot.gripper_center_to_ee(task.gc_target_for_plug(plug))
            above = goal.add_bias([0, 0, motion.TRANSFER_HEIGHT_M - offset[2]], coord=rim)
            prefix = f"{condition}/pose{index}"
            print(f"[F2B_MOVE] {prefix}", flush=True)
            guard.peak = 0.0
            motion.move(above, prefix + "/transfer", motion.TRANSFER_CLEARANCE_M)
            # Keep achieved XY and orientation through descent and retreat.
            high = live_hand(task)
            height_delta = (goal.p - high.p) @ rim.R[:, 2]
            low = high.add_bias([0, 0, height_delta], coord=rim)
            reason = None
            try:
                motion.move(low, prefix + "/descend", motion.LOW_CLEARANCE_M, descent=True)
            except UnsafeObservationHeight as error:
                reason = str(error)
                inhand = relative(live_hand(task), task.prism.get_pose())
                stability = None
            else:
                settled, inhand, stability = motion.settle(prefix + "/settle", motion.LOW_CLEARANCE_M, low)
                if not settled:
                    reason = "settle timeout"
            slip = pose_errors(previous_frame, inhand) if previous_frame is not None else None
            grasp = dict(
                plug_in_hand_wxyz=lab.Pose.from_matrix(inhand).tolist(),
                change_from_post_grasp=pose_errors(baseline, inhand),
                change_from_previous_saved_frame=slip, stability=stability,
            )
            path = lab.args.out / "capture" / condition / f"pose{index}"
            if not reason and slip and (slip["position_error_mm"] > 0.3 or slip["angle_error_deg"] > 1.0):
                reason = "in-hand slip"
            if reason:
                path.mkdir(parents=True, exist_ok=True)
                write_json(path / "skip.json", dict(reason=reason, grasp=grasp, step=task.step_count))
                print(f"[F2B_SKIP] {prefix} {reason} grasp={json.dumps(grasp)}", flush=True)
            else:
                capture(task, path, target, tip_local, geometry, guard, grasp, first=count == 0)
                previous_frame = inhand
                count += 1
            current = live_hand(task)
            rise = (high.p - current.p) @ rim.R[:, 2]
            motion.move(current.add_bias([0, 0, rise], coord=rim),
                        prefix + "/retreat", motion.LOW_CLEARANCE_M)
    return count


def main():
    task = None
    try:
        summary = json.loads((lab.args.out / "geometry_summary_a3.json").read_text())
        selected = summary["selected"]
        if (len(selected) != 3 or summary["selected_camera_shift_mm"] != [0, 0, 0]
                or any(row["pitch_deg"] != lab.args.wrist_cam_pitch_deg for row in selected)
                or not lab.args.wrist_cam_pitch_deg):
            raise RuntimeError("capture requires the selected pitch-only A3 geometry gate")
        geometry = json.loads((lab.args.out.parent / "s1c_geometry_evidence.json").read_text())
        task = lab.build_task(task_class=CaptureTask)
        verify_pitch(task)
        count = run(task, selected, geometry)
        write_json(lab.args.out / "capture_result.json", {"frames": count})
    except Exception as error:
        write_json(lab.args.out / "capture_result.json", {"error": f"{type(error).__name__}: {error}"})
        raise
    finally:
        try:
            if task is not None:
                task.close()
        finally:
            lab.simulation_app.close()


if __name__ == "__main__":
    main()
