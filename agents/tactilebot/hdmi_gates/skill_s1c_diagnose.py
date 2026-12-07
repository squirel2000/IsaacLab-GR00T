"""CPU-only entry diagnosis from saved traces; no simulator imports or actions."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation as R

ROOT=Path(__file__).resolve().parents[1]/'var/hdmi_gates/skill'
GEOMETRY=json.loads((ROOT/'s1c_asset_geometry.json').read_text())
VERTICES=np.array(GEOMETRY['HDMI'][0]['surface_points'])

def vertices(row):
    return VERTICES@qrot(row['prism']).as_matrix().T+np.array(row['prism'][:3])

def tip(row):
    v=vertices(row)
    return v[v[:,2]<v[:,2].min()+.001].mean(0)

def rot(v):return R.from_rotvec(np.deg2rad(v))
def qrot(p):return R.from_quat(np.asarray(p)[[4,5,6,3]])
def change(a,b):return float(np.rad2deg((rot(a).inv()*rot(b)).magnitude()))
def marker(row,side):
    m=np.asarray(row['tactile'][side]['marker'])
    order=np.lexsort((np.round(m[0,:,0],1),np.round(m[0,:,1],1)))
    return (m[1]-m[0])[order]

def analyze(e,stage,name,path,index):
    rows=e['trace']; pushes=[i for i,r in enumerate(rows) if r['phase']=='push']
    if not pushes:return None
    # The final uninterrupted entry push has a low-load reference immediately
    # before it; earlier face/in-hole corrections remain in separate snapshots.
    end=pushes[-1];start=end
    while start>0 and rows[start-1]['phase']=='push':start-=1
    ref=rows[max(0,start-1)]; segment=rows[start:end+1];base=rows[0]
    # Task._reset_actors draws this seed-specific slot translation before grasp.
    # Validate reconstruction against logged truth whenever available below.
    noise=np.random.default_rng(e['seed']).uniform(-np.array([.005,.005,0]),np.array([.005,.005,0]))
    hole=np.array([.55,0,.0148])+noise
    def snapshot(r):
        d=np.asarray(r['truth_inhand_offset_mm'])-ref['truth_inhand_offset_mm']
        snap=dict(step=r['step'],phase=r['phase'],force_N=r['truth_force_N'],depth_mm=r['truth_min_tip_depth_mm'],
          tilt_deg=r['truth_rel_tilt_deg'],inhand_deg=r['truth_inhand_rotvec_deg'],
          entry_drot_deg=change(ref['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg']),
          whole_drot_deg=change(base['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg']),entry_doffset_mm=d.tolist(),
          tip_xy_mm=r.get('truth_tip_offset_xy_mm',((tip(r)[:2]-hole[:2])*1000).tolist()),ee_error_deg=float(np.linalg.norm(r['truth_ee_error_rotvec_deg'])))
        shaft=vertices(r)[VERTICES[:,2]<.0099]
        snap['shaft_projected_left_wall_gap_mm']=float((shaft[:,0].min()-(hole[0]-.003))*1000)
        snap['plug_origin_xy_to_hole_mm']=((np.array(r['prism'][:2])-hole[:2])*1000).tolist()
        gc=np.array(r['gc']);axis=qrot(gc).as_matrix()[:,2]
        snap['gripper_axis_at_face_xy_mm']=((gc[:2]+axis[:2]*(r['slot_top_z']-gc[2])/axis[2]-hole[:2])*1000).tolist()
        if 'truth_tip_offset_xy_mm' in r:
            snap['tip_reconstruction_error_mm']=float(np.linalg.norm((tip(r)[:2]-hole[:2])*1000-r['truth_tip_offset_xy_mm']))
        f=sum((np.array(r['Fw_'+s]) for s in ['left','right']),np.zeros(3))
        torque=sum((np.array(r['Tw_'+s])+np.cross(np.array(r['gel_'+s][:3])-np.array(r['prism'][:3]),r['Fw_'+s]) for s in ['left','right']),np.zeros(3))
        snap.update(net_attachment_force_world_N=f.tolist(),attachment_moment_about_plug_origin_Nmm=(torque*1000).tolist())
        if 'tactile' in r and 'tactile' in ref:
            snap['marker_shift_from_entry_ref_px']={s:np.mean(marker(r,s)-marker(ref,s),axis=0).tolist() for s in ['left','right']}
        return snap
    samples={'reference':snapshot(ref),'entry_end':snapshot(segment[-1])}
    allpush=[rows[i] for i in pushes]
    initialend=pushes[0]
    while initialend+1<len(rows) and rows[initialend+1]['phase']=='push':initialend+=1
    samples['initial_push_end']=snapshot(rows[initialend])
    samples['whole_push_peak']=snapshot(max(allpush,key=lambda r:change(base['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg'])))
    inside=[r for r in allpush if r['truth_min_tip_depth_mm']>0]
    lightinside=[r for r in inside if 2<=r['truth_force_N']<=7]
    if lightinside:samples['inside_2_to_7N_max_rotation']=snapshot(max(lightinside,key=lambda r:change(base['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg'])))
    first40=next((i for i,r in enumerate(rows) if r['truth_force_N']>=40),len(rows))
    early=[r for r in rows[:first40] if r['phase']=='push' and r['truth_min_tip_depth_mm']>0 and 2<=r['truth_force_N']<=7]
    if early:samples['pre_first_40N_inhole_2_to_7N_peak']=snapshot(max(early,key=lambda r:change(base['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg'])))
    for load in [2,5,7,10,20,40]:
        r=next((r for r in segment if r['truth_force_N']>=load),None)
        if r:samples[f'first_{load}N']=snapshot(r)
    # Sample depth, too: a force threshold may first be reached on the face.
    for depth in [0,1,3,5,7]:
        r=next((r for r in segment if r['truth_min_tip_depth_mm']>=depth),None)
        if r:samples[f'first_depth_{depth}mm']=snapshot(r)
    confirms=[r for r in rows if r['phase']=='skill_seat_confirm']
    if confirms:samples['confirm_start']=snapshot(confirms[0]);samples['confirm_end']=snapshot(confirms[-1])
    withdraw_start=next((i for i,r in enumerate(rows) if r['phase']=='skill_withdraw_residual'),None)
    if withdraw_start is not None:
        samples['before_withdraw']=snapshot(rows[max(0,withdraw_start-1)])
        samples['out_hold_end']=snapshot(rows[-1])
    cmd=np.array([r['truth_ee_commanded_pos_m'] for r in segment]);actual=np.array([r['truth_ee_actual_pos_m'] for r in segment])
    dc=cmd[-1]-cmd[0];da=actual[-1]-actual[0]
    angle=lambda d:float(np.rad2deg(np.arctan2(np.linalg.norm(d[:2]),abs(d[2]))))
    tip_xy=np.array([samples['reference']['tip_xy_mm'],samples['entry_end']['tip_xy_mm']])
    tips_logged=np.array([r['truth_tip_offset_xy_mm'] for r in segment]) if 'truth_tip_offset_xy_mm' in ref else tip_xy
    end_snap=samples['entry_end']
    row=dict(stage=stage,condition=name,episode=index,outcome=e['outcome'],corrections=len(e.get('corrections',[])),
      seed=e['seed'],eps_velocity=e['eps_velocity'],squeeze_target_N=e['grip']['target_N'],grasp_rot_cmd_deg=e['grasp_rot_cmd'],
      baseline_inhand_y_deg=base['truth_inhand_rotvec_deg'][1],entry_ref_tilt_deg=float(np.linalg.norm(ref['truth_rel_tilt_deg'])),
      entry_end_tilt_deg=float(np.linalg.norm(segment[-1]['truth_rel_tilt_deg'])),entry_drot_deg=end_snap['entry_drot_deg'],
      whole_to_entry_end_deg=end_snap['whole_drot_deg'],entry_axial_mm=end_snap['entry_doffset_mm'][2],
      initial_push_end_drot_deg=samples['initial_push_end']['whole_drot_deg'],
      whole_push_peak_drot_deg=samples['whole_push_peak']['whole_drot_deg'],
      push_peak_force_N=max(r['truth_force_N'] for r in allpush),
      pre40_inhole_2_to_7N_peak_drot_deg=samples.get('pre_first_40N_inhole_2_to_7N_peak',{}).get('whole_drot_deg'),
      entry_end_pad_moment_y_Nmm=end_snap['attachment_moment_about_plug_origin_Nmm'][1],
      entry_end_inhand_dx_mm=end_snap['entry_doffset_mm'][0],
      initial_push_end_force_N=samples['initial_push_end']['force_N'],
      ref_left_wall_gap_mm=samples['reference']['shaft_projected_left_wall_gap_mm'],
      at_7N_entry_drot_deg=samples.get('first_7N',{}).get('entry_drot_deg'),
      at_7N_depth_mm=samples.get('first_7N',{}).get('depth_mm'),
      cmd_axis_error_deg=angle(dc),cmd_xy_drift_mm=float(np.linalg.norm(dc[:2])*1000),
      actual_axis_error_deg=angle(da),actual_xy_drift_mm=float(np.linalg.norm(da[:2])*1000),
      max_ee_position_error_mm=float(np.max(np.linalg.norm(cmd-actual,axis=1))*1000),
      max_ee_orientation_error_deg=max(np.linalg.norm(r['truth_ee_error_rotvec_deg']) for r in segment),
      cmd_orientation_change_deg=change(segment[0]['truth_ee_commanded_rotvec_deg'],segment[-1]['truth_ee_commanded_rotvec_deg']),
      tip_start_x_mm=float(tip_xy[0,0]),tip_start_y_mm=float(tip_xy[0,1]),
      tip_end_x_mm=float(tip_xy[-1,0]),tip_end_y_mm=float(tip_xy[-1,1]),
      tip_max_radius_mm=float(np.max(np.linalg.norm(tips_logged,axis=1))),
      entry_end_force_N=end_snap['force_N'],entry_end_depth_mm=end_snap['depth_mm'],
      confirm_added_drot_deg=None if not confirms else change(confirms[0]['truth_inhand_rotvec_deg'],confirms[-1]['truth_inhand_rotvec_deg']),
      withdraw_change_deg=None if withdraw_start is None else change(rows[max(0,withdraw_start-1)]['truth_inhand_rotvec_deg'],rows[-1]['truth_inhand_rotvec_deg']),
      before_withdraw_whole_drot_deg=samples.get('before_withdraw',{}).get('whole_drot_deg'),
      residual_axial_out_mm=e.get('residual_axial_out_mm'),residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
      residual_force_N=e.get('residual_out_force_N'),source=str(path))
    details=dict(**row,snapshots=samples,trace_keys=list(base),contact_info_logged=any('contact' in k and k!='truth_proprio_since_contact_mm' for k in base))
    return row,details

def main():
    table=[];details=[]
    for stage in ['grid_s1b_withdraw','grid_s1b','grid_s0','grid_s1a','grid_s1b_withdraw_tiltfix']:
        for path in sorted((ROOT/stage).glob('*/*.npy')):
            for i,e in enumerate(np.load(path,allow_pickle=True)):
                if not len(e.get('trace',[])):continue
                result=analyze(e,stage,path.parent.name,path,i)
                if result:table.append(result[0]);details.append(result[1])
    selected=ROOT/'video_s1b_face/selected_attempt.json'
    if selected.exists():
        directory=Path(json.loads(selected.read_text())['directory'])
        path=next(directory.glob('g2b_*.npy'))
        for i,e in enumerate(np.load(path,allow_pickle=True)):
            result=analyze(e,'video_s1b_face','o1_d0_t0',path,i)
            if result:table.append(result[0]);details.append(result[1])
    with (ROOT/'s1c_entry_per_run.tsv').open('w') as f:
        w=csv.DictWriter(f,list(table[0]),delimiter='\t');w.writeheader();w.writerows(table)
    (ROOT/'s1c_entry_evidence.json').write_text(json.dumps(details,indent=2,allow_nan=False)+'\n')
    representative=next(x for x in details if x['stage']=='grid_s1b_withdraw' and x['condition']=='o0.5_d90_t0')
    e=np.load(representative['source'],allow_pickle=True)[0]
    steady=[r for r in e['trace'] if r['phase']=='push' and 3<=r['truth_min_tip_depth_mm']<=8 and 2<=r['truth_force_N']<=7]
    t=np.array([r['time_s'] for r in steady]);t-=t[0]
    offsets=np.array([r['truth_inhand_offset_mm'] for r in steady])
    angles=[change(e['trace'][0]['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg']) for r in steady]
    source=Path(__file__).resolve().parents[3]/'engines/sim/UniVTAC/third_party/TacEx/source/tacex_uipc/libuipc/src/backends/cuda/contact_system/contact_models/codim_ipc_contact_function.h'
    creep=dict(condition='o0.5_d90_t0',phase='push',depth_window_mm=[3,8],force_filter_N=[2,7],
        samples=len(steady),duration_s=float(t[-1]),inhand_doffset_rate_mm_s=np.polyfit(t,offsets,1)[0].tolist(),
        inhand_rotation_rate_deg_s=float(np.polyfit(t,angles,1)[0]),
        median_force_N=float(np.median([r['truth_force_N'] for r in steady])),
        median_squeeze_per_pad_N=float(np.median([np.linalg.norm(np.array(r['Fw_left'])-r['Fw_right'])/2 for r in steady])),
        eps_velocity_mm_s=e['eps_velocity']*1000,friction_source=str(source),
        friction_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        source_formula='For tangential step norm r < eps_v*dt, |G|/(mu*lambda) = 2*r/(eps_v*dt) - (r/(eps_v*dt))**2.',
        limitation='In-hand pose rates are NOT contact-point relative velocities. Compiled binary/source identity and per-contact friction states were not verified.')
    (ROOT/'s1c_creep_evidence.json').write_text(json.dumps(creep,indent=2,allow_nan=False)+'\n')
    for stage in sorted(set(x['stage'] for x in table)):
        subset=[x for x in table if x['stage']==stage]
        print(stage,len(subset))
        for key in ['entry_drot_deg','at_7N_entry_drot_deg','cmd_axis_error_deg','actual_axis_error_deg','max_ee_position_error_mm','tip_max_radius_mm']:
            v=[x[key] for x in subset if x[key] is not None]
            if v:print(key,'min/median/max',np.round([min(v),np.median(v),max(v)],6))
    print('representative',json.dumps(next(x for x in details if x['stage']=='grid_s1b_withdraw' and x['condition']=='o0.5_d90_t0'),indent=2))
if __name__=='__main__':main()
