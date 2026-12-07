import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hdmi_gates'))
import skill_verify as V


def rows(depths=(0, 4, 9.5), offsets=(0, .1, .2)):
    return [dict(truth_depth_mm=d, truth_min_tip_depth_mm=d, truth_d_hat_mm=.5, truth_inhand_offset_mm=[p,0,0],
                 truth_inhand_rotvec_deg=[0,0,p], truth_rel_tilt_deg=[p,0],
                 truth_force_N=25., truth_proprio_travel_mm=p,
                 time_s=i*.3, phase='push') for i,(d,p) in enumerate(zip(depths, offsets))]


def test_boundaries():
    assert V.seated(9.41, 9.91)
    assert not V.seated(9.40, 9.91)
    assert V.jam_kind(1.499) == 'edge'
    assert V.jam_kind(1.5) == V.observable_jam_kind(1.5) == 'in_hole'


def test_slip_only_before_seating():
    r = rows((0, 9.5, 9.6), (0, 2, 4))
    v = V.episode_verdict(r, 9.91)
    assert v['outcome'] == 'seated' and v['inhand_ok']
    marked = [dict(x, truth_seated=x['truth_depth_mm'] >= 9.41) for x in r]
    assert not V.inhand_ok(marked, until_seated=False)[0]
    r = rows((0, 4, 9.5), (0, .4, .5))
    assert not V.episode_verdict(r, 9.91)['inhand_ok']
    r = rows()
    r[1]['truth_inhand_rotvec_deg'] = [1,0,0]
    assert not V.inhand_ok(r)[0]


@pytest.mark.parametrize('event,depth,outcome', [('jam',1,'edge_jam'), ('jam',2,'in_hole_jam'),
                                                ('cap',9.8,'cap'), ('timeout',3,'timeout')])
def test_verdict(event, depth, outcome):
    r = rows((0, 1, depth))
    r[-1]['skill_event'] = event
    assert V.episode_verdict(r, 9.91)['outcome'] == outcome


def test_empty_and_numpy():
    assert V.episode_verdict([], 10)['outcome'] is None
    assert not V.inhand_ok([])[0]
    assert V.inhand_ok(np.array(rows(), dtype=object))[0]


def test_stall_window():
    r = rows((0,0,0), (0,.001,.002))
    assert V.stalled(r)
    r[-1]['truth_force_N'] = 20
    assert not V.stalled(r)
    r[-1]['truth_force_N'] = 25
    r[-1]['truth_proprio_travel_mm'] = .04
    assert not V.stalled(r)
    r[-1]['truth_proprio_travel_mm'] = .002
    r[1]['phase'] = 'skill_rotate'
    assert not V.stalled(r)


@pytest.mark.parametrize('rot', [0, -5, 5])
def test_skill_parser_defaults(monkeypatch, rot):
    from test_g2c_analyze import collector_args
    a = collector_args(monkeypatch, ['g2b', '--out', 'unused', '--skill', '--grasp-rot-deg', str(rot),
                                      '--g2c-squeeze-n', '40'])
    assert a.eps_velocity == .001 and a.skill_gain == .7 and a.skill_max_rot == 8
    assert a.grasp_rot_deg == [rot] and a.g2c_align_tol_deg == .1


@pytest.mark.parametrize('extra', [['--g3'], ['--g2c'], ['--eps-velocity', '.003'],
                                   ['--skill-max-rot', '-1'], ['--skill-gain', 'nan']])
def test_skill_parser_rejects(monkeypatch, extra):
    from test_g2c_analyze import collector_args
    with pytest.raises(SystemExit):
        collector_args(monkeypatch, ['g2b', '--out', 'unused', '--skill', *extra])


def test_legacy_eps_optin(monkeypatch):
    from test_g2c_analyze import collector_args
    a = collector_args(monkeypatch, ['g2b', '--out', 'unused', '--skill', '--eps-velocity', '.003', '--legacy-eps'])
    assert a.eps_velocity == .003


def test_contact_aware_seating_and_legacy():
    assert V.seated_min_tip(9.26, 9.91, .5)
    assert not V.seated_min_tip(9.259, 9.91, .5)
    assert not V.seated_min_tip(9.26, 9.91, .4)
    r = rows((0, 4, 9.33))
    r[-1]['truth_min_tip_depth_mm'] = 9.435
    r[-1]['skill_event'] = 'jam'
    v = V.episode_verdict(r, 9.91)
    assert v['outcome'] == 'seated' and v['outcome_legacy'] == 'in_hole_jam'
    assert v['seated_new'] and not v['seated_legacy']


def test_saved_extrema_and_missing_evidence():
    r = rows((0, 4, 9.33))
    for row in r:
        del row['truth_min_tip_depth_mm']
        del row['truth_d_hat_mm']
    assert V.episode_verdict(r, 9.91)['outcome'] is None
    assert V.episode_verdict(r, 9.91, .5)['outcome'] is None
    for row in r:
        row.update(slot_top_z=.015, plug_min_z=.015-(row['truth_depth_mm']+.1)/1000)
    assert V.episode_verdict(r, 9.91)['outcome'] is None  # missing contact config
    assert V.episode_verdict(r, 9.91, .5)['outcome'] == 'seated'
    assert V.min_tip_depth(r[-1]) == pytest.approx(9.43)


def test_conflicting_config_and_axial_slip():
    with pytest.raises(ValueError, match='conflicting'):
        V.episode_verdict(rows(), 9.91, .4)
    r = rows((0, 4, 9.33))
    r[1]['truth_inhand_offset_mm'] = [0, 0, .8]
    v = V.episode_verdict(r, 9.91)
    assert v['max_axial_slip_mm'] == .8 and not v['inhand_ok']


def test_seating_confirmation_is_separate_and_contact_aware():
    assert V.seated_min_tip(9.26,9.91,.5)
    assert not V.seated_confirmed(9.26,9.91,.5)
    assert not V.seated_confirmed(9.3599,9.91,.5)
    assert V.seated_confirmed(9.36,9.91,.5)
    assert V.seated_confirmed(9.41,9.91,.5)
    assert not V.seated_confirmed(9.36,9.91,.4)
    # Legacy centroid label is untouched.
    assert not V.seated(9.36,9.91)


def test_edge_acceptance_and_so3_inhand_metrics():
    a=rows()[0];b=dict(a,truth_tip_offset_xy_mm=[.12,.1],truth_rel_tilt_deg=[.09,.1],
                     truth_inhand_offset_mm=[0,0,.3],truth_inhand_rotvec_deg=[.1,0,0])
    m=V.correction_metrics(a,b)
    assert m['edge_accepted'] and m['inhand_rotation_deg']==pytest.approx(.1)
    assert m['inhand_offset_change_mm']==[0,0,.3]
    assert not V.correction_metrics(a,dict(b,truth_tip_offset_xy_mm=[.201,0]))['edge_accepted']
    assert not V.correction_metrics(a,dict(b,truth_rel_tilt_deg=[.151,0]))['edge_accepted']


def test_lowload_reference_windows_last_low_force_and_inhole_minimum():
    def row(step, force, angle, offset, phase):
        return dict(step=step,truth_force_N=force,truth_inhand_rotvec_deg=[0,0,angle],
                    truth_inhand_offset_mm=offset,phase=phase)
    r=[row(0,.5,0,[0,0,0],'settle'),
       row(1,.2,.8,[0,0,.8],'push'), # must NOT replace first baseline
       row(9,40,5,[0,0,1.2],'push'),
       row(10,.2,.10,[.01,0,.08],'skill_face_rotate'),
       row(11,1.8,.13,[.03,.04,.1],'settle'), # LAST <=2, not lowest force
       row(12,3.,.9,[1,0,1],'settle'),
       row(13,.1,9,[2,0,2],'push'), # must not enter previous post window
       row(19,40,6,[0,0,1.2],'push'),
       row(20,6,.18,[.04,.04,.12],'skill_rotate'),
       row(21,4,.20,[.06,.08,.15],'settle'), # min-force fallback
       row(22,5,.24,[.07,.09,.2],'settle'),
       row(23,.05,20,[3,0,3],'push'),
       row(24,.01,30,[4,0,4],'skill_unload')]
    cs=[dict(kind='edge',before=r[2],after=r[3]),dict(kind='in_hole',before=r[7],after=r[8])]
    a,b=V.correction_lowload_metrics(r,cs)
    assert a['inhand_lowload_before']['step']==0 and a['inhand_lowload_after']['step']==11
    assert a['inhand_lowload_change_deg']==pytest.approx(.13)
    assert a['inhand_lowload_axial_change_mm']==pytest.approx(.1)
    assert a['inhand_lowload_lateral_change_mm']==pytest.approx(.05)
    assert a['whole_loaded_to_unloaded_deg']==pytest.approx(4.9)
    assert b['inhand_lowload_before']['step']==11 and b['inhand_lowload_after']['step']==21
    assert b['inhand_lowload_after']['force_N']==4. and b['inhand_lowload_after']['minimum_force_fallback']
    assert b['inhand_lowload_change_deg']==pytest.approx(.07)
    assert b['inhand_lowload_axial_change_mm']==pytest.approx(.05)
    assert b['inhand_lowload_lateral_change_mm']==pytest.approx(.05)
    assert a['inhand_lowload_accepted'] and b['inhand_lowload_accepted']


def test_lowload_edge_does_not_use_loaded_or_final_unload_reference():
    r=[dict(step=i,phase=p,truth_force_N=f,truth_inhand_rotvec_deg=[0,0,a],truth_inhand_offset_mm=[0,0,0])
       for i,p,f,a in [(0,'settle',1.,0),(1,'push',40.,4),(2,'skill_face_rotate',3.,.1),(3,'skill_unload',.1,0)]]
    m=V.correction_lowload_metrics(r,[dict(kind='edge',before=r[1],after=r[2])])[0]
    assert not m['inhand_lowload_available'] and not m['inhand_lowload_accepted']
    assert m['inhand_lowload_after'] is None


def test_withdraw_residual_metrics_and_clearance_sign():
    baseline=dict(truth_inhand_offset_mm=[1.,2.,3.],truth_inhand_rotvec_deg=[0,0,179.9])
    row=dict(step=10,truth_inhand_offset_mm=[1.03,2.04,3.25],truth_inhand_rotvec_deg=[0,0,-179.95],
             truth_min_tip_depth_mm=-.5,truth_force_N=.5)
    m=V.withdraw_residual_metrics(baseline,row,.3)
    assert m['residual_axial_out_mm']==pytest.approx(.25)
    assert m['residual_inhand_rot_out_deg']==pytest.approx(.15,abs=1e-8) # SO(3), not a 359.85 degree component delta
    assert m['residual_lateral_out_mm']==pytest.approx(.05)
    assert m['withdraw_residual_valid'] and m['withdraw_provisional_accepted']
    assert not V.withdraw_residual_ready(dict(row,truth_min_tip_depth_mm=-.4999))
    assert not V.withdraw_residual_ready(dict(row,truth_min_tip_depth_mm=.5))
    assert not V.withdraw_residual_ready(dict(row,truth_force_N=.5001))
    assert not V.withdraw_residual_metrics(baseline,row,.29)['withdraw_residual_valid']
    assert V.withdraw_residual_metrics(baseline,dict(row,truth_force_N=.5001),.3)['withdraw_provisional_accepted'] is None
    assert not V.withdraw_residual_metrics(baseline,dict(row,truth_inhand_offset_mm=[1,2,3.31]),.3)['withdraw_provisional_accepted']


def test_withdraw_residual_flag_default_off_and_skill_only(monkeypatch):
    from test_g2c_analyze import collector_args
    default=collector_args(monkeypatch,['g2b','--out','unused','--skill'])
    assert default.skill_withdraw_residual is False
    enabled=collector_args(monkeypatch,['g2b','--out','unused','--skill','--skill-withdraw-residual'])
    assert enabled.skill_withdraw_residual is True
    with pytest.raises(SystemExit):
        collector_args(monkeypatch,['g2b','--out','unused','--skill-withdraw-residual'])
