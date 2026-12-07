"""Port of the S8 DR/noise hooks for the v5.1 collection worker."""
import inspect
import numpy as np
from scipy.spatial.transform import Rotation
from hdmi_skill.common import write

class Runtime:
    def __init__(self, row, config, noise, out):
        self.row, self.config, self.noise, self.out = row, config, noise, out

    @staticmethod
    def patch(obj, name, replacement):
        # The isolated worker owns this module for one episode.
        setattr(obj, name, replacement)

    def install(self):
        import fh_diag_log
        if not self.row['dr_enabled'] and not self.noise.enabled: return
        if self.row['dr_enabled']:
            from envs.utils.actor import ActorManager
            original = ActorManager.add_from_usd_file
            signature = inspect.signature(original)
            def add(manager, *args, **kwargs):
                bound = signature.bind(manager, *args, **kwargs); bound.apply_defaults()
                if bound.arguments['name'] == 'prism':
                    bound.arguments['density'] *= self.row['mass_scale']
                return original(*bound.args, **bound.kwargs)
            self.patch(ActorManager, 'add_from_usd_file', add)
            reset = ActorManager._reset_idx
            def reset_actors(manager, *args, **kwargs):
                result = reset(manager, *args, **kwargs)
                slot = manager.actors['slot']
                if slot.motion_type != 'kinematic': raise RuntimeError('fixture must remain kinematic')
                pose = slot.get_pose()
                R = pose.R @ Rotation.from_euler('z', self.row['socket_yaw_deg'], degrees=True).as_matrix()
                p = pose.p + pose.R @ np.r_[np.array(self.row['socket_xy_mm'])/1000, 0.]
                slot.set_pose(type(pose)(p, np.roll(Rotation.from_matrix(R).as_quat(), 1)))
                write(self.out/'dr_applied.json', dict(mass_scale=self.row['mass_scale'], socket_applied=True,
                       offset_and_tilt='frozen start-vector flags', fixtures='kinematic'))
                return result
            self.patch(ActorManager, '_reset_idx', reset_actors)
        if self.noise.enabled:
            # Per-side/per-tick noise is shared across repeated reads, including tare.
            from envs.sensors.tactile import VisualTactileSensor as Tactile
            from envs._base_task import BaseTask
            step = BaseTask._step
            self.current_tick = 0
            def advance(task, *args, **kwargs):
                self.current_tick = int(task.step_count)+1
                return step(task, *args, **kwargs)
            self.patch(BaseTask, "_step", advance)
            original_wrench = Tactile.get_attachment_wrench
            cache = {}
            def wrench(sensor, tared=True):
                f, m = original_wrench(sensor, tared=tared)
                tick = self.current_tick
                key = id(sensor)
                if key not in cache or cache[key][0] != tick:
                    cache[key] = (tick, self.noise.gaussian(np.zeros(3), self.config['force_sigma_N']),
                                  self.noise.gaussian(np.zeros(3), self.config['torque_sigma_Nm']))
                _, df, dm = cache[key]
                return np.asarray(f)+df, np.asarray(m)+dm
            self.patch(Tactile, 'get_attachment_wrench', wrench)
            # Both short-name and package imports refer to these same modules in the harness.
            import vision_rel_pose as VR
            original_camera = VR.Camera.__init__
            def camera(camera, rgb, depth, intrinsics, world_from_camera):
                original_camera(camera, self.noise.image(rgb), depth, intrinsics, world_from_camera)
            self.patch(VR.Camera, '__init__', camera)
            original_marker = fh_diag_log.slip_marker_sample
            marker_cache = {}
            def markers(pads):
                key = tuple(id(p) for p in pads)
                if key not in marker_cache or marker_cache[key][0] != self.current_tick:
                    sample = original_marker(pads)
                    sample['slip_marker_uv_px'] = self.noise.gaussian(sample['slip_marker_uv_px'],
                                                                    self.config['tactile_marker_sigma_px'])
                    marker_cache[key] = (self.current_tick, sample)
                return {k: np.array(v, copy=True) for k,v in marker_cache[key][1].items()}
            self.patch(fh_diag_log, 'slip_marker_sample', markers)

