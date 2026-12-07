import json
import numpy as np
import pytest
from test_skill_verify import rows
import skill_analyze as A


def test_synthetic_report(tmp_path, capsys):
    e = dict(schema='skill-v1', trace=rows(), hole_depth_mm=9.91, corrections=[])
    jam = dict(e, trace=rows((0, 2, 6)), corrections=[{'kind':'in_hole', 'before':rows()[0], 'after':rows()[1]}])
    jam['trace'][-1]['skill_event'] = 'jam'
    np.save(tmp_path / 'g2b_fake.npy', np.array([e, jam], dtype=object))
    report = A.analyze(tmp_path)
    assert report['success_rate'] == .5
    assert [x['outcome'] for x in report['episodes']] == ['seated', 'in_hole_jam']
    assert report['episodes'][1]['corrections'] == 1
    assert json.loads((tmp_path / 'report.json').read_text()) == report
    assert 'slip_mm=' in capsys.readouterr().out


def test_empty(tmp_path):
    assert A.analyze(tmp_path)['success_rate'] is None


def test_historical_extrema_from_recorded_contact(tmp_path):
    r = rows((0, 4, 9.33))
    for row in r:
        del row['truth_min_tip_depth_mm']
        del row['truth_d_hat_mm']
        row.update(slot_top_z=.015, plug_min_z=.015-(row['truth_depth_mm']+.1)/1000)
    r[-1]['skill_event'] = 'jam'
    np.save(tmp_path / 'g2b_old.npy', np.array([dict(schema='skill-v1', trace=r, hole_depth_mm=9.91, corrections=[])], dtype=object))
    a = A.analyze(tmp_path)
    assert a['success_rate_new'] is None and a['success_rate_legacy'] == 0
    log = tmp_path / 'old.log'
    log.write_text('[lab] uipc contact: Contact(d_hat=0.0005, eps_velocity=0.001)\n')
    a = A.analyze(tmp_path, log)
    assert a['success_rate_new'] == 1 and a['success_rate_legacy'] == 0
    assert a['episodes'][0]['min_tip_source'] == 'saved_slot_top_z_minus_plug_min_z'


def test_setup_failure_counts_as_attempt(tmp_path):
    (tmp_path/'results.json').write_text(json.dumps([dict(n_samples=0, status='invalid_placement', seed=1,
                                                        grasp_rot=-5, squeeze_target_N=60)]))
    a = A.analyze(tmp_path)
    assert a['attempts'] == 1 and a['success_rate_new'] == 0
    assert a['episodes'][0]['outcome'] == 'setup_failed'
    assert a['episodes'][0]['grasp_rot_deg'] == -5


def test_confirmed_report_excludes_unload_from_terminal_depth(tmp_path):
    r=rows((0,9.28,9.30), (0,.1,.2))
    r[-1]['truth_min_tip_depth_mm']=9.41
    for rr,z in zip(r,[0,.8,1.]):rr['truth_inhand_offset_mm']=[0,0,z]
    unload=dict(r[-1],truth_depth_mm=8.,truth_min_tip_depth_mm=8.1,truth_inhand_offset_mm=[0,0,.2],phase='skill_unload')
    before=dict(r[0],truth_tip_offset_xy_mm=[1.,0])
    after=dict(r[1],truth_tip_offset_xy_mm=[.02,.03],truth_rel_tilt_deg=[.01,.02])
    c=dict(kind='edge',before=before,rotate_before=before,after=after,lift_clear=True,
           inhand_change=dict(inhand_rotation_deg=.1,edge_accepted=True))
    e=dict(schema='skill-v1',trace=r+[unload],terminal_trace_rows=3,hole_depth_mm=9.91,d_hat_mm=.5,
           corrections=[c],seated_confirmed=True,final_min_tip_depth_mm=9.41,
           confirmation_force_N=31.,residual_axial_mm=.2,unload_force_N=1.,unloaded=True)
    np.save(tmp_path/'g2b_confirmed.npy',np.array([e],dtype=object))
    result=A.analyze(tmp_path);v=result['episodes'][0]
    assert v['final_min_tip_depth_mm']==9.41 and v['peak_axial_offset_mm']==1.
    assert v['residual_axial_mm']==.2 and v['edge_corrections']==1 and v['in_hole_corrections']==0
    assert v['truth_seated'] and v['seated_confirmed'] and not v['seated_legacy']
    assert result['success_rate_confirmed']==1.


def test_report_lowload_metric_is_primary_and_whole_is_informational(tmp_path):
    r=rows((0,0,0,9.4), (0,.1,.2,.3))
    for i,rr in enumerate(r):rr.update(step=i,phase='push')
    r[0].update(phase='settle',truth_force_N=1.,truth_inhand_rotvec_deg=[0,0,0])
    r[1].update(truth_force_N=40.,truth_inhand_rotvec_deg=[0,0,3.])
    r[2].update(phase='skill_face_rotate',truth_force_N=1.,truth_inhand_rotvec_deg=[0,0,.1])
    r[3]['truth_min_tip_depth_mm']=9.42
    c=dict(kind='edge',before=r[1],after=r[2],rotate_before=r[2])
    e=dict(schema='skill-v1',trace=r,corrections=[c],hole_depth_mm=9.91,d_hat_mm=.5)
    np.save(tmp_path/'g2b_lowload.npy',np.array([e],dtype=object))
    v=A.analyze(tmp_path)['episodes'][0]
    assert v['max_inhand_rotation_per_correction_deg']==pytest.approx(.1)
    assert v['max_whole_loaded_to_unloaded_deg']==pytest.approx(2.9)
    assert v['inhand_lowload_all_accepted']


def test_out_residual_is_separate_from_loaded_peak_and_inside_hole_measure(tmp_path):
    r=rows((0,9.28,9.30), (0,.1,.2))
    for i,rr in enumerate(r):rr.update(step=i,truth_inhand_offset_mm=[0,0,float(i)/2])
    r[-1]['truth_min_tip_depth_mm']=9.41
    inside=dict(r[-1],step=3,phase='skill_unload',truth_min_tip_depth_mm=4.,truth_force_N=1.7,truth_inhand_offset_mm=[0,0,.33])
    outside=dict(inside,step=4,phase='skill_withdraw_residual_hold',truth_min_tip_depth_mm=-.6,
                 truth_force_N=.05,truth_inhand_offset_mm=[0,0,2.],truth_inhand_rotvec_deg=[0,0,2.])
    e=dict(schema='skill-v1',trace=r+[inside,outside],terminal_trace_rows=3,hole_depth_mm=9.91,d_hat_mm=.5,corrections=[],
           seated_confirmed=True,final_min_tip_depth_mm=9.41,residual_axial_mm=.33,unload_force_N=1.7,
           unloaded_min_tip_depth_mm=4.,residual_plug_still_in_hole=True,
           residual_axial_out_mm=2.,residual_inhand_rot_out_deg=2.,residual_out_force_N=.05,
           residual_out_min_tip_depth_mm=-.6,withdraw_residual_valid=True,withdraw_provisional_accepted=False)
    np.save(tmp_path/'g2b_outside.npy',np.array([e],dtype=object))
    v=A.analyze(tmp_path)['episodes'][0]
    assert v['outcome']=='seated' and v['final_min_tip_depth_mm']==9.41
    assert v['peak_axial_offset_mm']==1. and v['loaded_peak_inhand_deg']==pytest.approx(.2)
    assert v['residual_axial_mm']==.33 and 'confounded by hole friction' in v['residual_axial_note']
    assert v['residual_axial_out_mm']==2. and v['residual_out_force_N']==.05
    assert v['withdraw_residual_valid'] and not v['withdraw_provisional_accepted'] # Reporting does not change seating.
