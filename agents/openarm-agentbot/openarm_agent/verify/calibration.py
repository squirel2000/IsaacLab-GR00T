"""M1-3 phase A observers and deliberate calibration perturbations. No verifier decisions."""
import copy
import json
from pathlib import Path

import numpy as np

from openarm_agent.diag.diagnostics import serial


# Fixed scene geometry prior; never obtained from a GT capture field.
TABLE_HEIGHT_M = 0.600
SHAPE_KEYS = ('z_extent_m', 'z_top_above_table_m', 'xy_pca_ratio', 'xy_major_length_m',
              'circle_rms_m', 'circle_inlier_fraction', 'top15_fraction',
              'mask_pixel_count', 'bbox_aspect_ratio', 'robust_xy_m', 'shape_n_points')


def shape_features(points, mask):
    """Observer-only features of MAD-filtered world mask points; no simulator inputs.

    Circle residual is RMS over all filtered points, with a fixed 5 mm inlier band.
    Robust centre is the coordinate median, not an occlusion-corrected centre.
    """
    from openarm_agent.perception import pose as P
    out = dict.fromkeys(SHAPE_KEYS)
    v, u = np.nonzero(mask)
    out['mask_pixel_count'] = int(len(u))
    if len(u):
        out['bbox_aspect_ratio'] = float((u.max()-u.min()+1)/(v.max()-v.min()+1))
    pts = np.asarray(points, float)
    pts = P.robust_inliers(pts[np.isfinite(pts).all(axis=1)])
    out['shape_n_points'] = int(len(pts))
    if len(pts) < 20:
        return out
    z2, z98 = np.percentile(pts[:, 2], [2, 98])
    xy = pts[:, :2]
    eigenvalues, axes = np.linalg.eigh(np.cov(xy, rowvar=False))
    major = (xy - np.median(xy, axis=0)) @ axes[:, -1]
    center, radius, _ = P.fit_circle_xy(pts)
    residual = np.abs(np.linalg.norm(xy-center, axis=1)-radius)
    out.update(z_extent_m=float(z98-z2), z_top_above_table_m=float(z98-TABLE_HEIGHT_M),
               xy_pca_ratio=float(np.sqrt(eigenvalues[-1]/max(eigenvalues[0], 1e-12))),
               xy_major_length_m=float(np.diff(np.percentile(major, [5, 95]))[0]),
               circle_rms_m=float(np.sqrt(np.mean(residual**2))),
               circle_inlier_fraction=float(np.mean(residual <= .005)),
               top15_fraction=float(np.mean(np.abs(pts[:, 2]-z98) <= .015)),
               robust_xy_m=np.median(xy, axis=0).tolist())
    return out


def calibration_args(log_dir, offset, tip, inject=None):
    if (offset is not None or tip) and not log_dir:
        raise ValueError('calibration flags require --verifier_log')
    if tip and not inject:
        raise ValueError('--calib_tip requires --inject')
    if offset is None:
        return None
    values = np.asarray([float(v) for v in offset.split(',')])
    if values.shape != (2,) or not np.isfinite(values).all():
        raise ValueError('--calib_pick_offset requires finite dx,dy in metres')
    return values.tolist()


class VerifierLog:
    """Append-only observer. Its methods return nothing; GT is only serialized under gt.

    Extra head captures use a separate LivePerception clone, including RNG, reference
    geometry and events. The controller's estimate and flags are never modified.
    """
    def __init__(self, directory, api, live, seed, arm):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.api, self.live = api, live
        self.context = {'seed': seed, 'arm': arm}
        self.latest = None
        self.pre_top = None
        self.seen = set()
        self.capture_index = 0
        self.stage = 'initial'
        self.reference_mat_xy = None
        self.reference_mat_source = None
        if live is not None and 'mug_mat' in live.centres:
            bias = np.asarray((live.cal or {}).get('mug_mat', {}).get('bias_xy_m', [0, 0]))
            self.reference_mat_xy = np.asarray(live.centres['mug_mat']).copy() - bias
            self.reference_mat_source = {'stage': 'existing_live_cache', 'capture_id': None}

    def append(self, filename, row):
        with (self.root / filename).open('a') as f:
            f.write(json.dumps({**self.context, **row}, default=serial, allow_nan=False) + '\n')

    def observe_capture(self, rows, call):
        # Explicit allowlist: raw LivePerception rows also contain legacy GT fields.
        objects = {}
        for row in rows:
            name = row['object']
            bias = np.asarray((self.live.cal or {}).get(name, {}).get('bias_xy_m', [0, 0]))
            xy = np.asarray(row['est_xy']) - bias if 'est_xy' in row else None
            objects[name] = {k: row.get(k) for k in ('radius', 'z_top', 'n_points', 'ok', 'prompt', 'sam3_found', *SHAPE_KEYS)}
            objects[name]['xy'] = xy
            if objects[name].get('robust_xy_m') is not None:
                objects[name]['robust_xy_m'] = np.asarray(objects[name]['robust_xy_m']) - bias
        mug, mat = objects.get('mug', {}), objects.get('mug_mat', {})
        distance = (float(np.linalg.norm(mug['xy'] - mat['xy']))
                    if mug.get('xy') is not None and mat.get('xy') is not None else None)
        if self.reference_mat_xy is None and self.stage == 'reset_estimate' and mat.get('xy') is not None:
            self.reference_mat_xy = np.asarray(mat['xy']).copy()
            self.reference_mat_source = {'stage': self.stage, 'capture_id': self.capture_index, 'live_call': call}
        reference_distance = (float(np.linalg.norm(mug['xy'] - self.reference_mat_xy))
                              if mug.get('xy') is not None and self.reference_mat_xy is not None else None)
        self.latest = {'capture_id': self.capture_index, 'stage': self.stage, 'camera': 'head',
                       'objects': objects, 'mug_mat_xy_m': reference_distance,
                       'mug_mat_same_capture_xy_m': distance, 'reference_mat_xy_m': self.reference_mat_xy,
                       'reference_mat_source': self.reference_mat_source,
                       'mug_z_top_rise_m': (mug['z_top'] - self.pre_top
                           if mug.get('z_top') is not None and self.pre_top is not None else None)}
        # GT is emitted in a separate diagnostic namespace and never copied into candidates.
        gt = {r['object']: {k: r[k] for k in ('gt_xy', 'gt_z') if k in r} for r in rows}
        self.append('captures.jsonl', {'stage': self.stage, 'capture': self.latest, 'gt': gt})
        self.capture_index += 1

    def capture(self, stage):
        self.stage = stage
        if self.live is None:
            return
        diagnostic = copy.copy(self.live)
        for name in ('rng', 'centres', 'geometry', 'events', 'debug_context'):
            setattr(diagnostic, name, copy.deepcopy(getattr(self.live, name)))
        diagnostic.debug_perception = None
        diagnostic.audit_dir = None
        diagnostic.verifier_observer = self.observe_capture
        _, cap = diagnostic.raw()
        if stage in ("pre_pick", "post_lift"):
            from PIL import Image
            image_dir = self.root / "head_captures"
            image_dir.mkdir(exist_ok=True)
            Image.fromarray(cap["left_rgb"]).save(image_dir / f"{self.context['seed']}_{stage}_{self.capture_index-1:04d}.png")
        if stage == 'pre_pick':
            self.pre_top = self.latest['objects'].get('mug', {}).get('z_top')

    def gate(self, tools, gate, stage, capture=False, reached=True):
        self.stage = stage
        if capture:
            self.capture(stage)
        api = self.api
        robot = api.backend.env.scene['robot']
        ids = [i for i, n in enumerate(robot.joint_names) if n.startswith('L_')]
        pos = robot.data.joint_pos[0, ids].detach().cpu().numpy()
        targets = robot.data.joint_pos_target[0, ids].detach().cpu().numpy()
        eef = api.hand_pose('left')['measured_pos']
        monitor = getattr(tools, '_calib_monitor', None)
        lift = next((e for e in reversed(tools.fix_events) if e['event'] == 'proprio_lift'), None)
        candidate = {'proprio': {'joint_names': [robot.joint_names[i] for i in ids],
            'joint_pos_rad': pos, 'joint_targets_rad': targets, 'gap_rad': targets - pos,
            'grasp_active': bool(api.poses.get('left_grasp_active')), 'eef_pos_m': eef,
            'closure_z_m': getattr(monitor, 'closure_z', None), 'lift': lift}, 'perception': self.latest}
        c = api.check_quiet()
        dz = c['mug_dz_m'] - getattr(tools, '_dz0', 0.)
        gt = {'holding': bool(dz >= .020 and c['mug_tilt_deg'] <= 30.),
              'upright': bool(c['mug_tilt_deg'] <= 30.), 'placed': bool(c['subtask']['mug_placed']),
              'mug_rise_m': dz, 'mug_tilt_deg': c['mug_tilt_deg'], 'status': c}
        self.append('gates.jsonl', {'gate': gate, 'stage': stage, 'decision_reached': reached,
                                  'candidate': candidate, 'gt': gt})
        if reached:
            self.seen.add(gate)

    def finish(self, tools):
        # Failed picks cannot reach place/pour. Record explicit counterfactual snapshots,
        # never pretend the decision executed. Offline analysis reports these separately.
        self.capture('final_snapshot')
        for gate in ('G1', 'G2', 'G3', 'G4', 'G5', 'G6'):
            if gate not in self.seen:
                self.gate(tools, gate, 'not_reached_final', reached=False)


def tip_mug(api, backend, seed):
    """Calibration intervention only: horizontal mug, deterministic random world yaw."""
    import torch
    from scipy.spatial.transform import Rotation

    from openarm_agent.runtime import quat
    obj = backend.env.scene['mug']
    pose = obj.data.root_state_w[:, :7].clone()
    yaw = float(np.random.default_rng(40_000 + seed).uniform(-180, 180))
    q0 = pose[0, 3:7].detach().cpu().numpy()
    q = (Rotation.from_euler('z', yaw, degrees=True) * Rotation.from_euler('x', 90, degrees=True)
         * quat.to_rotation(q0))
    pose[0, 2] += .06  # settle under gravity rather than initialize through the tabletop
    pose[0, 3:7] = torch.as_tensor(quat.from_rotation(q), dtype=pose.dtype, device=pose.device)
    obj.write_root_pose_to_sim(pose)
    obj.write_root_velocity_to_sim(torch.zeros((1, 6), dtype=pose.dtype, device=pose.device))
    for _ in range(90):
        backend.step(backend.idle_action)
        api.log.frame(backend.image('rgb_image'))
    return {'yaw_deg': yaw, 'settle_steps': 90}


def deploy_diagnostic(api, gate, stage, verdict, inputs):
    """Write-only diagnostic boundary. Nothing returned to a controller."""
    import json
    from openarm_agent.runtime.robo_api import tilt_deg
    from utils.trajectory_player import TrajectoryPlayer
    from openarm_agent.runtime.run_log import to_jsonable
    data = TrajectoryPlayer.extract_task_specific_obs_data(api.backend.obs)
    z = float(data['mug_pos'][2])
    if stage == 'pre_pick':
        api._deploy_diag_pick_z = z
    rise = z - getattr(api, '_deploy_diag_pick_z', api._initial_obj_z['mug'])
    tilt = tilt_deg(data['mug_quat'])
    diag = dict(holding=bool(rise >= .020 and tilt <= 30), upright=bool(tilt <= 30),
                placed=bool(api.backend.subtask_terms()['mug_placed']),
                mug_rise_m=rise, mug_tilt_deg=tilt)
    record = to_jsonable(dict(gate=gate, stage=stage, verdict=verdict, inputs=inputs, diag=diag,
                             decision_source='perception_proprio_only'))
    api.log.call('deploy_verifier', {'gate': gate, 'stage': stage}, record, 0)
    print('[DEP_VERIFY] ' + json.dumps(record), flush=True)
