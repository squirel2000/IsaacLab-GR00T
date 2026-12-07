"""Opt-in diagnosis sinks. Never return diagnostic ground truth to the controller."""
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation


def serial(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def write_json(path, value):
    Path(path).write_text(json.dumps(value, default=serial, indent=2))


def project(point, cap):
    """World -> ROS camera pixels; behind-camera points are never inside."""
    p = Rotation.from_quat(np.asarray(cap['left_quat_w_ros'])[[1, 2, 3, 0]]).inv().apply(
        np.asarray(point) - cap['left_pos_w'])
    uv = (cap['left_K'] @ p)[:2] / p[2] if p[2] != 0 else np.array([np.nan, np.nan])
    h, w = cap['left_rgb'].shape[:2]
    return {'uv': uv.tolist(), 'depth_m': float(p[2]),
            'inside': bool(p[2] > 0 and 0 <= uv[0] < w and 0 <= uv[1] < h)}


def dump_perception(directory, index, cap, depth, details, backend, context):
    from PIL import Image
    root = Path(directory) / str(context['seed']) / f'call_{index:03d}'
    root.mkdir(parents=True, exist_ok=True)
    Image.fromarray(cap['left_rgb']).save(root / 'left.png')
    np.savez_compressed(root / 'capture.npz', **cap, noisy_depth=depth)
    # This entire function is called only by the new debug flag.
    robot = backend.env.scene['robot']
    ids = [i for i, name in enumerate(robot.body_names) if name.startswith('L_')]
    hand = robot.data.body_pos_w[0, ids].detach().cpu().numpy()
    hand_pixels = [project(p, cap) for p in hand]
    mug = project(cap['gt_mug_pos_w'], cap)
    body_center = project(np.asarray(cap['gt_mug_pos_w']) + [0, 0, 0.04], cap)
    for detail in details:
        mask = detail.pop('mask')
        if mask is not None:
            Image.fromarray(mask.astype('uint8') * 255).save(root / (detail['object'] + '_mask.png'))
    write_json(root / 'details.json', {'context': context, 'objects': details, 'gt_mug_pixel': mug,
        'gt_mug_body_center_pixel': body_center,
        'left_link_names': [robot.body_names[i] for i in ids], 'left_link_pixels': hand_pixels,
        'overlap_note': 'Link projections are geometric proxies, not visible hand segmentation; inspect RGB/depth.'})


class PickTrace:
    """Sample existing simulator state at ~10 Hz, without stepping or rendering."""
    def __init__(self, directory, backend, api):
        self.directory, self.backend, self.api = Path(directory), backend, api
        self.context = {}
        self.stage = 'inactive'
        self.tick = 0
        self.active = False
        self.last_action = None

    def begin(self, seed, dr):
        self.context = {'seed': seed, 'dr': dr}
        self.last_action = None
        self.tick = 0
        self.active = False

    def mark(self, stage, active=True):
        self.stage, self.active = stage, active
        if active:
            if 'physics' not in self.context:
                physics = {}
                for name in ('mug', 'mug_mat', 'bottle'):
                    view = self.backend.env.scene[name].root_physx_view
                    physics[name] = {}
                    for field, method in [('mass', 'get_masses'), ('material', 'get_material_properties')]:
                        try:
                            physics[name][field] = getattr(view, method)().detach().cpu().numpy()
                        except (AttributeError, RuntimeError) as exc:
                            physics[name][field + '_unavailable'] = str(exc)
                self.context['physics'] = physics
                self.context['actual_idle_action'] = self.backend.idle_action
            self.sample(force=True)

    def sample(self, force=False, action=None):
        if not self.active:
            return
        if action is not None:
            self.last_action = np.asarray(action).copy()
        if not force:
            self.tick += 1
        dt = float(self.backend.env.step_dt)
        if not force and self.tick % max(1, round(0.1 / dt)):
            return
        from openarm_agent.perception.pose import yaw_deg
        from openarm_agent.rl_grasp.rewards import relative_pose
        data = self.api._obs_data()
        robot = self.backend.env.scene['robot']
        ids = [i for i, n in enumerate(robot.joint_names) if n.startswith('L_')]
        rel_pos, rel_quat = relative_pose(data['left_eef_pos'], data['left_eef_quat'], data['mug_pos'], data['mug_quat'])
        direction = Rotation.from_quat(np.asarray(data['mug_quat'])[[1, 2, 3, 0]]).apply([0, 1, 0])
        base_q = robot.data.root_quat_w[0].detach().cpu().numpy()
        direction = Rotation.from_quat(base_q[[1, 2, 3, 0]]).inv().apply(direction)
        row = {'applied_action': self.last_action,
               'all_joint_names': list(robot.joint_names),
               'all_joint_pos': robot.data.joint_pos[0].detach().cpu().numpy(),
               'all_joint_targets': robot.data.joint_pos_target[0].detach().cpu().numpy(),
               'all_joint_limits': robot.data.soft_joint_pos_limits[0].detach().cpu().numpy(),
               'all_joint_hard_limits': robot.data.joint_pos_limits[0].detach().cpu().numpy(),
               'handle_yaw_robot_deg': float(np.degrees(np.arctan2(direction[1], direction[0]))),
               'tick': self.tick, 'sim_elapsed_s': self.tick * dt, 'stage': self.stage, **self.context,
               'poses': {k: v for k, v in data.items() if k.endswith(('_pos', '_quat'))},
               'relative_pos': rel_pos, 'relative_quat': rel_quat,
               'joint_names': [robot.joint_names[i] for i in ids],
               'joint_pos': robot.data.joint_pos[0, ids].detach().cpu().numpy(),
               'joint_targets': robot.data.joint_pos_target[0, ids].detach().cpu().numpy(),
               'mug_mat_mm': float(np.linalg.norm(np.asarray(data['mug_pos'])[:2] - np.asarray(data['mat_pos'])[:2])*1000),
               'mug_yaw_deg': yaw_deg(data['mug_quat']), 'status': self.api.check_quiet()}
        root = self.directory / str(self.context['seed'])
        root.mkdir(parents=True, exist_ok=True)
        with (root / 'trace.jsonl').open('a') as f:
            f.write(json.dumps(row, default=serial) + '\n')
        if force or self.tick % max(1, round(0.5 / dt)) == 0:
            from PIL import Image
            Image.fromarray(self.backend.image('rgb_image').astype('uint8')).save(root / f'{self.tick:05d}_head.png')
            Image.fromarray(self.backend.image('wrist_L_image').astype('uint8')).save(root / f'{self.tick:05d}_wrist.png')
