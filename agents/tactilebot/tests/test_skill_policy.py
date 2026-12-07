"""CPU geometry checks; no Isaac imports."""
import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hdmi_gates'))
from skill_policy import tilt_correction, relative_tilt, rotation


@pytest.mark.parametrize('tilt', [[.4, -.2], [-5, 3], [0, 0], [0, -2]])
def test_correction_sign_and_norm(tilt):
    axis = rotation([*tilt, 0]) @ [0., 0., 1.]
    rel = relative_tilt(axis)
    np.testing.assert_allclose(rel, tilt, atol=1e-12)
    v = tilt_correction(rel, .7, .3)
    assert np.linalg.norm(v) <= .3 + 1e-12
    after = relative_tilt(rotation(v) @ axis)
    assert np.linalg.norm(after) <= np.linalg.norm(rel)
    if np.linalg.norm(rel):
        assert np.linalg.norm(after) < np.linalg.norm(rel)


def test_rotation_about_tip_from_collector():
    # Execute the actual closure with numpy Pose/robot doubles.
    import ast
    from types import SimpleNamespace as NS
    import skill_policy as SP
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_g2b')
    fn = next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == 'rotate_about_tip')

    class Pose:
        def __init__(self, p, q):
            self.p, self.R = np.asarray(p), q
        def to_transformation_matrix(self):
            m = np.eye(4)
            m[:3, :3], m[:3, 3] = self.R, self.p
            return m
        @classmethod
        def from_matrix(cls, m):
            return cls(m[:3, 3], m[:3, :3])
        def inv(self):
            return self.from_matrix(np.linalg.inv(self.to_transformation_matrix()))

    pivot = np.array([.02, -.01, .12])
    R = rotation([.4, -.3, 0])
    local_tip = np.array([0., 0., -.02])
    plug = Pose(pivot - R @ local_tip, R)
    hand = Pose([.001, -.002, .03], rotation([0, 5, 0]))
    command = Pose.from_matrix(plug.to_transformation_matrix() @ hand.inv().to_transformation_matrix())
    robot = NS(root_pose=Pose(np.zeros(3), np.eye(3)))
    env = dict(np=np, SP=SP, Pose=Pose, robot=robot, commanded_ee_pose=lambda: command,
               tip=lambda: (pivot, pivot[2]),
               task=NS(_update_render=lambda: None, prism=NS(get_pose=lambda: plug)),
               t3d=NS(quaternions=NS(mat2quat=lambda m: m)))
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<closure>', 'exec'), env)
    goal = env['rotate_about_tip'](tilt_correction(relative_tilt(R[:, 2]), .7, .3))
    result = goal.to_transformation_matrix() @ hand.to_transformation_matrix()
    np.testing.assert_allclose(result[:3, 3] + result[:3, :3] @ local_tip, pivot, atol=1e-12)
    assert np.linalg.norm(relative_tilt(result[:3, 2])) < np.linalg.norm(relative_tilt(R[:, 2]))


@pytest.mark.parametrize('gain,cap', [(0,.3),(1.1,.3),(.7,0)])
def test_invalid(gain, cap):
    with pytest.raises(ValueError):
        tilt_correction([1, 0], gain, cap)


@pytest.mark.parametrize('oracle,kind,limit,expected,ncorr', [
    ('none','in_hole',8,'in_hole_jam',0), ('tilt','in_hole',8,'seated',1),
    ('tilt','edge',8,'seated',1), ('tilt','in_hole',0,'in_hole_jam',0),
    ('tilt','cap',8,'cap',0), ('tilt','seated_jam',8,'seated',0),
    ('face','edge',8,'seated',1)])
def test_skill_episode_cpu(oracle, kind, limit, expected, ncorr):
    import ast
    import time
    from types import SimpleNamespace as NS
    import skill_policy as SP
    import skill_verify as SV
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_g2b')
    fn = next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == 'run_skill_episode')
    state = dict(depth=0., force=0., tilt=np.array([.4, -.2]), time=0., corrected=False)
    moves = []
    task = NS(_update_render=lambda: None, _q_cmd=np.zeros(7), phase='push', step_count=0,
              uipc_sim=NS(cfg=NS(contact=NS(d_hat=.0005))),
              hole_pose=NS(R=np.eye(3), p=np.zeros(3)),
              inhand_rotvec_deg=lambda: np.zeros(3), inhand_offset_mm=lambda: np.zeros(3))
    task.prism = NS(get_pose=lambda: NS(R=rotation([*state['tilt'], 0])))

    class Tensor:
        def detach(self): return self
        def cpu(self): return self
        def numpy(self): return np.zeros(3)

    robot = NS(get_ee_pose=lambda: None, get_gripper_center_pose=lambda: NS(p=np.array([0.,0.,-state['depth']/1000])),
               root_pose=NS(R=np.eye(3)), robot=NS(data=NS(joint_pos=np.zeros((1,7)))), _arm_ids=list(range(7)),
               planner=NS(motion_gen=NS(kinematics=NS(get_state=lambda q: NS(ee_position=[Tensor()])))))
    rec = NS(rows=[])
    rec.start = lambda: rec.rows.clear()
    rec.stop = lambda: rec.rows
    rec.snapshot = lambda: dict(task._skill_truth(), phase=task.phase, time_s=state['time'])

    def log():
        state['time'] += .1
        task.step_count += 1
        rec.rows.append(rec.snapshot())
    task._step = lambda save: log()
    last = {'signed': 0.}
    def force():
        last['signed'] = state['force']
        return state['force'], state['force']
    def shift(delta, phase, **kw):
        moves.append((phase, np.array(delta)))
        task.phase = phase
        if phase == 'push':
            state['depth'] = 9.6 if state['corrected'] else 9.3 if kind == 'seated_jam' else 1. if kind == 'edge' else 6.
            state['force'] = 46. if kind == 'cap' else 25.
            for _ in range(10):
                log()
                if state['force'] >= kw['cap']:
                    return 'cap'
                if kw['until']():
                    return 'clear'
            return 'contact'
        state['depth'] -= delta[2] * 1000
        if phase in ('skill_face_lift', 'skill_unload'):
            state['force'] = 1.
        log()
        return 'done'
    def travel(goal, phase, **kw):
        task.phase = phase
        state['tilt'] *= .3
        state['corrected'] = True
        log()
        return 'done'
    def align(xy):
        state['depth'], state['corrected'] = -1.5, True
        log()
        return [], None
    import json
    env = dict(np=np, time=time, json=json, SP=SP, SV=SV, task=task, robot=robot, rec=rec, normal=np.array([0,0,1]),
               tip=lambda: (np.array([0,0,-state['depth']/1000]), -state['depth']/1000),
               force=force, last=last, top=0., hole_depth=.00991, dt=.1, CLEAR=.0015,
               args=NS(skill_oracle=oracle, skill_max_rot=limit, skill_gain=.7, skill_step_deg=.3,
                       g2c_overtravel_mm=2, g2c_stop_n=40., g2c_cap_n=45., eps_velocity=.001),
               speed=.001, shift=shift, travel=travel, rotate_about_tip=lambda v: v,
               align_placement=align, correct_xy=lambda xy: True, seed=1, grasp_rot=0., grip={},
               ee_log=lambda a, b: {}, commanded_ee_pose=lambda q: None)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<episode>', 'exec'), env)
    e = env['run_skill_episode'](True)
    assert e['outcome'] == expected
    assert 'residual_axial_out_mm' not in e # Default off: no new end motion or residual row.
    assert not any(p.startswith('skill_withdraw_residual') for p,_ in moves)
    assert len(e['corrections']) == ncorr
    assert not hasattr(task, '_skill_truth')
    if ncorr:
        assert e['corrections'][0]['kind'] == kind
        assert 'truth_force_N' in e['corrections'][0]['after']
    if expected == 'seated':
        assert e['seated_threshold_step'] is not None and e['seated_confirmed']
        assert sum(r['phase']=='skill_seat_confirm' for r in e['trace']) >= 4
        assert e['final_min_tip_depth_mm'] > e['unloaded_min_tip_depth_mm']
        assert e['unloaded'] and e['residual_axial_mm']==0.
        assert any(p=='skill_seat_confirm' and np.linalg.norm(d)<=.001+1e-12 for p,d in moves)
    if oracle == 'face':
        phases=[p for p,_ in moves]
        assert phases.index('skill_face_lift') < phases.index('skill_face_translate')
        assert e['corrections'][0]['edge_accepted'] and e['corrections'][0]['lift_clear']
    if kind == 'in_hole':
        assert all(np.allclose(delta[:2], 0) for _, delta in moves)
        assert all(delta[2] <= .001 for phase, delta in moves if phase == 'skill_relief')


def test_commanded_pivot_preserves_deflection():
    from skill_policy import rotate_pose_about_point
    # Measured EE is 2 degrees and 1 mm away from the command under load.
    command_p, command_R = np.array([.2, -.1, .4]), rotation([170, 2, -5])
    actual_R = rotation([1.5, -1.2, .4]) @ command_R
    actual_p = command_p + np.array([.001, -.0005, -.0008])
    tip = np.array([.2, -.1, .2])
    rv = np.array([.107, .280, 0])
    p, R = rotate_pose_about_point(command_p, command_R, tip, rv)
    delta = rotation(rv)
    np.testing.assert_allclose(R @ command_R.T, delta, atol=1e-12)
    np.testing.assert_allclose(p, tip + delta @ (command_p - tip))
    # If the measured pose follows the same delta, its body-frame deflection is unchanged.
    actual_p1, actual_R1 = rotate_pose_about_point(actual_p, actual_R, tip, rv)
    np.testing.assert_allclose(R.T @ actual_R1, command_R.T @ actual_R, atol=1e-12)
    np.testing.assert_allclose(R.T @ (actual_p1 - p), command_R.T @ (actual_p - command_p), atol=1e-12)
    wrong_p, wrong_R = rotate_pose_about_point(actual_p, actual_R, tip, rv)
    assert np.linalg.norm(wrong_R - R) > .01
    assert np.linalg.norm(wrong_p - p) > .001


def test_travel_starts_at_command_and_targets_command_frame():
    import ast
    import torch
    from scipy.spatial.transform import Rotation
    from types import SimpleNamespace as NS
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_g2b')
    funcs = [n for n in run.body if isinstance(n, ast.FunctionDef) and n.name in ('travel', 'line_deviation')]
    command_q = torch.tensor([.2, -.1, .4], dtype=torch.float64)
    command = NS(p=command_q.numpy(), R=rotation([1.5, -1.2, .4]))
    actual = NS(p=command.p + .001, R=np.eye(3))
    goal = NS(p=command.p + np.array([0, 0, .00005]), R=rotation([.107, .28, 0]) @ command.R)
    calls = []
    def straight(q0, p, R):
        calls.append((q0.clone(), p, R))
        return torch.stack([q0, q0])
    quat = np.roll(Rotation.from_matrix(command.R).as_quat(), 1)
    robot = NS(_arm_ids=[0,1,2], robot=NS(data=NS(joint_pos=torch.zeros((1,3)))),
               get_ee_pose=lambda: actual, get_gripper_center_pose=lambda: actual, set_arm=lambda *a, **kw: None,
               planner=NS(motion_gen=NS(kinematics=NS(get_state=lambda qs:
                   NS(ee_position=qs, ee_quaternion=torch.tensor(np.tile(quat, (len(qs),1))))))))
    task = NS(_q_cmd=command_q, plan_success=True, _update_render=lambda: None, _step=lambda _: None,
              _tactile_manager=NS(tactiles={f'{s}_tactile': NS(get_attach_pose=lambda: actual) for s in ('left','right')}))
    env = dict(np=np, torch=torch, robot=robot, task=task, dt=1/120, speed=.001,
               PATH_DEV_MAX=.0005, path_fixes=[], HOLD_RELIEF_MAX=600, force=lambda: (0,0),
               commanded_ee_pose=lambda q: command, straight_qs=straight,
               t3d=NS(quaternions=NS(quat2mat=lambda q: Rotation.from_quat(np.roll(q, -1)).as_matrix())))
    exec(compile(ast.Module(body=funcs, type_ignores=[]), '<travel>', 'exec'), env)
    assert env['travel'](goal, 'skill_rotate', straight=True, from_command=True) == 'done'
    np.testing.assert_allclose(calls[0][0], command_q)
    np.testing.assert_allclose(calls[0][1], goal.p)
    np.testing.assert_allclose(calls[0][2], goal.R, atol=1e-12)
    assert task._skill_rotate_goal is goal


def test_skill_ee_pose_logging():
    import ast
    from types import SimpleNamespace as NS
    from scipy.spatial.transform import Rotation
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'hdmi_gates/hdmi_lab.py').read_text())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_g2b')
    fn = next(n for n in run.body if isinstance(n, ast.FunctionDef) and n.name == 'ee_log')
    actual = NS(p=np.array([.2, .1, .3]), R=rotation([179, 0, 0]))
    cmd = NS(p=actual.p + .001, R=rotation([0, .3, 0]) @ actual.R)
    def axangle(m):
        v = Rotation.from_matrix(m).as_rotvec()
        a = np.linalg.norm(v)
        return (v / a, a) if a else (np.array([1.,0.,0.]), 0.)
    task = NS(phase='push', _skill_rotate_goal=cmd)
    env = dict(np=np, task=task, t3d=NS(axangles=NS(mat2axangle=axangle)))
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<ee log>', 'exec'), env)
    row = env['ee_log'](actual, cmd)
    np.testing.assert_allclose(row['truth_ee_error_rotvec_deg'], [0, .3, 0], atol=1e-12)
    np.testing.assert_allclose(rotation(row['truth_ee_actual_rotvec_deg']), actual.R, atol=1e-12)
    assert row['truth_ee_goal_pos_m'] is None
    task.phase = 'skill_rotate'
    row = env['ee_log'](actual, cmd)
    assert row['truth_ee_goal_pos_m'] == cmd.p.tolist()
    np.testing.assert_allclose(rotation(row['truth_ee_goal_rotvec_deg']), cmd.R, atol=1e-12)


@pytest.mark.parametrize('direction', [0,45,90,180,225,270,315])
def test_start_tilt_axis_leans_toward_direction(direction):
    from skill_policy import start_vectors
    offset, rv = start_vectors(1., direction, 1., direction)
    u = np.array([np.cos(np.deg2rad(direction)), np.sin(np.deg2rad(direction))])
    np.testing.assert_allclose(offset, np.r_[u, 0], atol=1e-12)
    axis = rotation(rv) @ [0.,0.,1.]
    np.testing.assert_allclose(axis[:2], np.sin(np.deg2rad(1.))*u, atol=1e-12)
    np.testing.assert_allclose(relative_tilt(axis), rv[:2], atol=1e-12)


def test_start_command_composition_does_not_change_inhand():
    from skill_policy import start_vectors, rotate_pose_about_point
    offset,rv=start_vectors(1.,45.,1.,225.)
    ee_p=np.array([.3,.1,.2]);ee_R=rotation([177,2,-3]);tip=np.array([.3,.1,.05])
    inhand=np.eye(4);inhand[:3,:3]=rotation([.3,-.2,.1]);inhand[:3,3]=[.01,0,-.13]
    delta=offset/1000;tp=tip+delta
    p,R=rotate_pose_about_point(ee_p+delta,ee_R,tp,rv)
    command=np.eye(4);command[:3,:3]=ee_R;command[:3,3]=ee_p
    goal=np.eye(4);goal[:3,:3]=R;goal[:3,3]=p
    rigid=np.eye(4);rigid[:3,:3]=rotation(rv);rigid[:3,3]=tp-rotation(rv)@tip
    np.testing.assert_allclose(goal@inhand,rigid@command@inhand,atol=1e-12)
    np.testing.assert_allclose(np.linalg.inv(goal)@(rigid@command@inhand),inhand,atol=1e-12)


@pytest.mark.parametrize('offset,tilt', [([1,0],[.2,-.3]),([3,4],[2,0]),([0,0],[0,0])])
def test_face_truth_vector_and_caps(offset,tilt):
    from skill_policy import face_correction
    xy,rv=face_correction(offset,tilt)
    assert np.linalg.norm(xy)<=2.+1e-12 and np.linalg.norm(rv)<=1.+1e-12
    np.testing.assert_allclose(xy[:2],-np.asarray(offset)*min(1.,2./max(np.linalg.norm(offset),1e-12)))
    np.testing.assert_allclose(rv,tilt_correction(tilt,1.,1.))


@pytest.mark.parametrize('errors,outcomes,tilt_error,expected_valid', [
    ([.225, 0.], ['done'], 0., True),
    ([.4, .25, .18, .01], ['done'] * 3, 0., True),
    ([.4, .3, .2, .16], ['done'] * 3, 0., False),
    ([.4, .01], ['cap'], 0., False),
    ([.1], [], .151, False),
    ([.1], [], .149, True),
])
def test_actual_start_setup_uses_current_drive_and_hole_frame(errors, outcomes, tilt_error, expected_valid):
    import ast,json,torch
    from types import SimpleNamespace as NS
    import skill_policy as SP
    import skill_verify as SV
    tree=ast.parse((Path(__file__).resolve().parents[1]/'hdmi_gates/hdmi_lab.py').read_text())
    run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_g2b')
    fn=next(n for n in run.body if isinstance(n,ast.FunctionDef) and n.name=='skill_start_setup')
    hole_R=rotation([0,0,90]);target=torch.arange(7,dtype=torch.float64)/10
    robot=NS(_arm_ids=list(range(7)),robot=NS(data=NS(joint_pos_target=target[None])))
    pose=NS(p=np.zeros(3), R=np.eye(3))
    task=NS(hole_pose=NS(R=hole_R,p=np.zeros(3)),_q_cmd=torch.zeros(7),
            _update_render=lambda:None,
            prism=NS(vertices=np.array([[0.,0.,0.],[0.,0.,.01]]),get_pose=lambda:pose))
    calls=[];xy,rv=SP.start_vectors(1.,45.,1.,225.)
    # before, translated/pre-rotation pivot, post-tilt, then each correction.
    positions=[np.zeros(2),xy[:2]]+[xy[:2]+[e,0] for e in errors]
    def geometry():
        value=positions.pop(0)
        pose.p=hole_R@np.r_[value/1000,0.]
        return dict(truth_tip_offset_xy_mm=[9.,9.],truth_rel_tilt_deg=(rv[:2]+[tilt_error,0]).tolist(),
                    truth_inhand_rotvec_deg=[0,0,0],truth_inhand_offset_mm=[0,0,0])
    remaining=list(outcomes)
    def move(goal,phase,**kw):
        np.testing.assert_allclose(task._q_cmd,target)
        assert kw['from_command'] and kw['straight']
        calls.append((goal,phase))
        return remaining.pop(0) if phase=='skill_start_recenter' else 'done'
    def rotate(v,tip_world):
        np.testing.assert_allclose(tip_world,hole_R@(xy/1000),atol=1e-12)
        return v
    env=dict(np=np,json=json,SP=SP,SV=SV,robot=robot,task=task,speed=.001,
        args=NS(skill_start_offset_mm=1.,skill_start_offset_dir_deg=45.,skill_start_tilt_deg=1.,skill_start_tilt_dir_deg=225.,g2c_cap_n=45.),
        skill_geometry=geometry,shift=move,travel=move,rotate_about_tip=rotate)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<start>','exec'),env)
    assert env['skill_start_setup']() == expected_valid
    np.testing.assert_allclose(calls[0][0],hole_R@(xy/1000),atol=1e-12)
    np.testing.assert_allclose(calls[1][0],hole_R@rv,atol=1e-12)
    for call,error in zip(calls[2:],errors):
        np.testing.assert_allclose(call[0],hole_R@[-error/1000,0,0],atol=1e-12)
    assert len(calls)==2+len(outcomes)
    assert not positions and not remaining
    assert len(task._skill_start['recenter_iterations'])==len(outcomes)
    assert task._skill_start['offset_error_mm']==pytest.approx(errors[-1])
    assert task._skill_start['after']['truth_tip_offset_xy_mm']==[9.,9.]


@pytest.mark.parametrize('direction',[90,180,270,225,315])
def test_setup_recenter_preserves_tilt_and_centroid_membership(direction):
    from skill_policy import setup_tip_translation, start_vectors
    # Include vertices near the world-z selection boundary: tilt changes the
    # centroid's body-frame location even for a perfect rigid rotation.
    vertices=np.array([[x,y,z] for x in [-.003,.003] for y in [-.006,.006]
                       for z in [0,.00099,.00101,.013]])
    centroid=lambda v:v[v[:,2]<v[:,2].min()+.001].mean(0)
    pivot=centroid(vertices)
    xy,rv=start_vectors(1,45,1,direction)
    R=rotation(rv)
    tilted=(vertices-pivot)@R.T+pivot
    correction=setup_tip_translation(xy[:2],centroid(tilted)[:2]*1000)
    result=tilted+correction
    np.testing.assert_allclose(centroid(result)[:2]*1000,xy[:2],atol=1e-12)
    np.testing.assert_allclose(result[1]-result[0],tilted[1]-tilted[0],atol=1e-12)
    np.testing.assert_allclose(relative_tilt(R[:,2]),rv[:2],atol=1e-12)


def test_body_fixed_setup_reference_continuous_across_asset_vertex_cutoff():
    import json
    from skill_policy import setup_tip_reference, setup_tip_world
    data=json.loads((Path(__file__).resolve().parents[1]/
                     'var/hdmi_gates/skill/s1c_asset_geometry.json').read_text())
    vertices=np.asarray(data['HDMI'][0]['surface_points'])
    reference=setup_tip_reference(vertices,np.zeros(3),np.eye(3))
    old=[];fixed=[]
    for y in [-1.028,-1.030,-1.031,-1.032,-1.034,-1.037]:
        R=rotation([.00324,y,0]);p=np.array([.12,-.03,.04])
        world=vertices@R.T+p
        old.append(world[world[:,2]<world[:,2].min()+.001].mean(0))
        fixed.append(setup_tip_world(reference,p,R))
        np.testing.assert_allclose(fixed[-1],reference.mean(0)@R.T+p,atol=1e-15)
    assert np.linalg.norm(np.diff(old,axis=0)[:,:2],axis=1).max()*1000 > .15
    assert np.linalg.norm(np.diff(fixed,axis=0),axis=1).max()*1000 < .002


def test_body_fixed_setup_reference_freezes_pretilt_pose_in_body_frame():
    from skill_policy import setup_tip_reference, setup_tip_world
    vertices=np.array([[.001,.002,0.],[-.003,.004,.0009],[.002,-.006,.0011]])
    R=rotation([0,0,37]);p=np.array([.1,.2,.3])
    world=vertices@R.T+p
    reference=setup_tip_reference(world,p,R)
    np.testing.assert_allclose(reference,vertices[:2],atol=1e-15)
    for rv in [[1,0,0],[0,-1,0],[.001,-1.03,0]]:
        R=rotation(rv)
        np.testing.assert_allclose(setup_tip_world(reference,p,R),
                                   (vertices[:2]@R.T+p).mean(0),atol=1e-15)


def test_confirmation_cap_does_not_add_hold_steps():
    import ast,json
    from types import SimpleNamespace as NS
    tree=ast.parse((Path(__file__).resolve().parents[1]/'hdmi_gates/hdmi_lab.py').read_text())
    run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_g2b')
    episode=next(n for n in run.body if isinstance(n,ast.FunctionDef) and n.name=='run_skill_episode')
    fn=next(n for n in episode.body if isinstance(n,ast.FunctionDef) and n.name=='confirm_seating')
    def forbidden_step(_):raise AssertionError('must not step past cap')
    task=NS(step_count=10,_step=forbidden_step);rec=NS(rows=[{}]);seating={'threshold_commanded_travel_mm':10.}
    end=dict(truth_commanded_travel_mm=10.1,truth_seated_confirmed=True,truth_min_tip_depth_mm=9.4,
             truth_force_N=46.,truth_normal_force_N=45.)
    def shift(delta,phase,**kw):
        np.testing.assert_allclose(delta,[0,0,-.0009],atol=1e-12)
        assert kw['stop_normal']==40 and kw['cap']==45 and kw['from_command']
        return 'cap'
    env=dict(np=np,json=json,truth=lambda:end,seating=seating,task=task,rec=rec,normal=np.array([0,0,1.]),
             args=NS(g2c_stop_n=40,g2c_cap_n=45),dt=1/120,shift=shift,force=lambda:(45,46))
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<confirmation>','exec'),env)
    assert env['confirm_seating']()=='cap'
    assert seating['confirmation_hold_duration_s']==0 and rec.rows[-1]['skill_event']=='cap'


def test_s1b_grid_is_refused_after_failed_smoke(monkeypatch,tmp_path):
    import json
    import skill_s1b_run as R
    report=tmp_path/'s1b_smoke/try1';report.mkdir(parents=True)
    (report/'smoke_report.json').write_text(json.dumps({'passed':False}))
    monkeypatch.chdir(tmp_path);monkeypatch.setattr(R,'BASE',tmp_path);monkeypatch.setattr(R,'ROOT',tmp_path)
    monkeypatch.setattr(sys,'argv',['skill_s1b_run.py','grid'])
    def forbidden(*a,**kw):raise AssertionError('grid must not launch after failed smoke')
    monkeypatch.setattr(R,'run_condition',forbidden)
    with pytest.raises(RuntimeError,match='Smoke has not passed'):
        R.main()
    c=R.conditions()
    assert len(c)==18 and len({x[0] for x in c})==18


@pytest.mark.parametrize('residual,settle_drift,cap',[(.25,False,False),(.6,False,False),(.25,True,False),(.25,False,True)])
def test_actual_withdraw_end_step_is_straight_and_provisional_does_not_control_it(residual,settle_drift,cap):
    import ast,json
    from types import SimpleNamespace as NS
    import skill_policy as SP
    import skill_verify as SV
    tree=ast.parse((Path(__file__).resolve().parents[1]/'hdmi_gates/hdmi_lab.py').read_text())
    run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_g2b')
    episode=next(n for n in run.body if isinstance(n,ast.FunctionDef) and n.name=='run_skill_episode')
    fn=next(n for n in episode.body if isinstance(n,ast.FunctionDef) and n.name=='measure_withdraw_residual')
    baseline=dict(step=0,phase='settle',truth_force_N=.1,truth_min_tip_depth_mm=-1.5,
                  truth_inhand_offset_mm=[0,0,0],truth_inhand_rotvec_deg=[0,0,0])
    loaded=dict(baseline,step=1,phase='push',truth_force_N=40.,truth_min_tip_depth_mm=9.4,
                truth_inhand_offset_mm=[0,0,1.2],truth_inhand_rotvec_deg=[.5,0,0])
    state=dict(baseline,step=2,phase='skill_unload',truth_force_N=1.7,truth_min_tip_depth_mm=4.,
               truth_inhand_offset_mm=[0,0,.33],truth_inhand_rotvec_deg=[.13,0,0])
    rec=NS(rows=[baseline,loaded,dict(state)]);task=NS(step_count=2,phase='skill_unload');moves=[];holds=[0]
    def truth():return dict(state,step=task.step_count,phase=task.phase)
    def shift(delta,phase,**kw):
        assert kw['from_command'] and kw['straight'] and kw['cap']==45.
        np.testing.assert_allclose(delta[:2],0);assert delta[2]>0
        moves.append(phase);task.phase=phase;task.step_count+=1
        if cap:state.update(truth_force_N=46.)
        else:state.update(truth_force_N=.05,truth_min_tip_depth_mm=-.6,
                          truth_inhand_offset_mm=[.01,.02,residual],truth_inhand_rotvec_deg=[0,0,.1])
        rec.rows.append(truth())
        assert kw['until']() is (not cap)
        return 'cap' if cap else 'clear'
    def step(_):
        assert not cap # No extra hold step after the hard cap.
        holds[0]+=1;task.step_count+=1
        if settle_drift and holds[0]==36:state['truth_min_tip_depth_mm']=-.49
        rec.rows.append(truth())
    task._step=step
    env=dict(np=np,json=json,SP=SP,SV=SV,task=task,rec=rec,normal=np.array([0,0,1.]),dt=1/120,
             terminal_trace_rows=2,args=NS(g2c_cap_n=45.),truth=truth,shift=shift,
             force=lambda:(state['truth_force_N'],state['truth_force_N']))
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<withdraw measurement>','exec'),env)
    m=env['measure_withdraw_residual']()
    assert m['loaded_peak_axial_mm']==1.2 and m['loaded_peak_inhand_deg']==pytest.approx(.5)
    if cap:
        assert holds[0]==0 and not m['withdraw_residual_valid'] and m['withdraw_provisional_accepted'] is None
    else:
        assert m['residual_axial_out_mm']==residual and m['residual_inhand_rot_out_deg']==pytest.approx(.1)
        assert m['withdraw_residual_valid'] and m['withdraw_provisional_accepted'] is (residual<=.3)
        assert len(moves)==(2 if settle_drift else 1)
        assert holds[0]==36*len(moves) and m['residual_out_hold_s']==pytest.approx(.3)
