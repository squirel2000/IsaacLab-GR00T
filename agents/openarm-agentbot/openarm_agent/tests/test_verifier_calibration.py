"""Phase A: flags-off replay equivalence, GT isolation, observer and calibration validation."""
import copy
import json
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from openarm_agent.verify.calibration import VerifierLog, calibration_args


@pytest.mark.parametrize('offset,tip', [('0.06,0', False), (None, True)])
def test_calibration_refuses_without_log(offset, tip):
    with pytest.raises(ValueError, match='require --verifier_log'):
        calibration_args(None, offset, tip, 'mug_near_mat')


@pytest.mark.parametrize('offset', ['nan,0', '0', '0,0,0', 'inf,0', 'x,0'])
def test_offset_rejects_invalid_values(offset):
    with pytest.raises(ValueError):
        calibration_args('log', offset, False)


def test_calibration_arguments():
    assert calibration_args(None, None, False) is None
    assert calibration_args('log', '0.06,0', False) == [.06, 0.]
    with pytest.raises(ValueError, match='--inject'):
        calibration_args('log', None, True)


@pytest.mark.parametrize('deploy_off', [None, False])
@pytest.mark.parametrize('r3_new', [False, True])
@pytest.mark.parametrize('slip', [False, True])
@pytest.mark.parametrize('residual', [False, True])
def test_logging_off_bit_identical_r3g_recovery(tmp_path, monkeypatch, slip, residual, r3_new, deploy_off):
    import test_phase4 as T
    from openarm_agent.recovery import repair as repair
    from openarm_agent.recovery import r3_fixes as r3_fixes
    class Monitor:
        def __init__(self, *a, **kw): pass
        def finish_lift(self, *a): pass
        def prepare(self, *a): pass
        def before_step(self, *a): pass
        def gate_residual(self, index, residual): return residual
    monkeypatch.setattr(r3_fixes, 'PickMonitor', Monitor)
    monkeypatch.setattr(r3_fixes, 'arm_seed', lambda api: {})
    namespace = {'__name__': 'openarm_agent.frozen_r3g', '__package__': 'openarm_agent.recovery', '__file__': repair.__file__}
    exec(compile(Path(__file__).with_name('fixtures').joinpath('r3g_repair.py.txt').read_text(),
                 'r3g_repair.py.txt', 'exec'), namespace)
    results, actions = [], []
    for i, cls in enumerate((namespace['RepairTools'], repair.RepairTools)):
        with closing(T.T.run_log.RunLog(tmp_path / str(i))) as log:
            log.begin_episode(3400)
            api = T.T.robo_api.RoboAPI(T.CarryingBackend(slip=slip), log, task=T.T.TASK)
            runner = SimpleNamespace(run=lambda api, skill, pose, **kw: api.run_skills(
                [skill], continuation=True, object_poses={'mug': pose}, **kw)) if residual else None
            tools = cls(api, T.SUBTASKS, None, None, 50, None, grasp_residual=runner, mug_prompt_fallback=r3_new, clear_view_v2=r3_new,
                        proprio_lift=r3_new, reach_guard=r3_new,
                        **({"deploy_verifiers": False} if i and deploy_off is False else {}))
            output = [tools.check(), tools.skill_pick()]
            if tools._holding:
                output += [tools.shake_check(), tools.skill_place()]
            output += [tools.release(), tools.check()]
            results.append(output)
            actions.append(np.asarray(api.backend.actions))
    assert results[0] == results[1]
    np.testing.assert_array_equal(*actions)


def test_capture_strips_gt_and_keeps_controller_state(tmp_path):
    from openarm_agent.perception.live import LivePerception
    live = LivePerception(None, None, {'mug': {'bias_xy_m': [.01, 0]}})
    live.centres['mug'] = np.array([1., 2.])
    state = copy.deepcopy(live.rng.bit_generator.state)
    def raw(self):
        self.rng.normal()
        self.centres['mug'][0] = 99
        self.verifier_observer([{'object': 'mug', 'est_xy': [.2, .3], 'ok': True,
            'z_top': .7, 'radius': .035, 'n_points': 50, 'prompt': 'black mug', 'gt_z': 99},
            {'object': 'mug_mat', 'est_xy': [.2, .3], 'ok': True}], 0)
        return [], {'left_rgb': np.zeros((4, 4, 3), dtype=np.uint8)}
    live.raw = raw.__get__(live, LivePerception)
    # Class-level binding allows copy.copy to bind the cloned instance.
    del live.raw
    from unittest.mock import patch
    with patch.object(LivePerception, 'raw', raw):
        observer = VerifierLog(tmp_path, None, live, 3400, 'base')
        observer.capture('pre_pick')
    assert live.rng.bit_generator.state == state
    np.testing.assert_equal(live.centres['mug'], [1, 2])
    assert live.calls == 0 and live.events == []
    row = json.loads((tmp_path / 'captures.jsonl').read_text())
    assert 'gt_z' not in str(row['capture'])
    assert row['gt']['mug']['gt_z'] == 99
    assert row['capture']['objects']['mug']['xy'] == [.19, .3]
    assert observer.pre_top == .7


def test_gt_labels_only_in_sink_and_return_nothing(tmp_path):
    from test_r3_fixes import Tensor
    robot = SimpleNamespace(joint_names=['L_index', 'openarm_left_joint1'], data=SimpleNamespace(
        joint_pos=Tensor([[.2, 0]]), joint_pos_target=Tensor([[.4, 0]])))
    api = SimpleNamespace(backend=SimpleNamespace(env=SimpleNamespace(scene={'robot': robot})),
        hand_pose=lambda _: {'measured_pos': [0, 0, .7]}, poses={'left_grasp_active': True},
        check_quiet=lambda: {'mug_dz_m': .03, 'mug_tilt_deg': 10., 'subtask': {'mug_placed': False}})
    tools = SimpleNamespace(fix_events=[], _dz0=0.)
    sink = VerifierLog(tmp_path, api, None, 3400, 'base')
    assert sink.gate(tools, 'G1', 'post_lift') is None
    row = json.loads((tmp_path / 'gates.jsonl').read_text())
    assert row['gt']['holding'] and row['gt']['upright'] and not row['gt']['placed']
    assert 'gt' not in row['candidate']
    assert row['candidate']['proprio']['gap_rad'] == [.2]


@pytest.mark.parametrize('values,labels,separates,margin', [
    ([0., .1, .8, 1.], [False, False, True, True], True, .35),
    ([.8, 1., 0., .1], [False, False, True, True], True, .35),
    ([0., .8, .1, 1.], [False, False, True, True], False, None),
    ([None, .5], [False, True], False, None)])
def test_offline_threshold_requires_strict_two_class_gap(values, labels, separates, margin):
    from openarm_agent.diag.m1_3_calib import threshold
    result = threshold(values, labels)
    assert result['separates'] == separates
    if margin is not None:
        assert result['margin'] == pytest.approx(margin)
    else:
        assert result['threshold'] is None


def test_offline_missing_values_abstain():
    from openarm_agent.diag.m1_3_calib import confusion
    p = {'joint_names': [], 'gap_rad': [], 'grasp_active': False, 'eef_pos_m': [0, 0, 0]}
    rows = [{'candidate': {'proprio': p}, 'gt': {'upright': False}},
            {'candidate': {'proprio': p}, 'gt': {'upright': True}}]
    assert confusion(rows, 'mug_z_top_m', 'upright', {'threshold': .7, 'direction': '>='}) == {
        'TP': 0, 'FP': 0, 'TN': 0, 'FN': 0, 'abstain_positive': 1, 'abstain_negative': 1}


def test_calibration_offset_moves_only_pick_target(tmp_path):
    import test_phase4 as T
    from openarm_agent.recovery.repair import RepairTools
    with closing(T.T.run_log.RunLog(tmp_path / 'offset')) as log:
        log.begin_episode(3420)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(slip=True), log, task=T.T.TASK)
        sink = SimpleNamespace(capture=lambda *a: None, gate=lambda *a, **kw: None)
        tools = RepairTools(api, T.SUBTASKS, None, None, 50, None, verifier_log=sink,
                            calib_pick_offset=[.06, 0])
        original = tools._est['mug']['pos'].copy()
        targets = []
        api.run_skills = lambda *a, **kw: targets.append(kw['object_poses']['mug']['pos'].copy())
        tools._pick_mug([0, 0, 0])
        np.testing.assert_allclose(targets[0], original + [.06, 0, 0])
        np.testing.assert_array_equal(tools._est['mug']['pos'], original)
        with pytest.raises(ValueError, match='requires verifier_log'):
            RepairTools(api, T.SUBTASKS, None, None, 50, None, calib_pick_offset=[.06, 0])


def test_distance_keeps_perceived_reset_mat_when_current_mat_is_hidden(tmp_path):
    live = SimpleNamespace(cal={}, centres={})
    sink = VerifierLog(tmp_path, None, live, 3400, 'base')
    sink.stage = 'reset_estimate'
    sink.observe_capture([{'object': 'mug_mat', 'est_xy': [.3, .2], 'ok': True}], 0)
    sink.stage = 'post_lift'
    sink.observe_capture([{'object': 'mug', 'est_xy': [.33, .24], 'ok': True, 'z_top': .8},
                          {'object': 'mug_mat', 'ok': False}], 1)
    assert sink.latest['mug_mat_xy_m'] == pytest.approx(.05)
    assert sink.latest['mug_mat_same_capture_xy_m'] is None
    np.testing.assert_array_equal(sink.latest['reference_mat_xy_m'], [.3, .2])


def test_shape_features_geometry_and_missing_depth():
    from openarm_agent.verify.calibration import shape_features, TABLE_HEIGHT_M
    angle = np.linspace(0, 2*np.pi, 400, endpoint=False)
    points = np.c_[.3+.035*np.cos(angle), .2+.035*np.sin(angle),
                   TABLE_HEIGHT_M+.02+.06*np.linspace(0, 1, len(angle))]
    mask = np.ones((20, 40), bool)
    result = shape_features(points, mask)
    assert result['mask_pixel_count'] == 800
    assert result['bbox_aspect_ratio'] == 2
    assert result['z_extent_m'] == pytest.approx(.0576)
    assert result['z_top_above_table_m'] == pytest.approx(.0788)
    assert result['xy_pca_ratio'] == pytest.approx(1)
    assert result['circle_rms_m'] < 1e-10
    assert result['circle_inlier_fraction'] == 1
    assert 0 < result['top15_fraction'] < 1
    np.testing.assert_allclose(result['robust_xy_m'], [.3, .2])
    empty = shape_features(np.empty((0, 3)), np.zeros((20, 40), bool))
    assert empty['shape_n_points'] == empty['mask_pixel_count'] == 0
    assert empty['z_extent_m'] is None


def test_reference_provenance_and_gt_namespace(tmp_path):
    sink = VerifierLog(tmp_path, None, SimpleNamespace(cal={}, centres={}), 3420, 'base')
    sink.stage = 'reset_estimate'
    sink.observe_capture([{'object': 'mug_mat', 'est_xy': [.3, .2], 'gt_xy': [9, 9], 'gt_z': 8}], 17)
    sink.stage = 'check'
    sink.observe_capture([{'object': 'mug_mat', 'est_xy': [.4, .5], 'gt_xy': [7, 7]}], 18)
    assert sink.latest['reference_mat_source'] == {'stage': 'reset_estimate', 'capture_id': 0, 'live_call': 17}
    np.testing.assert_array_equal(sink.latest['reference_mat_xy_m'], [.3, .2])
    rows = [json.loads(l) for l in (tmp_path/'captures.jsonl').read_text().splitlines()]
    assert rows[0]['gt']['mug_mat']['gt_xy'] == [9, 9]
    assert 'gt_xy' not in str(rows[0]['capture'])


def test_a2_and_rule_and_executed_confusion(monkeypatch):
    from openarm_agent.diag import m1_3_calib_a2 as A
    monkeypatch.setattr(A, 'fs', lambda r: r['x'])
    monkeypatch.setitem(A.SIGNALS, 'upright', ['a', 'b'])
    rows = [{'x': dict(a=a,b=b), 'gt': {'upright': y}, 'decision_reached': reached}
            for a,b,y,reached in [(2,2,True,True),(3,3,True,True),
                                 (0,4,False,True),(4,0,False,False)]]
    q = A.and_rule(rows, 'upright')
    assert q['separates']
    assert len(q['rules']) == 2
    assert all(x>0 for x in q['margin_by_axis'])
    assert A.predict([r for r in rows if r['decision_reached']], 'upright', q['rules']) == dict(
        TP=2,FP=0,TN=1,FN=0,abstain_positive=0,abstain_negative=0)
    assert A.predict([{'x': {'a': None}, 'gt': {'upright': False}}], 'upright', q['rules'])['abstain_negative'] == 1
