"""CPU contracts for S2 manifest, markers, causal windows and resumability."""
import json
import sys
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'hdmi_gates'))
import skill_s2_collect as C
import skill_s2_dataset as D
from skill_markers import MarkerLog, marker_grid


def markers(delta=1.):
    ref = np.array([[x, y] for y in range(7) for x in range(9)], float)
    return np.stack([ref, ref+delta])


def sample(tmp_path, n=12):
    rows = []
    log = MarkerLog()
    for i in range(n):
        r = dict(step=100+i, time_s=i*.1, phase='push', q=[0]*7, q_cmd=[.1]*7,
            truth_proprio_travel_mm=i*.1, truth_commanded_travel_mm=i*.11,
            truth_depth_mm=3., truth_min_tip_depth_mm=2., truth_seated=False,
            truth_seated_confirmed=False, truth_rel_tilt_deg=[.2, -.1], truth_tip_offset_xy_mm=[1., .5])
        r.update({k:[0., 1., 2.] for k in D.WRENCH})
        rows.append(r)
        log.append(100+i, {'left':markers(i), 'right':markers(-i)})
    path = tmp_path/'markers_test.npz'
    log.save(path)
    return dict(trace=rows, seed=1, d_hat_mm=.5), path


def test_manifest_reproducible_seed_split():
    a = C.manifest()
    assert a == C.manifest()
    assert a != C.manifest(22)
    rows = a['episodes']
    assert len({r['seed'] for r in rows}) == 160
    assert sum(r['split']=='train' for r in rows) == 120
    assert sum(r['split']=='test' for r in rows) == 40
    for r in rows:
        assert 0<=r['offset_mm']<=2 and 0<=r['tilt_deg']<=1.2
        assert r['squeeze_n'] in [30,40,60] and -5<=r['grasp_rot_deg']<=5


def test_manifest_existing_not_overwritten(tmp_path):
    p = tmp_path/'manifest.json'
    C.load_manifest(p)
    original = p.read_bytes()
    C.load_manifest(p, 123)
    assert original == p.read_bytes()


@pytest.mark.parametrize('key,value', [('seed', 1), ('episode_id','../bad'), ('offset_mm',3), ('tilt_deg',float('nan')), ('squeeze_n',100)])
def test_invalid_manifest(tmp_path, key, value):
    m = C.manifest()
    if key == 'seed':
        value = m['episodes'][1]['seed']
    m['episodes'][0][key] = value
    p = tmp_path/'m.json'; p.write_text(json.dumps(m))
    with pytest.raises(ValueError):
        C.load_manifest(p)


def test_marker_reference_order_matches_g2b():
    m = markers()
    m[1,:,0] += np.arange(63)
    perm = np.random.default_rng(3).permutation(63)
    np.testing.assert_array_equal(marker_grid(m[:,perm]), marker_grid(m))
    np.testing.assert_array_equal(marker_grid(m)[...,0].ravel(), np.arange(63)+1)


@pytest.mark.parametrize('shape', [(63,2),(1,2,63,2),(2,60,2)])
def test_bad_markers(shape):
    with pytest.raises(ValueError):
        marker_grid(np.zeros(shape))


def test_sidecar_compact_no_overwrite(tmp_path):
    e,p = sample(tmp_path)
    with np.load(p, allow_pickle=False) as m:
        assert m['displacement'].dtype == np.float16
        assert m['displacement'].shape == (12,2,7,9,2)
        np.testing.assert_array_equal(m['step'],[r['step'] for r in e['trace']])
    with pytest.raises(FileExistsError):
        MarkerLog().save(p)


def test_windows_are_causal_full_and_no_truth_features(tmp_path):
    e,p = sample(tmp_path)
    d = D.build_episode(e,p)
    assert d['features_ft'].shape == (12,36)
    assert d['features_proprio'].shape == (12,16)
    assert np.all(d['window_start'] < d['window_end'])
    assert np.all(d['time_s'][d['window_end']-1]-d['time_s'][d['window_start']] >= .5-1e-9)
    e['trace'][8]['truth_tip_offset_xy_mm'] = [1000,2000]
    e['trace'][8]['truth_rel_tilt_deg'] = [100,200]
    d2 = D.build_episode(e,p)
    for k in d:
        if k.startswith('features_'):
            np.testing.assert_array_equal(d[k],d2[k])


def test_contact_five_classes_and_masks(tmp_path):
    e,p = sample(tmp_path, 20)
    for i,r in enumerate(e['trace']):
        if i == 5:
            r['truth_min_tip_depth_mm']=-1
        elif i == 6:
            r['truth_min_tip_depth_mm']=0
        elif i == 7:
            r['truth_depth_mm']=4
        elif i == 19:
            r['truth_seated']=True
    d = D.build_episode(e,p)
    by_step = dict(zip(d['step'][d['window_end']-1],d['label_t2']))
    assert by_step[105]==0 and by_step[106]==1 and by_step[107]==2
    assert by_step[118]==3 and by_step[119]==4
    assert not d['mask_t5'][0] and d['label_t3'][-1]
    assert d['label_t4'][0]


def test_t1_pre_lift_only(tmp_path):
    e,p=sample(tmp_path)
    for i,r in enumerate(e['trace']):
        r['truth_min_tip_depth_mm']=0
        if i>=9:
            r['phase']='skill_face_lift'
    d=D.build_episode(e,p)
    ends=d['window_end']-1
    assert d['mask_t1'].any()
    assert np.all(ends[d['mask_t1']]<9)


@pytest.mark.parametrize('fault', ['step','time','nan','alignment'])
def test_dataset_rejects_corruption(tmp_path, fault):
    e,p=sample(tmp_path)
    if fault=='step':e['trace'][3]['step']=0
    if fault=='time':e['trace'][3]['time_s']=0
    if fault=='nan':e['trace'][3]['Fw_left'][0]=float('nan')
    if fault=='alignment':e['trace'][-1]['step']+=1
    with pytest.raises(ValueError):D.build_episode(e,p)


def test_commands_are_s1m_no_control_or_withdraw():
    e=C.manifest()['episodes'][0]
    cmd=C.command(e,Path('/tmp/output'),.4)
    assert '--skill-log-markers' in cmd and 'compliant' in cmd
    assert '--skill-withdraw-residual' not in cmd and '--skill-control-hold' not in cmd
    assert cmd[cmd.index('--diagnostic-d-hat-mm')+1]=='0.4'
    assert cmd[cmd.index('--eps-velocity')+1]=='1e-3'


def test_completed_requires_sidecar(tmp_path):
    e,p=sample(tmp_path)
    e.update(collection_complete=True,start={'valid':True})
    np.save(tmp_path/'g2b_test.npy',np.array([e],object))
    (tmp_path/'launch.json').write_text('{"returncode":0}')
    assert C.completed(tmp_path)
    p.unlink()
    assert not C.completed(tmp_path)


def test_resume_skips_before_preflight(tmp_path):
    e=C.manifest()['episodes'][0]
    with patch.object(C.fcntl,'flock'), patch.object(C,'completed',return_value=True), patch.object(C,'preflight') as pf:
        assert C.run(e,tmp_path,.5)==tmp_path/e['episode_id']
        pf.assert_not_called()


def test_preserve_invalid_attempt(tmp_path):
    e=C.manifest()['episodes'][0]
    old=tmp_path/e['episode_id'];old.mkdir();(old/'evidence').write_text('keep')
    with patch.object(C.fcntl,'flock'), patch.object(C,'completed',return_value=False),patch.object(C,'preflight',return_value={}),patch.object(C.subprocess,'Popen') as proc:
        proc.return_value.wait.return_value=1;proc.return_value.pid=123
        with pytest.raises(RuntimeError):C.run(e,tmp_path,.5)
    saved=list(tmp_path.glob('*.invalid_*'))
    assert len(saved)==2 and any((p/'evidence').exists() and (p/'evidence').read_text()=='keep' for p in saved)


def test_builder_roundtrip(tmp_path):
    m=C.manifest();record=m['episodes'][0];root=tmp_path/'raw';d=root/record['episode_id'];d.mkdir(parents=True)
    e,p=sample(d);e.update(collection_complete=True,start={'valid':True},seed=record['seed'])
    np.save(d/'g2b_test.npy',np.array([e],object));(d/'launch.json').write_text('{"returncode":0}')
    mp=tmp_path/'manifest.json';mp.write_text(json.dumps(m))
    idx=D.build(root,mp,tmp_path/'dataset')
    assert len(idx)==1 and idx[0]['split']=='train'
    with np.load(tmp_path/'dataset'/idx[0]['path'],allow_pickle=False) as ds:
        assert ds['seed']==record['seed']
        assert ds['features_markers'].shape==(12,2,7,9,2)


def test_marker_matches_existing_g2b_implementation():
    from g2_nonlinear import marker_grid as original
    m=markers(.125)
    m[1,:,1]+=np.arange(63)*.01
    perm=np.random.default_rng(91).permutation(63)
    np.testing.assert_array_equal(marker_grid(m[:,perm]),original(m[:,perm]))


def test_preflight_refuses_low_vram():
    from types import SimpleNamespace
    with patch.object(C.subprocess,'run',return_value=SimpleNamespace(stdout='GPU-test, 9000, 0')):
        with pytest.raises(RuntimeError,match='VRAM'):C.preflight()


def test_timeout_cleans_own_group_even_if_wrapper_exits(tmp_path):
    import signal
    import subprocess
    e=C.manifest()['episodes'][0]
    with patch.object(C.fcntl,'flock'),patch.object(C,'completed',return_value=False),patch.object(C,'preflight',return_value={}),patch.object(C.subprocess,'Popen') as proc,patch.object(C.os,'killpg') as kill:
        proc.return_value.pid=123
        proc.return_value.wait.side_effect=[subprocess.TimeoutExpired('test',.1),-15,-15]
        with pytest.raises(RuntimeError):C.run(e,tmp_path,.5,timeout=.1)
    assert kill.call_args_list[0].args==(123,signal.SIGTERM)
    assert kill.call_args_list[1].args==(123,signal.SIGKILL)
    failed=next(tmp_path.glob('*.invalid_*'))
    assert json.loads((failed/'launch.json').read_text())['returncode']==124


@pytest.mark.parametrize('step',[100,101])
@pytest.mark.parametrize('enabled',[False,True])
def test_snapshot_marker_logging_renders_once_and_keeps_arrays_out_of_trace(step, enabled):
    import ast
    from types import SimpleNamespace as NS
    from unittest.mock import Mock
    tree=ast.parse((Path(__file__).resolve().parents[1]/'hdmi_gates/hdmi_lab.py').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Recorder')
    fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='snapshot')
    tensor=NS(numpy=lambda:np.zeros(3))
    sensor=NS(get_contact_wrench=lambda:(tensor,tensor),get_filtered_wrench=lambda:(tensor,tensor),
        get_attach_pose=lambda:np.zeros(7),get_attachment_wrench=lambda:(np.zeros(3),np.zeros(3)),
        get_observations=lambda keys:{'marker':NS(cpu=lambda:NS(numpy=lambda:markers()))})
    task=NS(step_count=step,atom_tag='push',phase='push',_update_render=Mock(),uipc_sim=NS(cfg=NS(dt=.01)),
        slot=NS(vertices=np.zeros((1,3))),prism=NS(vertices=np.zeros((1,3)),get_pose=lambda:np.zeros(7)),
        _tactile_manager=NS(tactiles={'left_tactile':sensor,'right_tactile':sensor}),
        _robot_manager=NS(get_gripper_center_pose=lambda:np.zeros(7),
            robot=NS(data=NS(joint_pos=np.zeros((1,7)))),_arm_ids=list(range(7))),
        _q_cmd=np.zeros(7),_skill_truth=lambda:{})
    def tactile_frame(t):
        t._update_render()
        return {s:{'marker':markers()} for s in ('left','right')}
    env=dict(np=np,args=NS(exp='g2b',skill=True,skill_log_markers=enabled,g2b_tactile_every=2),tactile_frame=tactile_frame)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<snapshot>','exec'),env)
    recorder=NS(task=task,marker_log=None)
    row=env['snapshot'](recorder)
    assert task._update_render.call_count==1
    if enabled:
        assert recorder.marker_log.steps==[step]
        if 'tactile' in row:assert 'marker' not in row['tactile']['left']
    else:
        assert recorder.marker_log is None
        if 'tactile' in row:assert 'marker' in row['tactile']['left']


def test_builder_revalidates_seed_split(tmp_path):
    m=C.manifest();m['episodes'][1]['seed']=m['episodes'][0]['seed']
    mp=tmp_path/'manifest.json';mp.write_text(json.dumps(m))
    with pytest.raises(ValueError,match='unique seeds'):D.build(tmp_path/'raw',mp,tmp_path/'data')


def test_h100_command_pins_renderer_and_isolates_kit(tmp_path):
    with patch.dict(C.os.environ,{'S2_SIM_PYTHON':'/venv/python','S2_TASK_RUNNER':'/port/runner.py',
        'S2_RENDER_GPU':'1','S2_KIT_ROOT':str(tmp_path/'kit')}):
        cmd=C.command(C.manifest()['episodes'][0],tmp_path,.5,headless=True)
    assert cmd[:3]==['/venv/python','-u','/port/runner.py']
    assert cmd[cmd.index('--device')+1]=='cuda:0'
    args=cmd[cmd.index('--kit_args')+1]
    assert '--/renderer/activeGpu=1' in args and '--portable-root' in args
    assert str(tmp_path/'kit') in args


def test_barrier_position_remeasures_command_preload():
    from skill_s2_barrier import position
    state={'truth_min_tip_depth_mm':9.5,'truth_tip_offset_xy_mm':[.2,.1],'truth_rel_tilt_deg':[.1,-.4]}
    moves=[]
    def truth():return {k:list(v) if isinstance(v,list) else v for k,v in state.items()}
    def move(delta):
        moves.append(delta)
        state['truth_min_tip_depth_mm']-=delta[2]-(.8 if len(moves)==1 else 0.)
        state['truth_tip_offset_xy_mm']=(np.asarray(state['truth_tip_offset_xy_mm'])+delta[:2]).tolist()
        return 'done'
    def rotate(delta):
        state['truth_rel_tilt_deg']=(np.asarray(state['truth_rel_tilt_deg'])+delta).tolist()
        return 'done'
    out,history=position(truth,move,rotate,5.)
    assert out=='done' and history
    assert state['truth_min_tip_depth_mm']==pytest.approx(5.)
    assert np.linalg.norm(state['truth_tip_offset_xy_mm'])<1e-9
    assert np.linalg.norm(state['truth_rel_tilt_deg'])<1e-9


def test_barrier_position_stops_on_cap_and_bounds_nonconvergence():
    from skill_s2_barrier import position
    truth=lambda:dict(truth_min_tip_depth_mm=9.,truth_tip_offset_xy_mm=[.2,.1],truth_rel_tilt_deg=[.1,.1])
    out,h=position(truth,lambda delta:'cap',lambda delta:'done',5.)
    assert out=='cap' and not h
    moves=[]
    out,h=position(truth,lambda delta:moves.append(delta) or 'done',lambda delta:'done',5.,rounds=2)
    assert out=='positioning_incomplete' and len(h)==2 and len(moves)==4


def test_barrier_resume_requires_valid_floor(tmp_path):
    e,p=sample(tmp_path)
    e.update(collection_complete=True,start={'valid':True},barrier_floor={'valid':False})
    np.save(tmp_path/'g2b_test.npy',np.array([e],object));(tmp_path/'launch.json').write_text('{"returncode":0}')
    assert C.completed(tmp_path)
    assert not C.completed(tmp_path,require_barrier=True)
    e['barrier_floor']['valid']=True
    np.save(tmp_path/'g2b_test.npy',np.array([e],object))
    assert C.completed(tmp_path,require_barrier=True)


def test_duplicate_episode_lock_refuses_before_touching_data(tmp_path):
    e=C.manifest()['episodes'][0];out=tmp_path/e['episode_id'];out.mkdir();(out/'evidence').write_text('keep')
    with patch.object(C.fcntl,'flock',side_effect=[None,BlockingIOError]),patch.object(C,'preflight') as pf:
        with pytest.raises(BlockingIOError):C.run(e,tmp_path,.5)
    assert (out/'evidence').read_text()=='keep' and not list(tmp_path.glob('*.invalid_*'))
    pf.assert_not_called()


def test_marker_logging_does_not_quantize_existing_slip_signal():
    from compliant_insert import marker_shear
    rng=np.random.default_rng(41)
    pads={s:markers()+rng.normal(0,.001,(2,63,2)) for s in ['left','right']}
    log=MarkerLog();log.append(1,pads)
    np.testing.assert_array_equal(log.shears[0],marker_shear(pads['left'],pads['right']))
    assert log.fields[0].dtype==np.float16


def test_standalone_smoke_builder_stays_outside_train_test(tmp_path):
    root=tmp_path/'raw';d=root/'canonical';d.mkdir(parents=True)
    e,p=sample(d);e.update(collection_complete=True,start={'valid':True})
    np.save(d/'g2b_test.npy',np.array([e],object));(d/'launch.json').write_text('{"returncode":0}')
    record=tmp_path/'episode.json';record.write_text(json.dumps(dict(episode_id='canonical',seed=1,split='smoke')))
    idx=D.build(root,None,tmp_path/'dataset',smoke_record=record)
    assert idx[0]['split']=='smoke'
    record.write_text(json.dumps(dict(episode_id='canonical',seed=1,split='train')))
    with pytest.raises(ValueError,match='diagnostic'):D.build(root,None,tmp_path/'forbidden',smoke_record=record)


def test_floor_readout_flushes_hold_before_episode_cleanup(tmp_path):
    from types import SimpleNamespace as NS
    from skill_s2_barrier import save_readout
    e,p=sample(tmp_path)
    with np.load(p,allow_pickle=False) as m:
        log=NS(steps=m['step'].tolist(),fields=list(m['displacement']))
    out=tmp_path/'barrier_floor.npz'
    metadata=dict(start_row=2,end_row=6,hold_s=.4,valid=np.bool_(True))
    assert save_readout(out,e['trace'],log,metadata)==out.name
    with np.load(out,allow_pickle=False) as a:
        assert a['displacement'].shape==(4,2,7,9,2) and a['displacement'].dtype==np.float16
        np.testing.assert_array_equal(a['step'],[102,103,104,105])
        assert a['Fw_left'].shape==(4,3) and json.loads(str(a['metadata_json']))['valid']
    with pytest.raises(FileExistsError):save_readout(out,e['trace'],log,metadata)


def test_shallow_entry_matches_s1m_minimum_tip_handover(tmp_path):
    e,p=sample(tmp_path)
    e['trace'][7].update(truth_min_tip_depth_mm=.05,truth_depth_mm=.02)
    d=D.build_episode(e,p);j=np.flatnonzero(d['window_end']==8)[0]
    assert d['label_t2'][j]==2 and d['label_tip_in_hole'][j]
    assert not d['label_legacy_jam_in_hole'][j]

# S2-B: offline contracts. These never import the simulator or read bulk data.
import skill_s2_train as ST
import skill_s2_barrier_analysis as BA
import skill_s2_replay as RP


def readout_sample(tmp_path):
    e,p=sample(tmp_path,24)
    d=D.build_episode(e,p)
    n=len(d['window_end'])
    d.update(label_t1=np.c_[np.linspace(.1,1,n),np.zeros(n),np.zeros((n,2))],mask_t1=np.ones(n,bool),
        label_t2=np.arange(n)%5,label_t3=np.arange(n)%2==0,label_t4=np.arange(n)%2==1,
        label_t5=np.c_[np.linspace(0,.2,n),np.linspace(-.1,.1,n)],mask_t5=np.ones(n,bool))
    return d


def test_readout_modalities_cannot_use_truth_or_other_sensor(tmp_path):
    d=readout_sample(tmp_path)
    originals={m:ST.encode(d,m)for m in ST.MODES}
    for k in list(d):
        if k.startswith('label_'):d[k]=np.asarray(d[k])+999
    for m in ST.MODES:
        for key,value in ST.encode(d,m).items():np.testing.assert_array_equal(value,originals[m][key])
    saved=d['features_markers'].copy()
    d['features_markers']*=20
    np.testing.assert_array_equal(ST.encode(d,'ft')['flat'],originals['ft']['flat'])
    d['features_markers']=saved
    d['features_ft']*=20
    np.testing.assert_array_equal(ST.encode(d,'tactile')['flat'],originals['tactile']['flat'])


@pytest.mark.parametrize('family',ST.FAMILIES)
@pytest.mark.parametrize('mode',ST.MODES)
@pytest.mark.parametrize('target',['t5','t3'])
def test_readout_families_cpu_and_serialization(tmp_path,family,mode,target):
    import joblib
    d=readout_sample(tmp_path);x=ST.encode(d,mode);y=d['label_'+target]
    parameter=1. if family=='ridge' else 7 if family=='gbm' else 8
    m=ST.fit_model(x,y,target,family,mode,parameter,epochs=1,device='cpu')
    pred=ST.predict_model(m,x);assert pred.shape==y.shape and np.isfinite(pred).all()
    p=tmp_path/'model.joblib';joblib.dump(m,p)
    np.testing.assert_allclose(ST.predict_model(joblib.load(p),x),pred,atol=1e-6)


def test_plan_gate_metrics_and_degenerate_support():
    y=np.array([[1.,0.,0.,0.],[0.,1.,.1,.2]])
    assert ST.metrics('t1',y,y)['gate_passed']
    bad=y.copy();bad[:,:2]*=-1
    assert ST.metrics('t1',y,bad)['direction_p90_deg']==pytest.approx(180)
    assert not ST.metrics('t1',y,bad)['gate_passed']
    assert ST.metrics('t2',np.array([1,3]),np.array([1,3]))['gate_passed']
    assert ST.metrics('t2',np.array([1]),np.array([1]))['gate_passed']is None
    assert ST.metrics('t3',np.array([True,False]),np.array([True,False]))['gate_passed']
    assert not ST.metrics('t3',np.array([True,False]),np.array([True,True]))['gate_passed']
    assert ST.metrics('t3',np.ones(2,bool),np.ones(2,bool))['gate_passed']is None
    assert ST.metrics('t4',np.array([0,1]),np.array([0,1]))['gate_passed']
    assert ST.metrics('t5',y[:,:2],y[:,:2])['gate_passed']
    assert ST.metrics('t5',y[:,:2],y[:,:2],False)['gate_passed']is None


def test_readout_smoke_split_guard_before_loading_bulk(tmp_path):
    p=tmp_path/'index.json';p.write_text(json.dumps(dict(episodes=[dict(split='train',path='must_not_be_opened.npz')])) )
    with pytest.raises(ValueError,match='smoke'):ST.load_dataset(tmp_path,True)
    p.write_text(json.dumps(dict(episodes=[dict(split='smoke',path='must_not_be_opened.npz')])) )
    with pytest.raises(ValueError,match='smoke'):ST.load_dataset(tmp_path,False)


def test_development_selection_never_fits_heldout_features(tmp_path):
    from unittest.mock import Mock
    d=readout_sample(tmp_path);episodes=[]
    for i in range(55):
        a={k:v.copy() if isinstance(v,np.ndarray)else v for k,v in d.items()}
        a['_record']=dict(seed=i,episode_id=f'e{i}',split='train'if i<15 else'test')
        if i>=15:a['features_proprio'][:]=10000
        episodes.append(a)
    def fit(x,y,target,*args):
        assert np.max(abs(x['flat']))<10000
        model=Mock();model.predict.side_effect=lambda xx:np.zeros((len(xx),y.shape[1]))if y.ndim==2 else np.zeros(len(xx),int)
        return model
    with patch.object(ST,'load_dataset',return_value=episodes),patch.object(ST,'fit_model',side_effect=fit) as fitting,patch.object(ST.joblib,'dump'):
        report=ST.train_study(tmp_path,tmp_path/'study',families=['ridge'],modes=['ft'],curves=[15],epochs=1,cap=4)
    assert fitting.call_count==20
    assert all(all(s<15 for s in r['development_seeds'])for r in report['results'])


def test_barrier_linear_vs_deadzone_and_floor_identification():
    rng=np.random.default_rng(7);z=rng.uniform(-.12,.12,(160,4));x=BA.design(z,lever_mm=10)
    coef=rng.normal(size=(4,8));floor=np.arange(8)*.2
    y=x@coef+floor+rng.normal(0,.001,(160,8))
    r=BA.summarize_field(z,y,np.arange(160)%4,np.arange(160)*.1,10,bootstrap=20)
    np.testing.assert_allclose(r['floor_predicted_at_zero'],floor,atol=.003)
    assert r['origin_in_observed_convex_hull'] and r['floor_identifiable']
    assert r['barrier_dominated']
    z=rng.uniform(-.8,.8,(200,4));y=BA.design(z,.21,10)@coef+floor
    r=BA.summarize_field(z,y,np.arange(200)%4,np.arange(200)*.1,10,bootstrap=10)
    assert np.mean(r['deadzone'][0]['cv']['mse']) < np.mean(r['linear']['cv']['mse'])
    assert not r['barrier_dominated']


def test_barrier_extrapolated_floor_is_never_identified():
    rng=np.random.default_rng(1);z=.1+rng.normal(0,1e-5,(30,4));y=rng.normal(0,.01,(30,8))
    r=BA.summarize_field(z,y,np.zeros(30),np.arange(30)*.1,10,bootstrap=10)
    assert not r['floor_identifiable'] and not r['origin_in_observed_convex_hull']


def test_barrier_degenerate_geometry_serializes_and_train_selection(tmp_path):
    r=BA.summarize_field(np.zeros((12,4)),np.zeros((12,8)),np.zeros(12),np.arange(12)*.1,10,bootstrap=2)
    json.dumps(r,allow_nan=False)
    assert not r['floor_identifiable']
    records=[dict(episode_id='train',seed=1,split='train'),dict(episode_id='test',seed=2,split='test')]
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps(dict(episodes=records)))
    for name in ('train','test'):(tmp_path/name).mkdir()
    with patch.object(C,'completed',return_value=True),patch.object(BA,'episode',return_value=dict(seed=1)) as loader:
        assert BA.training_directories(tmp_path,manifest)==[tmp_path/'train']
        assert loader.call_count==1


def test_transfer_error_rule_and_smoke_guard(tmp_path):
    r=ST.transfer_comparison('t1',dict(direction_p90_deg=10,magnitude_p90_mm=.1,tilt_p90_deg=.1),
                             dict(direction_p90_deg=21,magnitude_p90_mm=.1,tilt_p90_deg=.1))
    assert r['barrier_dependent'] and not r['closed_loop_authorized']
    assert not ST.transfer_comparison('t4',dict(accuracy=.99),dict(accuracy=.98))['barrier_dependent']
    assert ST.transfer_comparison('t3',dict(recall=1.,false_seated_rate=0.),dict(recall=.99,false_seated_rate=.01))['barrier_dependent']
    with patch.object(ST,'load_dataset',return_value=[]):
        with pytest.raises(ValueError,match='not smoke'):
            ST.train_study(tmp_path,tmp_path/'never_created',smoke=True,transfer_dataset=tmp_path)


def test_sensor_tip_wrench_uses_no_plug_truth():
    row=dict(truth_ee_commanded_pos_m=[0,0,0],truth_ee_commanded_rotvec_deg=[0,0,0],
        Fw_left=[0,1,0],Fw_right=[0,0,0],Tw_left=[0,0,0],Tw_right=[0,0,0],
        gel_left=[1,0,0],gel_right=[0,0,0],compliant=dict(tip_est_world_m=[0,0,0]))
    e=dict(compliant=dict(tip_in_ee_m=[0,0,0],bias_f_N=[0,0,0],bias_m_Nmm=[0,0,0]),trace=[row])
    w,_=BA.sensor_wrenches(e);np.testing.assert_array_equal(w[0],[0,1,0,0,0,1000])
    row.update(prism=[999]*7,truth_tip_offset_xy_mm=[999,999],truth_rel_tilt_deg=[999,999])
    np.testing.assert_array_equal(BA.sensor_wrenches(e)[0],w)


def test_decision_replay_perfect_primary_and_constant_dummy(tmp_path):
    d=readout_sample(tmp_path)
    truth={t:d['label_'+t].copy()for t in ST.TARGETS}
    # Align handover labels with these synthetic class targets.
    d['label_tip_in_hole']=np.isin(truth['t2'],[2,3,4]);d['label_legacy_jam_in_hole']=d['label_tip_in_hole'].copy()
    report=RP.compare(d,truth,np.zeros(len(d['window_end'])))
    assert all(v['different']==0 for v in report['decisions'].values())
    nominal=RP.compare(d,RP.dummy_predictions(d),np.zeros(len(d['window_end'])))
    assert nominal['decisions']['seated']['different']>0
    with pytest.raises(ValueError):RP.compare(d,{**truth,'t2':np.full(len(d['window_end']),7)})
