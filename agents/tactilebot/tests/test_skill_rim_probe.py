"""S2-C CPU law/state, datasets, models and disjoint collection contracts."""
import sys,json
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'hdmi_gates'))
import skill_rim_probe as P
import skill_s2_collect as C


def test_continuous_axial_feedback_and_limits():
    g=P.Gains(ki=1e-12)
    force=np.linspace(.5,1.5,1001);v=np.array([P.Controller(gains=g).axial(f)for f in force])
    assert np.max(abs(np.diff(v)))<.001 and np.all(np.diff(v)<0)
    assert v[0]>0 and v[-1]<0 and abs(v[500])<1e-12
    with pytest.raises(ValueError):P.Controller(gains=P.Gains(speed_mm_s=.6))
    c=P.Controller();assert c.command(2.01,[0,0],[0,0,0],[0,0])['done'] and c.status=='force_limit'


@pytest.mark.parametrize('mode',['cross','rock'])
def test_four_legs_return_and_stay_in_envelope(mode):
    c=P.Controller(mode);p=np.zeros(3);a=np.zeros(2)
    for _ in range(1500):
        f=1.+40*p[2]
        d=c.command(f,[0,0],p,a,[0,0]);p[:2]+=d['v_xy_mm_s']*.05;p[2]+=d['v_into_mm_s']*.05;a+=d['w_xy_deg_s']*.05
        assert np.linalg.norm(d['v_xy_mm_s'])<=.5+1e-10
        assert np.max(abs(a))<=.401 and np.max(abs(p[:2]))<=1.501
        if d['done']:break
    assert c.status=='complete' and len(c.records)==4
    assert np.linalg.norm(p[:2]if mode=='cross'else a)<.016


def test_drop_requires_axial_and_force_evidence_and_recovers():
    c=P.Controller();c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    for _ in range(4):d=c.command(.5,[0,0],[.8,0,.1],[0,0],[0,0])
    assert c.records[0]['event']=='drop' and c.phase=='recover'
    np.testing.assert_array_equal(d['v_xy_mm_s'],[0,0])
    assert P.physics_estimate(c.records)[0]==pytest.approx(-.8)
    assert P.physics_estimate([dict(event='moment_change')])is None


def test_marker_monitor_aborts_no_truth_input():
    c=P.Controller();c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    for i in range(25):d=c.command(1.,[0,0],[0,0,0],[0,0],[i*.02,0])
    assert c.status=='marker_slip' and d['done']


def test_probe_manifest_disjoint_and_collector_passthrough():
    m=C.probe_manifest();assert m==C.probe_manifest() and len(m['episodes'])==80
    assert sum(e['split']=='train'for e in m['episodes'])==60
    assert not {r['seed']for r in m['episodes']}&set(m['forbidden_seeds'])
    cmd=C.command(m['episodes'][0],Path('/tmp/probe'),.5,rim_probe='cross',probe_only=True)
    assert cmd[cmd.index('--skill-rim-probe')+1]=='cross' and '--skill-rim-probe-only'in cmd
    assert '--diagnostic-d-hat-mm'not in cmd


import skill_s2_dataset as D
import skill_s2c_train as T
from unittest.mock import patch


def sample_probe():
    rows=[]
    for i in range(100):
        row=dict(step=i,time_s=i*.05,phase='skill_rim_probe',q=[0]*7,q_cmd=[0]*7,
                 sensor_proprio_travel_mm=i*.001,sensor_commanded_travel_mm=i*.002)
        row.update({key:[0.,0.,1.]for key in D.WRENCH})
        row['rim_probe']=dict(leg=i//25,phase='out'if i%25<15 else'return',force_tip_N=[0,0,1],moment_tip_Nmm=[0,0,0],
            commanded_tip_displacement_mm=[i%25*.02,0,0],commanded_angles_deg=[0,0])
        rows.append(row)
    p=dict(start_row=0,end_row=100,mode='cross',quality_valid=True,status='complete',duration_sim_s=5.,
        label_start=dict(truth_tip_offset_xy_mm=[1.,.2],truth_rel_tilt_deg=[.1,-.1]),
        legs=[dict(leg=1,event='drop',position_mm=[-.8,0,.1])])
    return D.probe_record(dict(trace=rows),np.zeros((100,2,7,9,2),np.float16),p)


def test_probe_record_labels_and_no_label_input():
    r=sample_probe();x=T.encode(r)
    assert r['label_t1v2'].tolist()==pytest.approx([1,.2,.1,-.1])
    assert r['drop_step'][1]>=0 and x['sequence'].shape[1]==8*96
    r['label_t1v2'][:]=999
    for key,value in x.items():np.testing.assert_array_equal(value,T.encode(r)[key])


@pytest.mark.parametrize('family',['ridge','gbm','mlp','cnn'])
def test_probe_estimators_cpu_serializable(tmp_path,family):
    import joblib
    r=sample_probe();features=T.encode(r)
    x={k:np.stack([v*(1+i*.01)for i in range(6)])for k,v in features.items()}
    y=np.array([[i*.01,0,.1,.2]for i in range(6)],np.float32)
    model=T.fit(x,y,family,parameter=1 if family=='ridge'else 5,epochs=1)
    pred=T.ST.predict_model(model,x);assert pred.shape==(6,4)and np.isfinite(pred).all()
    path=tmp_path/'model.joblib';joblib.dump(model,path)
    np.testing.assert_allclose(T.ST.predict_model(joblib.load(path),x),pred,atol=1e-6)


def test_t1v2_proxy_and_smoke_cannot_pass():
    y=np.array([[1,0,.1,.1],[0,1,.2,.1]],float)
    r=T.score(y,y,False)
    assert r['proxy_entry_xy_tilt_fraction']==1 and r['gate_passed']is None
    r=T.score(y,y,True,total=4)
    assert r['coverage']==.5 and r['proxy_entry_xy_fraction']==.5


def test_probe_training_tunes_on_train_seeds_only(tmp_path):
    records=[]
    for i in range(10):
        r=sample_probe();r.update(seed=np.asarray(i),split=np.asarray('train'if i<8 else'test'))
        if i>=8:r['features_ft'][:]=10000
        records.append(r)
    entries=[dict(seed=i,split='train'if i<60 else'test',probe_paths=['p']if i<10 else[])for i in range(80)]
    class Fake:
        def predict(self,x):return np.zeros((len(x),4))
    def fitting(x,y,*args):
        assert np.max(abs(x['flat']))<10000
        return Fake()
    with patch.object(T,'load',return_value=(records,entries)),patch.object(T,'fit',side_effect=fitting)as model_fit,patch.object(T.joblib,'dump'):
        report=T.run(tmp_path,tmp_path/'trained',epochs=1)
    assert model_fit.call_count==12 and report['development_seeds']==[7]
    assert report['no_probe_episodes']==70


def test_moment_edge_ignores_smooth_elastic_slope_then_detects_change():
    c=P.Controller();c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    for progress in np.arange(.025,.55,.025):
        cmd=c.command(1.,[0,80*progress],[progress,0,0],[0,0],[0,0])
        assert c.phase=='out'and not c.records
    for progress in [.6,.625,.65,.675]:
        cmd=c.command(1.,[10,80*progress],[progress,0,0],[0,0],[0,0])
    assert c.phase=='out' and not c.records and c.current['moment_change_seen']
    assert c.current['moment_evidence'][0]['distance_mm']>=.6


def test_probe_prediction_rejects_wrong_encoder_schema():
    with pytest.raises(ValueError,match='schema'):T.predict_bundle(dict(feature_schema='old'),sample_probe())


def test_gbm_can_learn_small_episode_level_dataset():
    values=np.linspace(-1,1,12,dtype=np.float32)
    x=dict(flat=values[:,None],sequence=np.zeros((12,2,8),np.float32))
    y=np.tile(values[:,None],(1,4))
    model=T.fit(x,y,'gbm',parameter=5,epochs=80)
    assert np.mean((T.ST.predict_model(model,x)-y)**2)<.3*np.mean((y-y.mean(0))**2)


def test_tangential_scaling_continuous_and_stall_is_blocked():
    forces=np.linspace(0,.8,1001);scales=np.array([P.tangential_scale(f)for f in forces])
    assert np.all(np.diff(scales)<=1e-12)and np.max(abs(np.diff(scales)))<.006
    assert scales[0]==1 and P.tangential_scale(.6)==0
    c=P.Controller();c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    for _ in range(10):
        cmd=c.command(1.,[0,0],[.02,0,0],[0,0],[0,0],tangential_force=[.58,0],achieved_position_mm=[.02,0,0])
        if c.records:break
    assert c.records[0]['event']=='blocked'
    assert c.records[0]['blocked_distance_mm']==pytest.approx(.02)
    assert c.phase=='recover' and c.records[0]['peak_tangential_force_N']==pytest.approx(.58)


def test_physics_blocked_repels_and_drop_attracts():
    legs=[dict(event='blocked',direction=[1,0],distance_mm=.1),dict(event='drop',direction=[-1,0],distance_mm=1.)]
    evidence=P.physics_evidence(legs)
    np.testing.assert_allclose(evidence['opening_direction'],[-1,0])
    assert P.physics_estimate(legs)[0]>0
    assert P.physics_evidence([dict(event='free',direction=[1,0])])['estimate']is None


def test_abort_outcome_and_substep_tangential_peak():
    c=P.Controller();c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    c.observe_tangential(1.01)
    assert c.status=='tangential_force_limit'and c.records[0]['event']=='aborted'
    assert c.records[0]['peak_tangential_force_N']==pytest.approx(1.01)


def test_s2c2_gate_requires_all_safety_and_three_directional_trials():
    import skill_s2c2_check as check
    import copy
    legs=[dict(leg=i,direction=d,event='blocked'if i==0 else'drop'if i==1 else'free',
               distance_mm=.1 if i==0 else 1.,return_complete=True)for i,d in enumerate([[1,0],[-1,0],[0,1],[0,-1]])]
    p=dict(status='complete',legs=legs,label_offset_xy_mm=[1.3,0],peak_tangential_force_N=.6,
           peak_axial_force_N=1.2,raw_peak_inhand_rotation_deg=.1,duration_total_sim_s=10,wall_s=100)
    episodes=[dict(path=str(i),probes=[copy.deepcopy(p)])for i in range(4)]
    assert check.evaluate(episodes)['gate_passed']
    episodes[0]['probes'][0]['legs'][0]['event']='free';episodes[0]['probes'][0]['legs'][1]['event']='free'
    assert check.evaluate(episodes)['gate_passed']
    episodes[1]['probes'][0]['raw_peak_inhand_rotation_deg']=.201
    assert not check.evaluate(episodes)['gate_passed']


def test_force_limited_spring_contact_blocks_below_one_newton():
    c=P.Controller();p=np.zeros(3)
    for _ in range(100):
        ft=40*abs(p[0]);cmd=c.command(1.,[0,0],p,[0,0],[0,0],tangential_force=[ft,0],achieved_position_mm=p)
        p[:2]+=cmd['v_xy_mm_s']*.05
        if c.records:break
    assert c.records[0]['event']=='blocked'and c.peak_tangential<=1.


def test_new_t1_gate_uses_median_reports_p90():
    y=np.tile([1.,0.,0.,0.],(10,1));pred=y.copy()
    pred[-3:,:2]=[-1.,0.]
    result=T.score(y,pred)
    assert result['direction_median_deg']==0 and result['gate_passed']
    assert result['direction_p90_deg']>30


def test_tilt_continuous_limiter_and_release_before_return():
    c=P.Controller('tilt');g=c.g
    assert g.length_mm==.5 and g.speed_mm_s==.45 and g.target_n==1.5 and g.limit_n==3
    assert g.tangential_limit_n==.6 and g.tangential_abort_n==1
    f=np.linspace(0,.7,2001);v=np.array([P.tangential_scale(x,.6,g.tangential_power)for x in f])
    assert np.all(np.diff(v)<=1e-10)and np.max(abs(np.diff(v)))<.01
    c._begin_leg(1.,np.zeros(2),np.zeros(3),np.zeros(3))
    c.command(1.,[0,0],[.5,0,0],[10,0],[0,0])
    assert c.phase=='recover'and c.records[0]['event']=='free'
    c.command(0.,[0,0],[.5,0,-.13],[10,0],[0,0])
    assert c.phase=='return'
    assert c.command(0.,[0,0],[.4,0,-.13],[10,0],[0,0])['v_into_mm_s']==0


def test_live_probe_feature_boundary_does_not_read_labels():
    # Use the real record constructor to compare stripped live/offline metadata.
    with patch.object(D,'probe_features',wraps=D.probe_features)as shared:
        sample_probe()
        args=shared.call_args.args
    e,markers,probe=args
    from skill_s3_readout import sensor_row,SensorRow
    guarded=SensorRow({k:v for k,v in probe.items()if k!='label_start'})
    live=D.probe_features({'trace':[sensor_row(r)for r in e['trace']]},markers,guarded)
    offline=D.probe_record(e,markers,probe)
    assert 'label_t1v2'not in live
    for key in ('features_ft','features_markers','features_proprio','tip_wrench','leg_stats'):
        np.testing.assert_array_equal(live[key],offline[key])


def test_restore_force_abort_can_invalidate_completed_probe():
    c=P.Controller('tilt');c.done=True;c.status='complete'
    c.abort('restore_force_limit',after_complete=True)
    assert c.done and c.status=='restore_force_limit'
    assert c.records[-1]['event']=='aborted'


def test_smoke_analysis_includes_cap_crossing_sample(tmp_path):
    import skill_s2c_analyze as A
    import skill_s2_barrier_analysis as B
    base=dict(truth_inhand_rotvec_deg=[0,0,0],truth_inhand_offset_mm=[0,0,0],
              truth_tip_offset_xy_mm=[1.3,0],truth_rel_tilt_deg=[0,0],truth_force_N=1.,truth_min_tip_depth_mm=0.)
    probe=dict(mode='tilt',status='preparation_force_limit',start_row=0,end_row=3,label_start=base,
               quality_valid=False,duration_sim_s=.02,wall_s=1.,peak_axial_force_N=2.4,peak_tangential_force_N=.3,legs=[])
    episode=dict(trace=[base.copy()for _ in range(3)],rim_probes=[probe],compliant=dict(bias_f_N=[0,0,0]),seed=1,outcome='timeout')
    shifted=np.zeros((3,6));shifted[:,2]=[1.5,2.4,4.95];shifted[-1,0]=.5
    with patch.object(A,'episode',return_value=episode),patch.object(B,'sensor_wrenches',return_value=(shifted,{})):
        p=A.analyze(tmp_path)['probes'][0]
    assert p['peak_axial_force_N']==4.95 and p['peak_tangential_force_N']==.5
    assert p['controller_reported_peak_axial_N']==2.4


def test_tilt_dataset_keeps_preparation_sensor_history():
    with patch.object(D,'probe_features',wraps=D.probe_features)as shared:sample_probe()
    e,markers,probe=shared.call_args.args;probe=dict(probe,mode='tilt')
    for r in e['trace'][:25]:r.pop('rim_probe')
    record=D.probe_record(e,markers,probe)
    assert np.all(record['leg_id'][:25]==7)
    assert np.all(record['probe_phase'][:25]==D.PROBE_PHASES.index('prepare'))
    assert T.encode(record)['sequence'].shape[1]==8*96


def test_active_live_t1_predicts_from_guarded_history_and_caps_update():
    from types import SimpleNamespace
    from skill_s3_readout import LiveReadout,SensorRow
    with patch.object(D,'probe_features',wraps=D.probe_features)as shared:sample_probe()
    e,markers,probe=shared.call_args.args
    probe=SensorRow({k:v for k,v in probe.items()if k!='label_start'})
    live=LiveReadout.__new__(LiveReadout);live.probe_bundle={};live.decisions=[]
    def prediction(bundle,record):
        assert 'label_t1v2'not in record
        return np.array([2.,0.,.1,.2])
    log=SimpleNamespace(fields=markers,steps=list(range(100)))
    with patch.object(T,'predict_bundle',side_effect=prediction):
        xy,rv=live.face(e['trace'],log,probe)
        np.testing.assert_array_equal(xy,[-.5,0,0]);assert not rv.any()
        log.steps[-1]+=1
        with pytest.raises(ValueError,match='misaligned'):live.face(e['trace'],log,probe)
    assert live.decisions[0]['tilt_applied']is False
