import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'hdmi_gates'))
from skill_vis_audit import parse_heights, opening_projection, save_camera


def test_heights_clearance_and_descending():
    assert parse_heights('5,40,10,20') == [40,20,10,5]
    for s in ['0','4','nan','inf','5,5','100','']:
        with pytest.raises(ValueError):parse_heights(s)


def test_project_metric_scale_and_foreshortening():
    K=np.diag([1000.,1000.,1.]);points=np.array([[-.003,-.008,1.],[.003,.008,1.]])
    rep=opening_projection(points,K,np.zeros(3),np.eye(3),np.eye(3))
    assert rep['px_per_mm_min']==pytest.approx(1.)
    assert np.allclose(rep['pixel_bbox'],[[-3,-8],[3,8]])
    axes=np.array([[1,0,0],[0,.5,-np.sqrt(.75)],[0,np.sqrt(.75),.5]])
    assert opening_projection(points,K,np.zeros(3),np.eye(3),axes)['px_per_mm_min']==pytest.approx(.5)
    assert opening_projection(-points,K,np.zeros(3),np.eye(3),axes)['px_per_mm_min']==0


def test_save_round_trip_and_extrinsic_convention(tmp_path):
    K=np.diag([1000.,1000.,1.]);pos=np.array([1.,2.,3.]);R=np.diag([-1.,-1.,1.])
    points=np.array([[1.,2.,4.],[1.001,2.001,4.]])
    rgb=np.zeros((3,4,4),np.uint8);depth=np.ones((3,4),np.float32)
    save_camera(tmp_path,'head',rgb,depth,K,pos,R,points,np.eye(3))
    data=np.load(tmp_path/'head_rgbd.npz')
    assert np.array_equal(data['rgb'],rgb)
    assert np.array_equal(data['depth_m'],depth)
    assert np.allclose(data['camera_to_world'][:3,3],pos)
    assert np.allclose(data['camera_to_world'][:3,:3],R)
    assert (tmp_path/'head_rgb.png').exists()


def test_capture_wilson_handles_small_sample():
    from skill_s4_capture import wilson
    assert wilson(0,0)==[None,None]
    low, high=wilson(10,10)
    assert .7 < low < .8
    assert high==pytest.approx(1.)


def test_capture_radius_not_invented_when_no_high_probability():
    from skill_s4_capture import fit
    rows=[dict(offset_mm=r,tilt_deg=t,captured=success) for r in [0,.5,1,2] for t in [0,1] for success in [False,True]]
    result=fit(rows)
    assert result['r95_mm'] is None
    assert result['r90_mm'] is None


def test_side_poses_exact_hole_frame_grid():
    from skill_vis_audit import audit_poses
    poses = audit_poses('side')
    assert len(poses) == len({p['name'] for p in poses}) == 16
    expected = {(x, y, h) for h in (3., 5.) for r in (8., 10.)
                for x, y in ((r, 0.), (-r, 0.), (0., r), (0., -r))}
    assert {(p['x_mm'], p['y_mm'], p['height_mm']) for p in poses} == expected
    assert len(audit_poses('40,20,10,5,side')) == 20
    assert [p['height_mm'] for p in audit_poses('5,40')] == [40, 5]
    with pytest.raises(ValueError):audit_poses('3')


def test_fixture_separation_bound_checks_all_vertices():
    from skill_vis_audit import plane_clearance
    fixture = np.array([[0, 0, .01], [0, 0, .02]])
    assert plane_clearance([[0, 0, .023], [0, 0, .03]], fixture, [0, 0, 1]) == pytest.approx(.003)
    with pytest.raises(RuntimeError):plane_clearance([[0, 0, .0205]], fixture, [0, 0, 1])


def test_contour_uses_body_lowest_face_and_uniform_perimeter():
    from skill_vis_audit import lowest_face_contour, contour_visibility
    vertices = np.array([[x, y, z] for x in (-.001, .001) for y in (-.002, .002) for z in (0., .01)])
    contour = lowest_face_contour(vertices)
    assert contour.shape == (256, 3)
    assert np.all(contour[:, 2] == 0)
    assert np.all(np.isclose(abs(contour[:, 0]), .001) | np.isclose(abs(contour[:, 1]), .002))
    K = np.array([[1000., 0, 10.], [0, 1000., 10.], [0, 0, 1.]])
    points = contour + [0, 0, 1.]
    full = contour_visibility(points, np.ones((20, 20)), K, np.zeros(3), np.eye(3))
    assert full['visible_frac'] == 1.
    blocked = contour_visibility(points, np.full((20, 20), .9), K, np.zeros(3), np.eye(3))
    assert blocked['visible_frac'] == 0.
    assert blocked['in_view_frac'] == 1.


def test_output_check_requires_rc_and_each_pose_camera_artifact(tmp_path):
    import json
    from skill_vis_audit import audit_poses
    from skill_s4_vis_run import output_errors
    assert output_errors(0, tmp_path, '5')  # Simulator may swallow an import exception.
    pose = audit_poses('5')[0]
    camera = dict(visible_frac=.7, px_per_mm_min=6., plug_tip_contour={'visible_frac':.5})
    row = dict(pose=pose, cameras={'head':camera, 'wrist':camera})
    (tmp_path/'visibility_audit.json').write_text(json.dumps({'heights':[row]}))
    directory = tmp_path/pose['name'];directory.mkdir()
    (directory/'visibility.json').write_text(json.dumps(row))
    for name in ('head', 'wrist'):
        for suffix in ('rgb.png', 'rgbd.npz', 'calibration.json'):
            (directory/f'{name}_{suffix}').write_bytes(b'artifact')
    assert output_errors(0, tmp_path, '5') == []
    assert output_errors(1, tmp_path, '5')
    assert output_errors(0, tmp_path, '5,side')
    (directory/'wrist_rgbd.npz').unlink()
    assert output_errors(0, tmp_path, '5')
    (directory/'visibility.json').unlink()
    assert output_errors(0, tmp_path, '5')


def test_environ_retry_waits_for_exec_and_environment():
    from types import SimpleNamespace
    from skill_s4_vis_run import verify_environment
    elapsed = [0.]
    child = SimpleNamespace(pid=123, poll=lambda:None)
    command = ['python', '-u', 'hdmi_lab.py']
    def read(name):
        if name == 'cmdline':
            return b'parent\0' if elapsed[0] < .2 else b'python\0-u\0hdmi_lab.py\0'
        return b'' if elapsed[0] < .4 else b'DISPLAY=:0\0OMP_NUM_THREADS=4\0'
    def sleep(seconds):elapsed[0] += seconds
    result = verify_environment(child, command, read=read, clock=lambda:elapsed[0], sleep=sleep)
    assert result == {'DISPLAY':':0', 'OMP_NUM_THREADS':'4'}
    assert elapsed[0] >= .4
    with pytest.raises(RuntimeError):
        verify_environment(child, command, timeout=.2, read=lambda _:b'', clock=lambda:elapsed[0], sleep=sleep)
    child.poll = lambda:0
    with pytest.raises(RuntimeError):verify_environment(child, command, read=lambda _:b'')
