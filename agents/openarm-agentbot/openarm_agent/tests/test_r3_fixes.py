from types import SimpleNamespace
from contextlib import closing

import numpy as np
import pytest

from openarm_agent.recovery.r3_fixes import PickMonitor, ReachBlocked, clearance_target, closure_indices, fallback_consistency, reach_status
from openarm_agent.perception.live import LivePerception


def test_fallback_checks_both_radius_and_position():
    est = {'ok': True, 'xy': [.3, .02], 'radius': .035}
    assert fallback_consistency(est, .035, [[.31, .03]]) is None
    assert fallback_consistency(est, .035, []) == 'centre'
    assert fallback_consistency(est, .035, [[.4, .02]]) == 'centre'
    assert fallback_consistency({**est, 'radius': .06}, .035, [[.3, .02]]) == 'radius'
    assert fallback_consistency({**est, 'xy': [float('nan'), 0]}, .035, [[0, 0]]) == 'nonfinite_fit'
    assert fallback_consistency({'ok': False}, .035, [[0, 0]]) == 'no_fit'


def test_clearance_moves_transversely_and_up():
    camera, mug, hand = np.array([.2, -.6, 1.2]), np.array([.3, 0, .67]), np.array([.2, .05, .8])
    target = clearance_target(hand, camera, mug)
    delta = target - hand
    assert delta[2] == pytest.approx(.06)
    assert np.linalg.norm(delta[:2]) == pytest.approx(.08)
    assert np.dot(delta[:2], (mug-camera)[:2]) == pytest.approx(0)
    assert np.dot(delta[:2], [-1, 1]) > 0
    assert clearance_target(hand, camera, mug, extra=True)[2] == pytest.approx(.82)
    assert np.isfinite(clearance_target(hand, [0, 0, 1], [0, 0, 0])).all()
    with pytest.raises(ValueError):
        clearance_target(hand, camera, [np.nan, 0, 0])


@pytest.mark.parametrize('error,angle,blocked', [(0, 0, False), (.011, 0, False), (.016, 0, True), (0, 79.9, False), (.016, 79.9, True), (0, 77, False)])
def test_reach_thresholds(error, angle, blocked):
    result = reach_status([0, 0, 0], [0, 0, error], np.deg2rad([angle]), np.deg2rad([[-80, 80]]))
    assert result['blocked'] == blocked


def test_closure_indices_ignore_arm_and_right_finger_motion():
    a = np.zeros((12, 17))
    a[:, 0] = np.arange(12)
    a[:, 16] = np.arange(12)
    a[5:8, 14] = [.1, .2, .3]
    a[8:, 14] = .3
    assert closure_indices(a, [0, 1]) == (5, 7)
    with pytest.raises(ValueError):
        closure_indices(np.zeros((3, 16)), [0])


class Tensor:
    def __init__(self, a):
        self.a = np.asarray(a)
    def __getitem__(self, i):
        return Tensor(self.a[i])
    def detach(self):
        return self
    def cpu(self):
        return self
    def numpy(self):
        return self.a


class PickAPI:
    def __init__(self, error=0):
        self.pos = np.array([0., 0., error])
        self.poses = {}
        self.calls = []
        robot = SimpleNamespace(joint_names=['openarm_left_joint1'], data=SimpleNamespace(
            joint_pos=Tensor([[0.]]), joint_pos_limits=Tensor([[[-1.4, 1.4]]])))
        self.backend = SimpleNamespace(env=SimpleNamespace(scene={'robot': robot}, action_manager=SimpleNamespace(
            _terms={'arm_action_cfg': SimpleNamespace(cfg=SimpleNamespace(hand_joint_names=['L_index']))})))
        self.log = SimpleNamespace(call=lambda *args: self.calls.append(args))
    def hand_pose(self, side):
        return {'measured_pos': self.pos.copy(), 'measured_quat': [1, 0, 0, 0]}
    def move_hand(self, side, target):
        self.pos = np.asarray(target['pos']).copy()


def test_monitor_blocks_before_closure_and_syncs_command():
    api = PickAPI(error=.022)
    m = PickMonitor(api, guard=True)
    a = np.zeros((10, 15)); a[4:, 14] = .9
    m.prepare(a)
    with pytest.raises(ReachBlocked):
        m.before_step(4, a[4])
    assert m.events[0]['blocked']
    np.testing.assert_equal(api.poses['left_eef_pos'], api.pos)
    assert m.closure_z is None


def test_proprio_lift_completes_even_if_leave_descends():
    api = PickAPI()
    m = PickMonitor(api)
    a = np.zeros((10, 15)); a[4:6, 14] = [.3, .6]; a[6:, 14] = .9
    m.prepare(a)
    m.before_step(m.end, a[m.end])
    api.pos[2] = -.01
    m.finish_lift()
    assert api.pos[2] >= .03
    assert m.events[-1]['triggered'] and m.events[-1]['completed']
    m.finish_lift()
    assert not m.events[-1]['triggered']


def test_lift_refuses_missing_closure_or_unreachable_target():
    api = PickAPI()
    m = PickMonitor(api)
    with pytest.raises(RuntimeError, match='closure FK'):
        m.finish_lift()
    m.closure_z = 0
    api.move_hand = lambda *a: None
    with pytest.raises(RuntimeError, match='unreachable'):
        m.finish_lift()
    assert m.events[-1]['moves'] == 4


@pytest.mark.parametrize('handle', [False, True])
@pytest.mark.parametrize('reject', [False, True])
def test_fallback_position_and_pose_paths(monkeypatch, handle, reject):
    from openarm_agent.perception import pose as P
    cap = {'left_rgb': np.zeros((2, 2, 3)), 'left_K': np.eye(3), 'left_depth': np.ones((2, 2)),
           'left_pos_w': np.zeros(3), 'right_pos_w': np.array([.12, 0, 0]), 'left_quat_w_ros': [1, 0, 0, 0],
           'gt_mug_pos_w': np.array([9., 9., .6]), 'gt_mug_quat_w': np.array([1., 0, 0, 0])}
    prompts = []
    def segment(rgb, prompt):
        prompts.append(prompt)
        return (np.ones((2, 2), bool) if prompt == 'black cup' else None), {'score': .8}
    est = {'ok': True, 'xy': [.3, 0], 'radius': .065 if reject else .035, 'z_top': .68, 'n_points': 40}
    if handle:
        est['handle_yaw_deg'] = 90
    monkeypatch.setattr(P, 'backproject', lambda *a: np.zeros((40, 3)))
    monkeypatch.setattr(P, 'estimate_object', lambda *a: est)
    live = LivePerception(SimpleNamespace(capture_perception=lambda: cap), SimpleNamespace(segment=segment),
                          {'mug': {'bias_xy_m': [0, 0], 'handle_offset_deg': 90}}, mug_prompt_fallback=True)
    live.centres['mug'] = np.array([.3, 0])
    result = live.estimate(('mug',))
    assert prompts == ['black mug', 'black cup']
    assert ('mug' in result['_xy']) != reject
    assert (result['mug'] is not None) == (handle and not reject)
    assert next(e for e in live.events if e['event'] == 'mug_prompt_fallback')['accepted'] != reject
    # Guard geometry did not depend on the deliberately distant GT xy.
    if not reject:
        np.testing.assert_allclose(live.geometry['mug'], [.3, 0, .68])
    live.reset_references()
    assert not live.centres and not live.events


def test_clearance_geometry_requires_perception():
    live = LivePerception(None, None)
    with pytest.raises(ValueError):
        live.clearance_geometry()
    live.camera_position = np.ones(3)
    live.geometry['mug'] = np.array([.3, 0, .61])
    camera, mat = live.clearance_geometry()
    np.testing.assert_equal(mat, [.3, 0, .61])


def test_repair_extra_capture_is_bounded_and_default_still_one(tmp_path):
    import test_phase4 as T
    from openarm_agent.recovery.repair import RepairTools
    for enabled in (False, True):
        with closing(T.T.run_log.RunLog(tmp_path / str(enabled))) as log:
            log.begin_episode(1)
            api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
            captures, moves = [], []
            def miss():
                captures.append(1)
                return {'mug': None, '_xy': {}}
            tools = RepairTools(api, T.SUBTASKS, None, None, 50, None, perceive=miss,
                                clear_view_v2=enabled)
            tools._clear_view = lambda **kw: moves.append(kw)
            assert tools._place_error() is None
            assert len(captures) == (2 if enabled else 1)
            assert len(moves) == (2 if enabled else 1)


def test_pick_retries_once_without_closing_rejected_target(monkeypatch, tmp_path):
    import test_phase4 as T
    from openarm_agent.recovery import r3_fixes as r3_fixes
    from openarm_agent.recovery.repair import RepairTools
    events = []
    class Monitor:
        def __init__(self, *a, **kw): pass
        def finish_lift(self, *a): events.append('lift')
    monkeypatch.setattr(r3_fixes, 'PickMonitor', Monitor)
    monkeypatch.setattr(r3_fixes, 'arm_seed', lambda api: {'openarm_left_joint1': 0.})
    monkeypatch.setattr(r3_fixes, 'restore_arm_seed', lambda *a: {'event': 'reach_reseed'})
    monkeypatch.setattr(r3_fixes, 'safe_backoff', lambda *a: events.append('backoff') or {'event': 'safe_backoff'})
    with closing(T.T.run_log.RunLog(tmp_path / 'pick')) as log:
        log.begin_episode(1)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
        attempts = []
        always_reject = [False]
        def guarded(*a, **kw):
            assert kw['pick_monitor'] is not None
            attempts.append(kw['object_poses']['mug']['quat'])
            if len(attempts) == 1 or always_reject[0]:
                events.append('rejected')
                raise ReachBlocked()
            events.append('yaw_retry')
        api.run_skills = guarded
        api.set_fingers = lambda side, pattern: events.append(pattern)
        api.move_hand = lambda *a: events.append('backoff')
        tools = RepairTools(api, T.SUBTASKS, None, None, 50, None, reach_guard=True, proprio_lift=True)
        tools._pick_mug([0, 0, 0])
        assert events == ['open', 'rejected', 'open', 'backoff', 'yaw_retry', 'lift']
        assert not tools._residual_held
        assert not np.allclose(attempts[0], attempts[1])
        always_reject[0] = True
        events.clear()
        with pytest.raises(RuntimeError, match='both pick'):
            tools._pick_mug([0, 0, 0])
        assert events.count('rejected') == 2 and 'lift' not in events


def test_exact_mcnemar_requires_pairs_and_counts_discordance():
    from openarm_agent.diag.r3f_report import exact_mcnemar
    assert exact_mcnemar({1: True}, {1: True})['p_exact_two_sided'] == 1
    assert exact_mcnemar(dict.fromkeys(range(6), False), dict.fromkeys(range(6), True)) == {
        'gained': 6, 'lost': 0, 'p_exact_two_sided': .03125, 'pairs': 6}
    with pytest.raises(ValueError):
        exact_mcnemar({1: True}, {2: True})


def test_proprio_lift_compensates_fk_tracking_bias():
    api = PickAPI()
    def lagged(side, target):
        api.pos = np.asarray(target['pos']).copy()
        api.pos[2] -= .0035
    api.move_hand = lagged
    monitor = PickMonitor(api)
    monitor.closure_z = 0.
    api.pos[2] = -.01
    monitor.finish_lift()
    assert api.pos[2] >= .03
    assert monitor.events[-1]['moves'] == 2


def test_rotated_grasp_keeps_centre_and_rotates_about_mug_axis():
    from scipy.spatial.transform import Rotation
    from openarm_agent.recovery.r3_fixes import rotated_grasp
    pose = {'pos': np.array([.3, 0, .6]), 'quat': np.array([1, 0, 0, 0])}
    variant = rotated_grasp(pose)
    np.testing.assert_equal(variant['pos'], pose['pos'])
    rot = Rotation.from_quat(variant['quat'][[1, 2, 3, 0]])
    np.testing.assert_allclose(rot.as_euler('xyz', degrees=True), [0, 0, 30], atol=1e-10)
    assert not np.shares_memory(variant['pos'], pose['pos'])


def test_clearance_unreachable_reverts_to_old_target(tmp_path):
    import test_phase4 as T
    from openarm_agent.recovery.repair import RepairTools, RELEASE_LIFT_M
    with closing(T.T.run_log.RunLog(tmp_path / 'clearance')) as log:
        log.begin_episode(1)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
        original = np.asarray(api.hand_pose('left')['measured_pos']).copy()
        moves = []
        api.move_hand = lambda side, target: moves.append(np.asarray(target['pos']).copy()) or {'reached': False}
        tools = RepairTools(api, T.SUBTASKS, None, None, 50, None, clear_view_v2=True,
                            clearance_geometry=lambda: ([0, -.6, 1.2], [.3, 0, .65]))
        tools._clear_view()
        assert len(moves) == 2 and tools.fix_events[-1]['fallback_old']
        np.testing.assert_allclose(moves[-1], original + .08 * np.array([-1, 1, 0]) / np.sqrt(2) + [0, 0, RELEASE_LIFT_M])


@pytest.mark.parametrize('fail', [False, True])
def test_joint_reseed_preserves_other_joints_and_restores_ik_term(fail):
    from openarm_agent.recovery.r3_fixes import arm_seed, restore_arm_seed
    api = PickAPI()
    robot = api.backend.env.scene['robot']
    robot.joint_names = ['openarm_left_joint1', 'openarm_right_joint1']
    robot.data.joint_pos = Tensor([[.8, -.2]])
    robot.data.joint_pos_limits = Tensor([[[-1.4, 1.4], [-1.4, 1.4]]])
    original = api.backend.env.action_manager._terms['arm_action_cfg']
    original.action_dim = 2
    term = SimpleNamespace(_joint_names=robot.joint_names, action_dim=2)
    api.log.frame = lambda image: None
    api.backend.image = lambda key: np.zeros((2, 2, 3))
    applied = []
    def step(action):
        assert api.backend.env.action_manager._terms['arm_action_cfg'] is term
        applied.append(action.copy())
        if fail:
            raise RuntimeError('backend failed')
        robot.data.joint_pos = Tensor([action.copy()])
    api.backend.step = step
    assert arm_seed(api) == {'openarm_left_joint1': .8}
    if fail:
        with pytest.raises(RuntimeError, match='backend failed'):
            restore_arm_seed(api, {'openarm_left_joint1': 0.}, lambda env: term, steps=5)
    else:
        event = restore_arm_seed(api, {'openarm_left_joint1': 0.}, lambda env: term, steps=5)
        assert event['max_joint_error_deg'] == 0
        np.testing.assert_equal(applied[-1], [0, -.2])
        assert all(a[1] == -.2 for a in applied)
        assert len(applied) == 5
    assert api.backend.env.action_manager._terms['arm_action_cfg'] is original


def test_joint_reseed_rejects_unsafe_seed_before_motion():
    from openarm_agent.recovery.r3_fixes import restore_arm_seed
    api = PickAPI()
    original = api.backend.env.action_manager._terms['arm_action_cfg']
    original.action_dim = 1
    term = SimpleNamespace(_joint_names=['openarm_left_joint1'], action_dim=1)
    with pytest.raises(RuntimeError, match='hard limit'):
        restore_arm_seed(api, {'openarm_left_joint1': 1.39}, lambda env: term)
    assert api.backend.env.action_manager._terms['arm_action_cfg'] is original


@pytest.mark.parametrize('slip', [False, True])
@pytest.mark.parametrize('residual', [False, True])
def test_all_flags_off_matches_saved_r3e_pick_actions(tmp_path, slip, residual):
    """Compare against the pre-R3F method, including the original mug-state lift gate."""
    from pathlib import Path
    import test_phase4 as T
    from openarm_agent.recovery import repair as repair
    source = Path(__file__).with_name('fixtures').joinpath('r3e_pick.py.txt').read_text()
    namespace = {'np': np, 'GRASP': repair.GRASP, 'PICK_LIFT_M': .03,
                 'UPRIGHT_MAX_TILT_DEG': 30., 'HANDOFF_LIFT_M': .02}
    exec(compile(source, 'r3e_pick.py.txt', 'exec'), namespace)
    Legacy = type('Legacy', (repair.RepairTools,), {'_pick_mug': namespace['_pick_mug']})
    outputs, actions = [], []
    for cls in (Legacy, repair.RepairTools):
        with closing(T.T.run_log.RunLog(tmp_path / cls.__name__)) as log:
            log.begin_episode(3439)
            api = T.T.robo_api.RoboAPI(T.CarryingBackend(slip=slip), log, task=T.T.TASK)
            runner = None
            if residual:
                runner = SimpleNamespace(run=lambda api, skill, pose, **kw: api.run_skills(
                    [skill], continuation=True, object_poses={'mug': pose}, **kw))
            tools = cls(api, T.SUBTASKS, None, None, 50, None, grasp_residual=runner,
                        mug_prompt_fallback=False, clear_view_v2=False, proprio_lift=False, reach_guard=False)
            outputs.append(tools.skill_pick())
            actions.append(np.asarray(api.backend.actions))
    assert outputs[0] == outputs[1]
    np.testing.assert_array_equal(actions[0], actions[1])


def test_proprio_pick_finishes_skill_before_fk_lift_with_takeup(monkeypatch, tmp_path):
    import test_phase4 as T
    from openarm_agent.recovery import repair as repair
    from openarm_agent.recovery import r3_fixes as r3_fixes
    order = []
    class Monitor:
        def __init__(self, *a, **kw): pass
        def finish_lift(self, lift):
            order.append(('lift', lift))
    monkeypatch.setattr(r3_fixes, 'PickMonitor', Monitor)
    with closing(T.T.run_log.RunLog(tmp_path / 'takeup')) as log:
        log.begin_episode(3439)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
        api.run_skills = lambda *a, **kw: order.append(('pick_complete', kw['pick_monitor'] is not None))
        tools = repair.RepairTools(api, T.SUBTASKS, None, None, 50, None, proprio_lift=True)
        tools._pick_mug([0, 0, 0])
        assert order == [('pick_complete', True), ('lift', .04)]


def test_report_counts_feedback_and_uses_actual_failure_reason():
    from openarm_agent.diag.r3f_report import episode_summary
    row = {'seed': 3450, 'success': False, 'reason': 'task_not_done', 'checks': {'repair': {
        'error': None, 'mug_mat_xy_mm': 17.,
        'place_feedback': [{'initial_err_mm': None, 'final_err_mm': None, 'retried': False},
                           {'initial_err_mm': [12., 0], 'final_err_mm': [3., 0], 'retried': True}],
        'perception_events': [{'event': 'mug_prompt_fallback', 'accepted': False, 'rejection': 'radius'},
                              {'event': 'mug_prompt_fallback', 'accepted': True, 'rejection': None}],
        'fix_events': [{'event': 'reach_guard', 'blocked': True}, {'event': 'clear_view_extra_capture'}]}}}
    result = episode_summary(row)
    assert result['failure'] == 'task_not_done'
    assert result['blind_feedback'] == 1 and result['feedback_records'] == 2
    assert result['retries'] == 1 and result['before_after_err_mm'] == [{'before': [12., 0], 'after': [3., 0]}]
    assert result['fallback_attempts'] == 2 and result['fallback_accepted'] == 1
    assert result['fallback_rejections'] == {'radius': 1}
    assert result['reach_guard_triggers'] == result['extra_captures'] == 1


def test_report_load_rejects_duplicate_seeds(tmp_path):
    import json
    from openarm_agent.diag.r3f_report import load
    root = tmp_path / 'duplicate'
    root.mkdir()
    row = json.dumps({'seed': 3450, 'success': False}) + '\n'
    (root / 'episodes.jsonl').write_text(row * 2)
    with pytest.raises(ValueError, match='duplicate seeds'):
        load(tmp_path, 'duplicate')


def test_guard_suppresses_early_residual_closure_until_check():
    monitor = PickMonitor(PickAPI(), guard=True)
    monitor.start = 10
    residual = np.arange(8, dtype=float) / 10
    before = monitor.gate_residual(9, residual)
    np.testing.assert_equal(before[:6], residual[:6])
    np.testing.assert_equal(before[6:], [0, 0])
    np.testing.assert_equal(residual, np.arange(8) / 10)
    assert monitor.gate_residual(10, residual) is residual
    monitor.guard = False
    assert monitor.gate_residual(0, residual) is residual


def test_flags_off_residual_playback_matches_saved_pre_gate_method(tmp_path):
    import types
    from pathlib import Path
    import torch
    import test_rl_grasp_deploy as T
    from openarm_agent.rl_grasp import deploy
    source = Path(__file__).with_name('fixtures').joinpath('r3f_pre_gate_residual_run.py.txt').read_text()
    namespace = {name: getattr(deploy, name) for name in (
        'np', 'torch', 'NUM_ACTIONS', 'adjust_action_coord', 'actor_obs', 'apply_residual')}
    exec(compile(source, 'r3f_pre_gate_residual_run.py.txt', 'exec'), namespace)
    actions, states = [], []
    for legacy in (True, False):
        api, log = T.make_api(tmp_path, str(legacy))
        try:
            policy = lambda obs: torch.tensor([[.2, -.1, .1, .1, -.2, .2, .7, -.3]])
            runner = T.grasp(policy)
            if legacy:
                runner.run = types.MethodType(namespace['run'], runner)
            runner.run(api, T.PICK, T.mug_estimate(api))
            actions.append(np.asarray(api.backend.actions))
            states.append(np.r_[api.poses['left_eef_pos'], api.poses['left_eef_quat']])
        finally:
            log.close()
    np.testing.assert_array_equal(actions[0], actions[1])
    np.testing.assert_array_equal(states[0], states[1])


def test_safe_backoff_lifts_before_moving_across():
    from openarm_agent.recovery.r3_fixes import safe_backoff
    api = PickAPI()
    api.pos = np.array([.27, -.07, .777])
    path = []
    move = api.move_hand
    api.move_hand = lambda side, target: (path.append(np.asarray(target['pos']).copy()), move(side, target))
    event = safe_backoff(api, np.array([.14, .26, .793]))
    np.testing.assert_allclose(path[0], [.27, -.07, .877])  # straight up first, xy unchanged
    np.testing.assert_allclose(path[1], [.14, .26, .877])  # then across at that height
    assert event['pos_err_mm'] == [0., 0.]
    api.pos = np.array([.27, -.07, .70])
    path.clear()
    safe_backoff(api, np.array([.14, .26, .86]))
    assert path[0][2] == .86  # never below the pre-approach height
    path.clear()
    safe_backoff(api)
    assert len(path) == 1
