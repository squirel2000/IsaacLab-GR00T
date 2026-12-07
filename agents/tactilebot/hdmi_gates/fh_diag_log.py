"""Opt-in diagnostic samples for the vision-entry episode."""

import numpy as np

SLIP_MARKER_FIELDS = ("slip_marker_uv_px", "slip_marker_valid")


def readout_sample(q, gripper_center, force_world, torque_world, force_tare, torque_tare):
    """Copy the measured joints and collect attachment F/T in left, right order."""
    return dict(q=np.array(q, copy=True),
                gripper_center_base_m=np.array(gripper_center, copy=True),
                pad_wrench_tared_world_N_Nm=np.column_stack(
                    (force_world - force_tare, torque_world - torque_tare)))


def axial_travel_mm(position, start, outward_axis):
    """Mainline signed travel, positive towards the socket."""
    return (start - position) @ outward_axis * 1000.


class DiagnosticLog:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.rows = []

    def capture(self, backend, q, *, sensed=None):
        row = self.snapshot(backend, q, sensed)
        row.update(filtered_input_force_N=np.full(3, np.nan),
                   filtered_wrench=np.full(6, np.nan), unload_held=-1, unload_reset=0)
        self.rows.append(row)

    def filter_sample(self, index, input_force, filtered):
        self.rows[index].update(filtered_input_force_N=input_force, filtered_wrench=filtered)

    def unload(self, held, *, moving=False, raw_high=False, filtered_high=False, cap=False):
        self.rows[-1].update(unload_held=held, unload_reset=(
            int(moving) | (int(raw_high) << 1) | (int(filtered_high) << 2) | (int(cap) << 3)))

    def restore_rows(self, rows, *, slip_markers):
        self.rows[:] = rows if slip_markers else [
            {key: value for key, value in row.items() if key not in SLIP_MARKER_FIELDS} for row in rows
        ]

    def save(self, path, command_pose, *, travel_reference=None, **metadata):
        if not self.rows:
            raise ValueError("no diagnostic ticks recorded")
        columns = {key: np.asarray([row[key] for row in self.rows])
                   for key in self.rows[0] if key not in SLIP_MARKER_FIELDS}
        for key in SLIP_MARKER_FIELDS:
            sample = next((row[key] for row in self.rows if key in row), None)
            if sample is not None:
                # A checkpoint recorded before marker logging has no samples for its earlier ticks.
                missing = np.full_like(sample, np.nan if key == "slip_marker_uv_px" else False)
                columns[key] = np.stack([row.get(key, missing) for row in self.rows])
        phases, columns["phase"] = np.unique(columns["phase"], return_inverse=True)
        columns["phase"] = columns["phase"].astype(np.uint8)
        columns["unload_reset"] = columns["unload_reset"].astype(np.uint8)
        columns["unload_held"] = columns["unload_held"].astype(np.int16)
        targets = columns["joint_target_rad"]
        if travel_reference is not None:
            targets = np.vstack((targets, travel_reference["travel_start_q_rad"]))
        poses, ee_base = command_pose(targets)
        if travel_reference is not None:
            ref = travel_reference
            columns["sensor_proprio_travel_mm"] = axial_travel_mm(
                columns["gripper_center_base_m"], ref["travel_gripper_start_base_m"],
                ref["travel_proprio_axis"])
            columns["sensor_commanded_travel_mm"] = axial_travel_mm(
                ee_base[:-1], ee_base[-1], ref["travel_command_axis_base"])
            poses = poses[:-1]
            metadata.update(ref, travel_ee_start_base_m=ee_base[-1])
        np.savez_compressed(path, **columns, phase_names=phases,
                            command_world_m_wxyz=poses, **metadata)


def slip_marker_sample(pads):
    """Project fixed marker IDs from the current gel surface without rendering.

    These are ideal optical observations in pixels, before TacEx adds noise,
    dropout and shuffling. Read the converged gel directly because the render
    buffers are stale between L1 wrist captures. A sample never steps the
    sensor, draws random numbers, or changes attachment targets.
    """
    import torch

    pixels, valid = [], []
    for pad in pads:
        model = pad.sensor.marker_motion_simulator.marker_motion_sim
        # Use the same camera, barycentric marker weights and projection as TacEx.
        gel_xyz = np.asarray(pad._gel_geometry().positions().view()).reshape(-1, 3)
        vertices = torch.as_tensor(gel_xyz, dtype=torch.float64,
                                   device=model.reference_surface_vertices_camera.device)
        camera_xyz = model.transform_world_to_camera_frame(vertices[model.vertices_on_surface])
        reference_xyz = model.reference_surface_vertices_camera
        vertices_by_time = torch.stack((reference_xyz, camera_xyz))
        marker_xyz = (vertices_by_time[:, model.marker_surf_idx].cpu().numpy()
                      * model.marker_weight[None, ..., None]).sum(axis=2)
        uv = np.stack([model.gen_marker_uv(points) for points in marker_xyz])
        visible = (np.isfinite(uv).all(axis=-1) & (marker_xyz[..., 2] > 0)
                   & (uv[..., 0] > 0) & (uv[..., 0] < model.tactile_img_width)
                   & (uv[..., 1] > 0) & (uv[..., 1] < model.tactile_img_height))
        pixels.append(uv.astype(np.float32))
        valid.append(visible)
    return dict(slip_marker_uv_px=np.stack(pixels), slip_marker_valid=np.stack(valid))
