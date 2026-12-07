"""Recorder-owned IPC -> optical buffers; no SensorBase update/getter calls.

The height image is a perspective z-buffer of the current gel surface, not a
held sensor-camera image. All TacEx functions run on detached recorder objects.
"""
import copy
from pathlib import Path
import types
from types import SimpleNamespace as NS

import numpy as np
import torch

from . import SIDES, TACTILE_HZ


def detached(value):
    if isinstance(value, torch.Tensor):
        return value.detach().clone()
    return copy.deepcopy(value)


def depth_image(xyz, faces, project, width, height, far):
    """Rasterize original surface triangles, perspective-correct nearest Z (m)."""
    uv = project(xyz)
    depth = np.full((height, width), far, dtype=np.float64)
    for ids in faces:
        ids = np.asarray(ids, dtype=int)
        pts, z = uv[ids], xyz[ids, 2]
        if not np.isfinite(pts).all() or np.any(z <= 0):
            continue
        lo = np.maximum(np.floor(pts.min(0)).astype(int), 0)
        hi = np.minimum(np.ceil(pts.max(0)).astype(int), [width - 1, height - 1])
        if np.any(hi < lo):
            continue
        x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        a, b, c = pts
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / den
        v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / den
        w = 1 - u - v
        inside = (u >= -1e-9) & (v >= -1e-9) & (w >= -1e-9)
        inv_z = u / z[0] + v / z[1] + w / z[2]
        candidate = np.full_like(inv_z, far)
        np.divide(1., inv_z, out=candidate, where=inside & (inv_z > 0))
        view = depth[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
        np.minimum(view, candidate, out=view)
    return depth


class PrivateTorch:
    """Reuse marker drawing with deterministic brightness; never consume RNG."""
    def __getattr__(self, name):
        return getattr(torch, name)

    def rand_like(self, value):
        return torch.zeros_like(value)


def private_draw(wrapper):
    function = type(wrapper).draw_markers
    namespace = dict(function.__globals__)
    namespace['torch'] = PrivateTorch()
    copied = types.FunctionType(function.__code__, namespace, function.__name__,
                                function.__defaults__, function.__closure__)
    copied.__kwdefaults__ = function.__kwdefaults__
    return types.MethodType(copied, wrapper)


class OpticalCopy:
    def __init__(self, sensor, *, compare_reference=False):
        if type(sensor.optical_simulator._taxim).__name__ != 'TaximTorch':
            raise RuntimeError('A5 requires frozen TaximTorch backend; no stale fallback')
        # A namespace avoids SensorBase constructors/destructors and subscriptions.
        self.sensor = NS(cfg=copy.deepcopy(sensor.cfg), _num_envs=1,
                         _data=NS(output={}))
        opt = sensor.optical_simulator
        self.optical = NS(cfg=copy.deepcopy(opt.cfg), _device=opt._device,
                          sensor=self.sensor,
                          tactile_rgb_img=torch.empty_like(opt.tactile_rgb_img))
        # Reconstruct calibration and shape caches: deepcopy of lru_cache closures
        # would retain references to the skill's renderer instance.
        self.optical._taxim = type(opt._taxim)(calib_folder=Path(opt.cfg.calib_folder_path),
            params=copy.deepcopy(opt.cfg.taxim_parameters), device=opt._device)
        self.render = types.MethodType(type(opt).optical_simulation, self.optical)
        marker = sensor.marker_motion_simulator
        self.marker = NS(cfg=copy.deepcopy(marker.cfg), _device=marker._device)
        self.marker.draw_markers = private_draw(self.marker_wrapper(marker))
        self.sensor.marker_motion_simulator = self.marker
        self.composite = types.MethodType(type(sensor)._update_marker_rgb, self.sensor)
        self.as_uint8 = type(sensor)._as_uint8_rgb
        self.compare_reference = compare_reference
        self.reference_key = None
        self.reference_depth = None
        self.reference_images = None

    @staticmethod
    def marker_wrapper(marker):
        # draw_markers reads only cfg/_device and the class's immutable patch table.
        wrapper = object.__new__(type(marker))
        wrapper.cfg = copy.deepcopy(marker.cfg)
        wrapper._device = marker._device
        return wrapper

    def sample(self, pad):
        live = pad.sensor.marker_motion_simulator.marker_motion_sim
        # Freeze the complete projection model and attachment pose at this tick.
        model = object.__new__(type(live))
        external = {'gelpad_obj', 'camera', 'scene', 'uipc_sim'}
        model.__dict__.update({name: detached(value) for name, value in vars(live).items()
                               if name not in external})
        positions = np.array(pad._gel_geometry().positions().view(), copy=True).reshape(-1, 3)
        vertices = torch.as_tensor(positions, dtype=live.reference_surface_vertices_camera.dtype,
                                   device=live.reference_surface_vertices_camera.device)
        attachment = live.gelpad_obj.constraint
        model.gelpad_obj = NS(_data=NS(nodal_pos_w=vertices), constraint=NS(
            attachment_offsets=detached(attachment.attachment_offsets),
            aim_positions=detached(attachment.aim_positions)))
        xyz = model.transform_world_to_camera_frame(vertices[model.vertices_on_surface])
        ref = model.reference_surface_vertices_camera
        marker_xyz = (torch.stack((ref, xyz))[:, model.marker_surf_idx].cpu().numpy()
                      * model.marker_weight[None, ..., None]).sum(axis=2)
        uv = np.stack([model.gen_marker_uv(p) for p in marker_xyz]).astype(np.float32)
        if not np.isfinite(uv).all():
            raise ValueError("nonfinite A5 marker projection")
        h, w = self.optical.tactile_rgb_img.shape[1:3]
        # Surface faces contain global gel vertex IDs, as in the frozen model.
        local = np.full(len(vertices), -1, dtype=int)
        local[model.vertices_on_surface] = np.arange(len(model.vertices_on_surface))
        faces = local[np.asarray(model.faces_on_surfaces)]
        if np.any(faces < 0):
            raise ValueError("A5 surface topology mismatch")

        # v5.1 calibrates the camera pose and unloaded FEM surface together.
        # Subtract its depth at each pixel so a nominal camera/gel distance
        # cannot clip real indentation to zero. Inf marks uncovered pixels.
        reference = ref.cpu().numpy()
        key = (reference.tobytes(), faces.tobytes(), model.marker_surf_idx.tobytes(),
               model.marker_weight.tobytes(), model.camera_intrinsic.tobytes())
        if key != self.reference_key:
            rest_depth = depth_image(reference, faces, model.gen_marker_uv, w, h, np.inf)
            if not np.isfinite(rest_depth).any():
                raise ValueError("A5 reference gel outside optical field")
            if self.compare_reference:
                rest_uv = np.stack((uv[0], uv[0]))
                self.reference_images = self.render_images(np.zeros((h, w)), rest_uv)
            self.reference_depth = rest_depth
            self.reference_key = key

        depth = depth_image(xyz.cpu().numpy(), faces, model.gen_marker_uv, w, h, np.inf)
        overlap = np.isfinite(depth) & np.isfinite(self.reference_depth)
        if not overlap.any():
            raise ValueError("A5 current gel outside optical field")
        displacement = np.zeros_like(depth)
        np.subtract(depth, self.reference_depth, out=displacement, where=overlap)
        gel_height = self.sensor.cfg.gelpad_dimensions.height
        height_mm = np.clip(displacement, -gel_height, 0) * 1000.
        marker_rgb, optical_rgb = self.render_images(height_mm, uv)
        result = dict(rgb_marker=marker_rgb)
        if self.reference_images is not None:
            result["reference_difference_dn"] = [
                float(np.abs(image.astype(np.int16) - rest).mean())
                for image, rest in zip((marker_rgb, optical_rgb), self.reference_images, strict=True)
            ]
        return result

    def render_images(self, height_mm, uv):
        output = self.sensor._data.output
        output["height_map"] = torch.as_tensor(height_mm[None], dtype=torch.float32,
                                               device=self.optical.tactile_rgb_img.device)
        self.sensor._indentation_depth = -output["height_map"].amin((1, 2))
        output["tactile_rgb"] = self.as_uint8(self.render())
        output["marker_motion"] = torch.as_tensor(uv[None], device=output["tactile_rgb"].device)
        output["marker_rgb"] = torch.empty_like(output["tactile_rgb"])
        self.composite()
        marker_rgb = output["marker_rgb"][0].detach().cpu().numpy().copy()
        optical_rgb = (output["tactile_rgb"][0].detach().cpu().numpy().copy()
                       if self.compare_reference else None)
        return marker_rgb, optical_rgb


class RecorderTactile:
    def __init__(self, *, compare_reference=False):
        self.compare_reference = compare_reference
        self.copies = {}
        self.images = {}
        self.source_tick = -1

    def sample(self, task, tick, dt):
        if self.source_tick >= 0 and tick - self.source_tick < round(1 / (TACTILE_HZ * dt)):
            return
        images = {}
        for side in SIDES:
            pad = task._tactile_manager.tactiles[f"{side}_tactile"]
            if side not in self.copies:
                self.copies[side] = OpticalCopy(pad.sensor, compare_reference=self.compare_reference)
            images[side] = self.copies[side].sample(pad)
        self.images = images
        self.source_tick = tick
