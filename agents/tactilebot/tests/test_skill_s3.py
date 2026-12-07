"""CPU-only S3 live features, truth isolation, fallback and paired-gate contracts."""
import ast
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import joblib
import numpy as np
import pytest
from sklearn.dummy import DummyClassifier,DummyRegressor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'hdmi_gates'))
import skill_s2_dataset as D
import skill_s2_train as ST
import skill_s3_readout as R
import skill_s3_gate as G
from skill_s1b_run import episode

SAVED=Path('var/hdmi_gates/skill/s2_smokes/barrier_0.5/o1_d0_t0')


@pytest.fixture
def bundle(tmp_path):
    models={}
    for target,width in [('t1',4),('t5',2)]:
        models[target]=DummyRegressor(strategy='constant',constant=np.zeros(width)).fit(np.zeros((2,868)),np.zeros((2,width)))
    for target in ('t2','t3','t4'):
        models[target]=DummyClassifier(strategy='constant',constant=0).fit(np.zeros((2,868)),[0,1])
    path=tmp_path/'bundle.joblib';joblib.dump(dict(modality='both',models=models,smoke=True),path)
    return path


def saved_inputs():
    e=episode(SAVED)
    with np.load(next(SAVED.glob('markers_*.npz')),allow_pickle=False)as z:
        markers=NS(steps=z['step'].tolist(),fields=list(z['displacement']))
    for row in e['trace']:
        for name in ('proprio','commanded'):
            row['sensor_'+name+'_travel_mm']=row['truth_'+name+'_travel_mm']
    return e,markers


@pytest.mark.parametrize('endpoint',[90,400,1200,2800])
def test_live_features_equal_offline_saved_episode(bundle,endpoint):
    e,markers=saved_inputs();e['trace']=e['trace'][:endpoint]
    markers.steps=markers.steps[:endpoint];markers.fields=markers.fields[:endpoint]
    offline=D.sensor_features(e['trace'],markers.fields)
    for mode in ST.MODES:
        model=R.LiveReadout(bundle);model.bundle['modality']=mode
        # Capture the live input, so all modalities exercise the actual policy path.
        with patch.object(ST,'bundle_predict',return_value=dict(t1=np.zeros((1,4)),t3=np.zeros(1),t4=np.zeros(1)))as infer:
            model.predict(e['trace'],markers)
        live=infer.call_args.args[1]
        a,b=ST.encode(offline,mode),ST.encode(live,mode)
        for key in a:np.testing.assert_array_equal(a[key][-1:],b[key])
    # The builder's public API uses precisely this input-only function too.
    full=episode(SAVED);built=D.build_episode(full,next(SAVED.glob('markers_*.npz')))
    for key in ('features_ft','features_proprio','features_markers'):
        np.testing.assert_array_equal(built[key][:endpoint],offline[key])


def test_live_truth_poison_and_warmup_fail_closed(bundle):
    e,markers=saved_inputs();rows=e['trace'][:100];m=NS(steps=markers.steps[:100],fields=markers.fields[:100])
    normal=R.LiveReadout(bundle).predict(rows,m)
    poison=copy.deepcopy(rows)
    for row in poison:
        for key in list(row):
            if key.startswith('truth_'):row[key]=object()
        row['prism']=object();row['plug_min_z']=object()
    result=R.LiveReadout(bundle).predict(poison,m)
    for key in normal:np.testing.assert_array_equal(normal[key],result[key])
    guarded=R.sensor_row(rows[0])
    with pytest.raises(RuntimeError,match='truth read'):guarded['truth_depth_mm']
    with pytest.raises(RuntimeError,match='truth read'):guarded.get('truth_depth_mm')
    assert not R.LiveReadout(bundle).seated(rows[:2],NS(steps=m.steps[:2],fields=m.fields[:2]))
    with pytest.raises(ValueError):R.LiveReadout(bundle,'T1,T2')
    assert set(R.LiveReadout(bundle).bundle['models'])=={'t1','t3','t4'}


def test_missing_sensor_alias_never_falls_back_to_truth(bundle):
    e,m=saved_inputs();rows=e['trace'][:100]
    del rows[-1]['sensor_proprio_travel_mm']
    with pytest.raises(KeyError):R.LiveReadout(bundle).predict(rows,NS(steps=m.steps[:100],fields=m.fields[:100]))


def test_fallback_and_disabled_targets_are_not_truth_substitutes(bundle):
    assert R.LiveReadout.handover('rim_edge')=='edge'
    for event in ('saturated_misalign','jam','compliant_feed_stall'):
        assert R.LiveReadout.handover(event)=='in_hole_fallback_lift'
    e,m=saved_inputs();rows=e['trace'][:100];markers=NS(steps=m.steps[:100],fields=m.fields[:100])
    live=R.LiveReadout(bundle,'T3,T4')
    with pytest.raises(ValueError,match='T1 unavailable'):live.face(rows,markers)
    assert live.threshold_commanded_mm is None
    assert not live.clear(rows,markers,99)


def test_attribution_first_chronological_node_and_success():
    a=R.Attribution();a.record('lift-clear T4',10,True);a.record('T1 correction',5,True)
    a.record('seated T3',3,False)
    assert a.finish(False)['failure_node']=='T1 correction'
    assert a.finish(True)['failure_node']is None
    assert R.Attribution().finish(False)['failure_node']=='controller'


def test_manifest_disjoint_deterministic_and_immutable(tmp_path):
    s2=json.loads(Path('var/hdmi_gates/skill/s2_data/manifest.json').read_text())
    a=G.manifest(s2);assert a==G.manifest(s2)
    assert len(a['episodes'])==40
    assert not {r['seed']for r in a['episodes']}&{r['seed']for r in s2['episodes']}
    assert [r for i in range(3)for r in a['episodes'][i::3]] and sum(len(a['episodes'][i::3])for i in range(3))==40
    path=tmp_path/'gate.json';src=tmp_path/'s2.json';src.write_text(json.dumps(s2))
    assert G.load_manifest(path,src)==a
    a['episodes'][0]['seed']=s2['episodes'][0]['seed'];path.write_text(json.dumps(a))
    with pytest.raises(ValueError):G.load_manifest(path,src)


def test_gate_commands_pair_only_readout_gets_bundle(bundle,tmp_path):
    r=G.manifest(dict(episodes=[]))['episodes'][0]
    truth=G.command(r,tmp_path/'truth','truth',bundle,'T1,T3,T4')
    model=G.command(r,tmp_path/'model','readout',bundle,'T1,T3,T4')
    assert '--skill-readout-bundle'not in truth
    assert '--skill-readout-bundle'in model
    assert truth[truth.index('--seeds')+1]==model[model.index('--seeds')+1]
    assert '--diagnostic-d-hat-mm'not in model


def test_gate_partial_pairs_cannot_pass(tmp_path):
    r=G.analyze(tmp_path,G.manifest(dict(episodes=[])))
    assert r['completed_pairs']==0 and r['gate_passed']is None and len(r['missing_pairs'])==40


def test_lab_readout_integration_has_no_loaded_truth_pivot_or_tilt():
    tree=ast.parse(Path('hdmi_gates/hdmi_lab.py').read_text())
    episode_fn=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='run_skill_episode')
    control=next(n for n in episode_fn.body if isinstance(n,ast.FunctionDef)and n.name=='control_seated')
    branch=control.body[0]
    assert isinstance(branch,ast.If)and ast.unparse(branch.test)=='readout is None'
    assert 'truth_seated'in ast.unparse(branch)
    # Decisions after the explicit truth-only return use the sensor-only policy;
    # references go only to attribution.record and never select a return value.
    assert ast.unparse(control.body[-1])=='return selected'
    pivot=next(n for n in episode_fn.body if isinstance(n,ast.FunctionDef)and n.name=='readout_pivot')
    assert 'tip()'not in ast.unparse(pivot) and 'truth_'not in ast.unparse(pivot)
    source=ast.unparse(episode_fn)
    assert "'in_hole_fallback_lift'"in source and 'readout.handover(out)'in source


def test_complete_paired_analysis_and_mixed_model_rejection(tmp_path):
    data=G.manifest(dict(episodes=[]));episodes={}
    for i,r in enumerate(data['episodes']):
        for arm in ('truth','readout'):
            success=i<36 if arm=='truth' else i<30 or 36<=i<39
            path=tmp_path/arm/r['episode_id'];path.mkdir(parents=True)
            (path/'s3_run.json').write_text(json.dumps(dict(record=r,arm=arm,targets='T1,T3,T4',bundle_sha256='a',source_sha256={'lab':'b'})))
            rows=[dict(time_s=t,truth_seated=bool(success and t),truth_inhand_offset_mm=[.1*t,0,0],
                truth_inhand_rotvec_deg=[0,0,0],Fw_left=[3*t,0,0],Fw_right=[0,0,0])for t in (0,1)]
            episodes[str(path)]=dict(trace=rows,outcome='seated'if success else 'timeout',
                s3=dict(failure_node=None if success else 'T1 correction',in_hole_fallback_count=0))
    with patch.object(G,'completed',return_value=True),patch.object(G,'episode',side_effect=lambda p:episodes[str(p)]):
        report=G.analyze(tmp_path,data)
        assert report['gate_passed'] and report['success_ratio']==pytest.approx(33/36)
        assert report['paired_table']==dict(both_success=30,truth_only=6,readout_only=3,both_fail=1)
        assert report['failure_node_histogram']['readout']=={'T1 correction':7}
        assert report['arm_summaries']['truth']['raw_loaded_peak_translation_mm']['median']==pytest.approx(.1)
        bad=tmp_path/'readout'/data['episodes'][0]['episode_id']/'s3_run.json'
        m=json.loads(bad.read_text());m['bundle_sha256']='other';bad.write_text(json.dumps(m))
        with pytest.raises(ValueError,match='identity'):G.analyze(tmp_path,data)


def test_sensor_stall_matches_old_rule_without_truth():
    rows=[]
    for i in range(7):
        row=dict(phase='push',step=i,time_s=i*.1,q=[0]*7,q_cmd=[0]*7,
                 sensor_proprio_travel_mm=0.,sensor_commanded_travel_mm=i*.01)
        row.update({key:[0,0,0]for key in D.WRENCH});row['Fw_left']=[0,0,25]
        rows.append(row)
    assert R.LiveReadout.stalled(rows)
    rows[-1]['phase']='lift'
    assert not R.LiveReadout.stalled(rows)
    rows[-1]['phase']='push';rows[2]['Fw_left']=[0,0,19]
    assert not R.LiveReadout.stalled(rows)


@pytest.mark.parametrize('fallback',[True,False])
def test_actual_lab_lift_branch_never_uses_loaded_truth_for_commands(fallback):
    tree=ast.parse(Path('hdmi_gates/hdmi_lab.py').read_text())
    fn=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='run_skill_episode')
    branch=next(n for n in ast.walk(fn)if isinstance(n,ast.If)and ast.unparse(n.test)=="args.skill_oracle == 'face'")
    class NoTruth(dict):
        def __getitem__(self,key):
            if key.startswith('truth_'):raise AssertionError('loaded truth used by actual lift branch')
            return super().__getitem__(key)
    moves=[];rotations=[]
    def shift(delta,phase,**kwargs):
        moves.append((phase,np.asarray(delta)))
        if 'until'in kwargs:assert kwargs['until']()
        return 'done'
    def rotate(rv,tip_world=None):
        assert not fallback
        rotations.append(np.asarray(rv));return 'goal'
    def forbidden(*a,**k):raise AssertionError('fallback attempted rotate or T1 correction')
    rows=[NoTruth(step=10)]
    env=dict(np=np,readout=NS(clear=lambda *a:True),fallback=fallback,edges=0,
        args=NS(skill_oracle='face',g2c_cap_n=45),hole_depth=.01,before=NoTruth(),
        normal=np.array([0,0,1]),rec=NS(rows=rows,marker_log=object()),force=lambda:(0,1),
        attribution=NS(clear=lambda *a:None,face=forbidden if fallback else lambda *a:None),
        shift=shift,truth=lambda:NoTruth(),task=NS(hole_pose=NS(R=np.eye(3))),
        truth_targets=set(),rim_prediction=(np.array([-.5,.2,0]),np.array([.1,-.2,0])),
        travel=lambda *a,**k:'done',rotate_about_tip=rotate,readout_pivot=lambda:np.zeros(3),speed=.001)
    loop=ast.For(target=ast.Name(id='_',ctx=ast.Store()),iter=ast.List(elts=[ast.Constant(0)],ctx=ast.Load()),body=branch.body,orelse=[])
    module=ast.fix_missing_locations(ast.Module(body=[loop],type_ignores=[]))
    exec(compile(module,'<actual-live-lift>','exec'),env)
    assert env['lift_ok'] and env['edges']==1
    if fallback:
        assert [x[0]for x in moves]==['in_hole_fallback_lift'] and not rotations
    else:
        assert [x[0]for x in moves]==['skill_face_lift','skill_face_translate']
        np.testing.assert_array_equal(rotations[0],env['rim_prediction'][1])


def test_infrastructure_attempts_remain_visible_and_attributed(tmp_path):
    path=tmp_path/'readout'/'g000.invalid_1';path.mkdir(parents=True)
    record=dict(outcome='setup_failed',s3=dict(success=False,failure_node='approach',first_divergence=None))
    (path/'s3_attempt_failure.json').write_text(json.dumps(record))
    report=G.analyze(tmp_path,G.manifest(dict(episodes=[])))
    assert report['gate_passed']is None
    assert report['invalid_attempts'][0]['s3']['failure_node']=='approach'
    assert len(report['missing_pairs'])==40


def test_shared_rim_detector_is_not_a_fabricated_truth_divergence():
    a=R.Attribution();a.rim(dict(step=1,truth_min_tip_depth_mm=2.))
    assert not a.events[0]['diverged']
    assert a.finish(False)['failure_node']=='controller'


def test_mixed_gate_passthrough_and_explicit_label(bundle,tmp_path):
    r=G.manifest(dict(episodes=[]))['episodes'][0]
    cmd=G.command(r,tmp_path,'readout',bundle,'T3,T4',truth_targets='T1')
    assert cmd[cmd.index('--skill-truth-targets')+1]=='T1'
    assert '--skill-truth-targets'not in G.command(r,tmp_path,'truth',bundle,'T3,T4',truth_targets='T1')
    assert G.identity(r,'readout',bundle,'T3,T4','T1')['truth_targets']=='T1'
    model=R.LiveReadout(bundle,'T3,T4');assert set(model.bundle['models'])=={'t3','t4'}


def test_mixed_actual_lift_reads_only_explicit_t1_truth():
    tree=ast.parse(Path('hdmi_gates/hdmi_lab.py').read_text())
    fn=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='run_skill_episode')
    branch=next(n for n in ast.walk(fn)if isinstance(n,ast.If)and ast.unparse(n.test)=="args.skill_oracle == 'face'")
    class OnlyT1(dict):
        def __getitem__(self,key):
            if key.startswith('truth_')and key not in ('truth_tip_offset_xy_mm','truth_rel_tilt_deg'):raise AssertionError(key)
            return super().__getitem__(key)
    values=OnlyT1(truth_tip_offset_xy_mm=[1.,.2],truth_rel_tilt_deg=[.1,-.1]);rotations=[]
    def shift(delta,phase,**kwargs):
        if 'until'in kwargs:assert kwargs['until']()
        return 'done'
    env=dict(np=np,SP=__import__('skill_policy'),readout=NS(clear=lambda *a:True),fallback=False,edges=0,
        truth_targets={'T1'},args=NS(skill_oracle='face',g2c_cap_n=45),hole_depth=.01,before=OnlyT1(),
        normal=np.array([0,0,1]),rec=NS(rows=[OnlyT1()],marker_log=object()),force=lambda:(0,1),
        attribution=NS(clear=lambda *a:None),shift=shift,truth=lambda:values,
        task=NS(hole_pose=NS(R=np.eye(3))),rim_prediction=None,travel=lambda *a,**k:'done',
        rotate_about_tip=lambda rv,**k:rotations.append(rv),readout_pivot=lambda:np.zeros(3),speed=.001)
    loop=ast.For(target=ast.Name(id='_',ctx=ast.Store()),iter=ast.List(elts=[ast.Constant(0)],ctx=ast.Load()),body=branch.body,orelse=[])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[loop],type_ignores=[])),'<mixed-face>','exec'),env)
    np.testing.assert_allclose(env['xy'],[-1.,-.2,0])
    np.testing.assert_allclose(rotations[0],[-.1,.1,0])


def test_iterative_t1_small_steps_and_no_tilt():
    from skill_s3_readout import iterative_correction
    for estimate in ([1.3,0,.2,.1],[0,-2.,0,0],[.1,.2,1.,1.]):
        xy,rv=iterative_correction(estimate)
        assert np.linalg.norm(xy)<=.5+1e-10 and np.dot(xy[:2],estimate[:2])<0
        assert not rv.any()
    with pytest.raises(ValueError):iterative_correction([float('nan')]*4)


def test_iterative_gate_passes_flags_only_to_readout_and_pins_probe(tmp_path):
    import skill_s3_gate as G
    bundle=tmp_path/'bundle.joblib';bundle.write_bytes(b'seating-model')
    probe=tmp_path/'probe.joblib';probe.write_bytes(b'probe-model')
    config=dict(probe_bundle=probe,probe='tilt',max_tries=4)
    e=dict(episode_id='test',seed=1,split='smoke',offset_mm=1.,offset_dir_deg=0.,tilt_deg=0.,tilt_dir_deg=0.,squeeze_n=40,grasp_rot_deg=0.)
    cmd=G.command(e,tmp_path,'readout',bundle,'T1,T3,T4',iterative=config)
    assert '--skill-readout-iterative'in cmd and cmd[cmd.index('--skill-readout-max-tries')+1]=='4'
    assert '--skill-rim-probe'not in G.command(e,tmp_path,'truth',bundle,'T1,T3,T4',iterative=config)
    first=G.identity(e,'readout',bundle,'T1,T3,T4',iterative=config)
    probe.write_bytes(b'changed')
    assert first!=G.identity(e,'readout',bundle,'T1,T3,T4',iterative=config)
