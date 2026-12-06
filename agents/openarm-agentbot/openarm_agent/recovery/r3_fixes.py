"""R3-F deployable geometry and pre-closure pick monitoring. No object-state reads."""
import numpy as np

from openarm_agent.runtime.errors import Blocked, NotExecuted


def fallback_consistency(estimate, radius, centres, max_distance=.060):
    """Reject an implausible cup body, including a nearby bottle support disc."""
    if not estimate.get('ok'):
        return 'no_fit'
    xy = np.asarray(estimate['xy'], float)
    r = float(estimate.get('radius', np.nan))
    if not np.isfinite(xy).all() or not np.isfinite(r):
        return 'nonfinite_fit'
    if abs(r - radius) > .008:
        return 'radius'
    if not centres or min(np.linalg.norm(xy - np.asarray(c)[:2]) for c in centres) > max_distance:
        return 'centre'
    return None


def clearance_target(hand, camera, mug, extra=False):
    """Lift and retreat sideways out of the camera-to-mug ray, away from the bottle side."""
    hand, camera, mug = map(lambda p: np.asarray(p, float), (hand, camera, mug))
    if not np.isfinite(np.r_[hand, camera, mug]).all():
        raise ValueError('nonfinite clearance geometry')
    ray = mug - camera
    side = np.cross(ray, [0., 0., 1.])
    if np.linalg.norm(side) < 1e-6:
        side = np.array([-1., 1., 0.])
    side /= np.linalg.norm(side)
    if np.dot(side, [-1., 1., 0.]) < 0:
        side = -side
    return hand + (.04 if extra else .08) * side + [0, 0, .02 if extra else .06]


def rotated_grasp(pose, yaw_deg=30.):
    """Alternative approach around the perceived mug's own axis; centre is unchanged."""
    from scipy.spatial.transform import Rotation
    q = np.asarray(pose['quat'], float)
    rot = Rotation.from_quat(q[[1, 2, 3, 0]]) * Rotation.from_euler('z', yaw_deg, degrees=True)
    return {**pose, 'pos': np.asarray(pose['pos'], float).copy(), 'quat': rot.as_quat()[[3, 0, 1, 2]]}


def reach_status(command, measured, joints, limits):
    """Only commanded target, FK and measured arm joints against calibrated hard limits.

    Blocks on tracking error only. Wrist joints routinely sit within 2 deg of a limit on good grasps
    (R3-F held-out: 20/100 first approaches, all with <= 3.2 mm error), so the margin is logged, not gated.
    15 mm: first-approach errors seen were <= 3.2 mm on 3450-3499 and 9.8/10.9 mm on 3527 (base succeeded), while real
    reach failures were >= 20.5 mm (3445/3505/3510); only 3527 R2 of all 300 evaluated episodes falls in 10-15 mm."""
    command, measured, joints, limits = map(np.asarray, (command, measured, joints, limits))
    error = float(np.linalg.norm(command - measured))
    margin = float(np.min(np.minimum(joints - limits[:, 0], limits[:, 1] - joints)))
    finite = np.isfinite(np.r_[command, measured, joints, limits.ravel()]).all()
    return {'blocked': bool(not finite or error > .015),
            'pos_err_mm': error * 1000, 'min_limit_margin_deg': float(np.rad2deg(margin)),
            'joint_pos_rad': joints.tolist(), 'command_pos': command.tolist(), 'measured_pos': measured.tolist()}


def closure_indices(actions, left_finger_ids):
    """Locate the scripted closing segment from hand commands, before any residual is applied."""
    fingers = np.asarray(actions)[:, 14 + np.asarray(left_finger_ids, int)]
    changed = np.flatnonzero(np.any(np.abs(np.diff(fingers, axis=0)) > 1e-7, axis=1)) + 1
    if not len(changed):
        raise ValueError('pick trajectory has no finger closing segment')
    return int(changed[0]), int(changed[-1])


class ReachBlocked(NotExecuted):
    legacy_kind = "openarm_agent.recovery.r3_fixes.ReachBlocked"
    pass


class LiftIncomplete(Blocked):
    legacy_kind = "openarm_agent.recovery.r3_fixes.LiftIncomplete"
    pass


class PickMonitor:
    def __init__(self, api, guard=False, events=None):
        self.api, self.guard = api, guard
        self.events = events if events is not None else []
        self.closure_z = None

    def prepare(self, actions):
        names = list(self.api.backend.env.action_manager._terms['arm_action_cfg'].cfg.hand_joint_names)
        self.start, self.end = closure_indices(actions, [i for i, n in enumerate(names) if n.startswith('L_')])

    def gate_residual(self, index, residual):
        # R2 may request up to 0.2 rad of finger closure during approach. Hold the scripted open pattern
        # until its pre-closure guard has passed; the actor's last-residual observation uses this applied value.
        if self.guard and index < self.start:
            residual = np.asarray(residual).copy()
            residual[6:8] = 0.
        return residual

    def before_step(self, index, command):
        if index == self.start and self.guard:
            robot = self.api.backend.env.scene['robot']
            ids = [i for i, n in enumerate(robot.joint_names) if n.startswith('openarm_left_joint')]
            if not ids:
                raise RuntimeError('reach_guard: no left arm joints')
            status = reach_status(command[:3], self.api.hand_pose('left')['measured_pos'],
                                  robot.data.joint_pos[0, ids].detach().cpu().numpy(),
                                  robot.data.joint_pos_limits[0, ids].detach().cpu().numpy())
            status['joint_names'] = [robot.joint_names[i] for i in ids]
            status['hard_limits_rad'] = robot.data.joint_pos_limits[0, ids].detach().cpu().numpy().tolist()
            if hasattr(self.api, 'show'):
                status['head_image'] = self.api.show('head')['path']
                status['wrist_image'] = self.api.show('wrist_L')['path']
            self.events.append({'event': 'reach_guard', **status})
            self.api.log.call('reach_guard', {}, status, 0)
            if status['blocked']:
                # Reset commands to achieved FK, so opening/backing off cannot drive toward the rejected target.
                pose = self.api.hand_pose('left')
                self.api.poses.update(left_eef_pos=np.asarray(pose['measured_pos']).copy(),
                                      left_eef_quat=np.asarray(pose['measured_quat']).copy())
                raise ReachBlocked('reach_guard rejected pre-closure target')
        if index == self.end:
            self.closure_z = float(self.api.hand_pose('left')['measured_pos'][2])
            self.events.append({'event': 'closure', 'eef_z_m': self.closure_z})

    def finish_lift(self, lift_m=.03):
        if self.closure_z is None:
            raise RuntimeError('proprio_lift: closure FK was not recorded')
        target_z = self.closure_z + lift_m
        moves = 0
        command_z = target_z + .002
        for _ in range(4):
            pose = self.api.hand_pose('left')
            if pose['measured_pos'][2] >= target_z:
                break
            target = np.asarray(pose['measured_pos'], float).copy()
            target[2] = min(command_z, target_z + .010)
            self.api.move_hand('left', {'pos': target, 'quat': pose['measured_quat']})
            moves += 1
            achieved = float(self.api.hand_pose('left')['measured_pos'][2])
            command_z += max(0., target_z - achieved) + .001
        measured_z = float(self.api.hand_pose('left')['measured_pos'][2])
        event = {'event': 'proprio_lift', 'triggered': bool(moves), 'moves': moves,
                 'closure_z_m': self.closure_z, 'target_z_m': target_z, 'measured_z_m': measured_z,
                 'completed': bool(measured_z >= target_z)}
        self.events.append(event)
        self.api.log.call('proprio_lift', {}, event, 0)
        if not event['completed']:
            raise LiftIncomplete('proprio_lift target unreachable')


def safe_backoff(api, seed_pos=None, lift=.10):
    """Open-hand Cartesian retreat out of the object's space before any joint-space motion.

    R3-F 3527: a 3 cm lift then the joint-space reseed swept the fingers sideways through the mug. Go straight
    up first (at least `lift`, and no lower than the pre-approach height), then across at that height to above
    the pre-approach position, so the joint reseed only covers the short drop far from the object. FK only."""
    pose = api.hand_pose('left')
    start, quat = np.asarray(pose['measured_pos'], float), pose['measured_quat']
    top = max(start[2] + lift, float(seed_pos[2]) if seed_pos is not None else -np.inf)
    targets = [np.r_[start[:2], top]]
    if seed_pos is not None:
        targets.append(np.r_[np.asarray(seed_pos, float)[:2], top])
    errors = []
    for target in targets:
        api.move_hand('left', {'pos': target, 'quat': quat})
        errors.append(float(np.linalg.norm(np.asarray(api.hand_pose('left')['measured_pos'], float) - target) * 1000))
    event = {'event': 'safe_backoff', 'start_pos': start.tolist(), 'targets': [t.tolist() for t in targets],
             'pos_err_mm': errors}
    api.log.call('safe_backoff', {}, event, 0)
    return event


def arm_seed(api):
    """Measured configuration before the first approach, indexed by physical arm joint names."""
    robot = api.backend.env.scene['robot']
    return {n: float(robot.data.joint_pos[0, i].detach().cpu().numpy())
            for i, n in enumerate(robot.joint_names) if n.startswith('openarm_left_joint')}


def restore_arm_seed(api, seed, term_factory=None, steps=150):
    """Open-hand joint-space retreat to a previously measured configuration; no policy or object state."""
    if term_factory is None:
        from isaaclab_tasks.manager_based.manipulation.playground_openarm.dexhand_bimanual.config.openarm_robot_cfg import (
            OPENARM_JOINT_ACTION_CFG,
        )
        cfg = OPENARM_JOINT_ACTION_CFG.copy()
        term_factory = lambda env: cfg.class_type(cfg, env)
    env = api.backend.env
    robot = env.scene['robot']
    terms = env.action_manager._terms
    original = terms['arm_action_cfg']
    term = term_factory(env)
    names = list(term._joint_names)
    ids = [robot.joint_names.index(n) for n in names]
    start = robot.data.joint_pos[0, ids].detach().cpu().numpy().copy()
    target = start.copy()
    if not seed or original.action_dim != term.action_dim:
        raise RuntimeError('invalid reach_guard joint seed or action dimension')
    for name, value in seed.items():
        idx = robot.joint_names.index(name)
        limits = robot.data.joint_pos_limits[0, idx].detach().cpu().numpy()
        if not np.isfinite(value) or min(value - limits[0], limits[1] - value) <= np.deg2rad(2):
            raise RuntimeError('reach_guard seed is at a hard limit')
        target[names.index(name)] = value
    terms['arm_action_cfg'] = term
    try:
        for t in np.linspace(0., 1., steps + 1)[1:]:
            w = t * t * (3 - 2 * t)
            api.backend.step(start + w * (target - start))
            api.log.frame(api.backend.image('rgb_image'))
    finally:
        terms['arm_action_cfg'] = original
        pose = api.hand_pose('left')
        api.poses.update(left_eef_pos=np.asarray(pose['measured_pos']).copy(),
                         left_eef_quat=np.asarray(pose['measured_quat']).copy())
    measured = arm_seed(api)
    error = max(abs(measured[n] - seed[n]) for n in seed)
    result = {'event': 'reach_reseed', 'target_joint_rad': seed, 'measured_joint_rad': measured,
              'max_joint_error_deg': float(np.rad2deg(error)), 'steps': steps}
    api.log.call('reach_reseed', {}, result, 0, steps)
    if error > np.deg2rad(3):
        raise RuntimeError('reach_guard joint reseed did not track')
    return result
