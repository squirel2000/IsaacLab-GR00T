"""Phase B boundaries, missing signals, recovery isolation and pose provenance."""
from contextlib import closing
from types import SimpleNamespace
import numpy as np
import pytest
from openarm_agent.verify import deploy_verifiers as D


@pytest.mark.parametrize('gap,active,lift,want', [(.0445,True,True,True),(.04449,True,True,False),
    (.2,False,True,False),(.2,True,False,False),(None,True,True,False),(float('nan'),True,True,False)])
def test_holding(gap,active,lift,want):
    assert D.holding(active,gap,lift) is want


@pytest.mark.parametrize('fraction,want', [(None,None),(float('nan'),None),(.5999,False),(.60,True)])
def test_upright(fraction,want):
    assert D.upright(fraction) is want


def test_distance_retry_and_hand_open_boundaries():
    def state(mm, fraction=.6, active=False, gap=0.):
        return D.status([mm/1000,0],[0,0],fraction,active,gap,True)
    assert not D.retry(state(12)) and D.retry(state(12.001))
    assert state(13.5)['mug_placed_est']
    assert not state(13.501)['mug_placed_est']
    assert not state(10,active=True)['mug_placed_est']
    assert not state(10,gap=.0445)['mug_placed_est']
    assert not state(10,fraction=None)['mug_placed_est']
    assert not D.retry(state(20,fraction=None))
    assert not D.retry(state(20,active=True,gap=.1))
    assert D.status(None,[0,0],.6,False,0,True)['dist_mm'] is None


def test_classification_uses_only_perceived_fields():
    from openarm_agent.recovery.library import classify
    state=D.status([.04,0],[0,0],.8,False,0,False)
    assert classify(state)=='mug_near_mat'
    assert classify(dict(state,upright_est=False))=='mug_tipped'
    assert classify(dict(state,upright_est=None,dist_mm=None))=='unknown'


@pytest.mark.parametrize('lift_fails', [False,True])
def test_recovery_with_gt_methods_forbidden(tmp_path, monkeypatch, lift_fails):
    import test_phase4 as T
    from test_r3_fixes import Tensor
    from openarm_agent.recovery import repair as repair
    from openarm_agent.recovery import r3_fixes as r3_fixes
    from openarm_agent.recovery import library as recovery_lib
    def forbidden(*args,**kwargs):
        raise AssertionError('GT controller API called')
    class Monitor:
        def __init__(self,*a,**kw): pass
        def prepare(self,*a): pass
        def before_step(self,*a): pass
        def finish_lift(self,*a):
            if lift_fails: raise RuntimeError('lift unreachable')
    monkeypatch.setattr(r3_fixes,'PickMonitor',Monitor)
    with closing(T.T.run_log.RunLog(tmp_path/'run')) as log:
        log.begin_episode(3550)
        api=T.T.robo_api.RoboAPI(T.CarryingBackend(),log,task=T.T.TASK)
        poses={name:{'pos':np.array([.3,.2,.6]),'quat':np.array([1.,0,0,0])} for name in ('mug','mat')}
        robot=SimpleNamespace(joint_names=['L_thumb_cmc_pitch'], data=SimpleNamespace(
            joint_pos=Tensor([[0.]]),joint_pos_target=Tensor([[.1]])))
        api.backend.env=SimpleNamespace(scene={'robot':robot})
        def perceive():
            return {**poses,'_xy':{'mug':np.array([.3,.2])},
                    '_deploy':{'mug':{'xy':[.3,.2],'circle_inlier_fraction':.8}}}
        api.check_quiet=forbidden
        api._obs_data=forbidden
        tools=repair.RepairTools(api,T.SUBTASKS,None,None,50,poses,perceive=perceive,
                                  deploy_verifiers=True,place_mode='measure',
                                  grasp_residual=SimpleNamespace(in_hand_offset_m=[.001,0,0]))
        # Real scripted skill runner and measured FK path; no residual policy needed here.
        tools._grasp_residual=None
        tools.release()
        tools.estimate()
        assert recovery_lib.classify(tools.check())=='mug_near_mat'
        if lift_fails:
            with pytest.raises(RuntimeError,match='lift unreachable'): tools.skill_pick()
            assert tools.check()['holding_est'] is False
            return
        assert tools.skill_pick()['holding_est']
        tools.shake_check()
        tools._held_residual=SimpleNamespace(in_hand_offset_m=[.001,0,0])
        tools._residual_held=True
        assert tools._place_compensation() is not None
        # Open hand gap follows the commanded open target after placement.
        original=api.run_skills
        def run(flow,**kw):
            result=original(flow,**kw)
            if flow==[tools._place]: robot.data.joint_pos_target=Tensor([[0.]])
            return result
        monkeypatch.setattr(api,'run_skills',run)
        tools.skill_place()
        assert tools.check()['mug_placed_est']
        # Changing live mat estimate must not change the frozen reference.
        poses['mat']['pos'][:2]+=.03
        tools.estimate()
        assert tools.check()['dist_mm']==0
        tools.pour()
        assert tools._poured
        assert set(tools.check())=={'mug_placed_est','upright_est','holding_est','dist_mm'}


def test_live_pose_cannot_use_gt_or_stale_shape(monkeypatch):
    from openarm_agent.perception.live import LivePerception
    live=LivePerception(None,None,{'mug':{'bias_xy_m':[0,0],'handle_offset_deg':10},
                                  'mug_mat':{'bias_xy_m':[0,0]}},deploy_verifiers=True)
    rows=[{'object':'mug','est_xy':[.3,.2],'z_top':.6757,'handle_yaw_deg':40,
           'circle_inlier_fraction':.7,'_diag':{'gt_z':99,'gt_xy':[9,9],'gt_yaw_deg':180}},
          {'object':'mug_mat','est_xy':[.3,.21],'z_top':.605}]
    monkeypatch.setattr(live,'raw',lambda names:(rows,{}))
    out=live.estimate()
    np.testing.assert_allclose(out['mug']['pos'],[.3,.2,.6])
    np.testing.assert_allclose(out['mug']['quat'],[np.cos(np.pi/12),0,0,np.sin(np.pi/12)])
    del rows[0]['handle_yaw_deg']
    np.testing.assert_array_equal(live.estimate()['mug']['quat'],[1,0,0,0])
    rows[0]={'object':'mug'}
    out=live.estimate()
    assert out['mug'] is None and out['_deploy']['mug']['circle_inlier_fraction'] is None


@pytest.mark.parametrize('second,want', [(.8, True), (.44, False)])
def test_unconfirmed_upright_looks_again_once(tmp_path, monkeypatch, second, want):
    """M1-3 eval 3598 R2: a hand at the mug's edge gave an upright mug 0.44; retreat further and re-measure once."""
    import test_phase4 as T
    from test_r3_fixes import Tensor
    from openarm_agent.recovery import repair as repair
    with closing(T.T.run_log.RunLog(tmp_path / 'run')) as log:
        log.begin_episode(3598)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
        poses = {name: {'pos': np.array([.3, .2, .6]), 'quat': np.array([1., 0, 0, 0])} for name in ('mug', 'mat')}
        robot = SimpleNamespace(joint_names=['L_thumb_cmc_pitch'], data=SimpleNamespace(
            joint_pos=Tensor([[0.]]), joint_pos_target=Tensor([[0.]])))
        api.backend.env = SimpleNamespace(scene={'robot': robot})
        fractions = iter([.8, .44, second])
        def perceive():
            return {**poses, '_xy': {'mug': np.array([.318, .2])},
                    '_deploy': {'mug': {'xy': [.318, .2], 'circle_inlier_fraction': next(fractions)}}}
        api.check_quiet = api._obs_data = lambda *a, **k: (_ for _ in ()).throw(AssertionError('GT read'))
        tools = repair.RepairTools(api, T.SUBTASKS, None, None, 50, poses, perceive=perceive, deploy_verifiers=True,
                                   place_mode='measure', clear_view_v2=True)
        tools.estimate()
        moves = []
        monkeypatch.setattr(tools, '_clear_view', lambda extra=False: moves.append(extra))
        err = tools._place_error()
        assert moves == [False, True]
        assert {'event': 'clear_view_extra_capture', 'reason': 'upright_unconfirmed'} in tools.fix_events
        assert (err is not None) == want
        if want:
            np.testing.assert_allclose(err, [.018, 0.], atol=1e-9)


def test_unconfirmed_upright_parks_at_reach_seed(tmp_path, monkeypatch):
    """M1-4 fresh 3674 R2: the 4 cm extra step left the forearm over the mug; the second look parks at the seed."""
    import test_phase4 as T
    from test_r3_fixes import Tensor
    from openarm_agent.recovery import r3_fixes as r3_fixes
    from openarm_agent.recovery import repair as repair
    with closing(T.T.run_log.RunLog(tmp_path / 'run')) as log:
        log.begin_episode(3674)
        api = T.T.robo_api.RoboAPI(T.CarryingBackend(), log, task=T.T.TASK)
        poses = {name: {'pos': np.array([.3, .2, .6]), 'quat': np.array([1., 0, 0, 0])} for name in ('mug', 'mat')}
        robot = SimpleNamespace(joint_names=['L_thumb_cmc_pitch'], data=SimpleNamespace(
            joint_pos=Tensor([[0.]]), joint_pos_target=Tensor([[0.]])))
        api.backend.env = SimpleNamespace(scene={'robot': robot})
        fractions = iter([.8, .49, .9])
        def perceive():
            return {**poses, '_xy': {'mug': np.array([.318, .2])},
                    '_deploy': {'mug': {'xy': [.318, .2], 'circle_inlier_fraction': next(fractions)}}}
        api.check_quiet = api._obs_data = lambda *a, **k: (_ for _ in ()).throw(AssertionError('GT read'))
        tools = repair.RepairTools(api, T.SUBTASKS, None, None, 50, poses, perceive=perceive, deploy_verifiers=True,
                                   place_mode='measure', clear_view_v2=True)
        tools._reach_seed_pos = np.array([.15, .25, .75])
        tools.estimate()
        clears, backoffs, moves = [], [], []
        monkeypatch.setattr(tools, '_clear_view', lambda extra=False: clears.append(extra))
        monkeypatch.setattr(r3_fixes, 'safe_backoff', lambda a, seed: backoffs.append(seed.tolist()) or {'event': 'safe_backoff'})
        monkeypatch.setattr(api, 'move_hand', lambda arm, target, **k: moves.append(np.asarray(target['pos']).tolist()))
        monkeypatch.setattr(api, 'hand_pose', lambda arm: {'measured_pos': [.15, .25, .85], 'measured_quat': [1., 0, 0, 0]})
        err = tools._place_error()
        assert clears == [False]
        assert backoffs == [[.15, .25, .75]] and moves == [[.15, .25, .75]]
        np.testing.assert_allclose(err, [.018, 0.], atol=1e-9)

