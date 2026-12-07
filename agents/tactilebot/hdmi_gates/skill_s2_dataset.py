"""Causal S2 windows, deployable inputs and separately stored truth labels.

NPZ stores per-step arrays once and [start,end) indices for full causal windows.
T1 is valid only for rim windows immediately preceding a face lift (last 0.5 s).
T2 priority: seated > free (min depth <= -0.5) > rim (min depth <= 0 or
minimum tip has not entered) > moving/stuck. Stuck means <=0.03 mm centroid-depth
range over the last >=0.5 s; short histories are masked, never called stuck.
T3 uses the controller's truth_seated threshold; confirmed seating is separate.
T4 uses min-tip depth <= -0.5 mm. T5 is masked to in-hole states.
Phases are metadata/label masks only, never features. No future feature samples.
"""
import argparse
import json
from pathlib import Path
import numpy as np

from skill_s1b_run import episode

CLASSES = ['free', 'rim', 'in-hole-moving', 'in-hole-stuck', 'seated']
WRENCH = [f'{kind}_{side}' for side in ('left', 'right') for kind in ('F', 'T', 'Fw', 'Tw', 'Ff', 'Tf')]


def sensor_features(rows, markers, window_s=.5, stride=1, legacy_aliases=False):
    """Shared live/offline causal sensor arrays; labels never enter this function."""
    if not rows or window_s <= 0 or stride < 1:raise ValueError('invalid sensor window')
    times=np.array([r['time_s'] for r in rows])
    steps=np.array([r['step'] for r in rows],dtype=np.int64)
    if np.any(np.diff(times)<=0) or np.any(np.diff(steps)<=0):raise ValueError('unordered sensor rows')
    markers=np.asarray(markers,dtype=np.float16)
    if markers.shape!=(len(rows),2,7,9,2):raise ValueError('marker alignment/shape')
    ft=np.array([[v for key in WRENCH for v in r[key]] for r in rows],dtype=np.float32)
    def travel(r,name):
        key='sensor_'+name+'_travel_mm'
        if key in r:return r[key]
        if legacy_aliases:return r['truth_'+name+'_travel_mm']
        raise ValueError('missing sensor travel alias: '+key)
    proprio=np.array([list(r['q'])+list(r['q_cmd'])+[travel(r,'proprio'),travel(r,'commanded')] for r in rows],dtype=np.float32)
    if not all(np.isfinite(x).all() for x in (ft,proprio,markers)):raise ValueError('non-finite sensor feature')
    start=np.searchsorted(times,times-window_s,side='right')-1
    ends=np.flatnonzero(start>=0)[::stride]
    return dict(step=steps,time_s=times,features_ft=ft,features_proprio=proprio,features_markers=markers,
                window_start=start[ends],window_end=ends+1)


def build_episode(e, marker_path, window_s=.5, stride=1):
    rows = e['trace']
    if not rows or window_s <= 0 or stride < 1:
        raise ValueError('empty trace or invalid window/stride')
    steps = np.array([r['step'] for r in rows], dtype=np.int64)
    times = np.array([r['time_s'] for r in rows])
    if np.any(np.diff(steps) <= 0) or np.any(np.diff(times) <= 0):
        raise ValueError('trace steps and times must increase strictly')
    with np.load(marker_path, allow_pickle=False) as m:
        if not np.array_equal(m['step'], steps):
            raise ValueError('marker/trace step mismatch')
        markers = m['displacement'].copy()
    if markers.shape != (len(rows), 2, 7, 9, 2) or markers.dtype != np.float16:
        raise ValueError('invalid marker shape/dtype')
    sensors=sensor_features(rows,markers,window_s,stride,legacy_aliases=True)
    depth = np.array([r['truth_depth_mm'] for r in rows])
    minimum = np.array([r['truth_min_tip_depth_mm'] for r in rows])
    seated = np.array([r['truth_seated'] for r in rows], dtype=bool)
    tilt = np.array([r['truth_rel_tilt_deg'] for r in rows], dtype=np.float32)
    offset = np.array([r['truth_tip_offset_xy_mm'] for r in rows], dtype=np.float32)
    if not all(np.isfinite(x).all() for x in (depth, minimum, tilt, offset)):
        raise ValueError('non-finite truth label')
    # Include the last sample at or before t-window_s; no padded short histories.
    start = np.searchsorted(times, times-window_s, side='right') - 1
    valid = start >= 0
    start = np.maximum(start, 0)
    state = np.zeros(len(rows), dtype=np.int8)
    velocity = np.zeros(len(rows), dtype=np.float32)
    for i, r in enumerate(rows):
        elapsed = times[i]-times[start[i]]
        velocity[i] = (depth[i]-depth[start[i]])/elapsed if elapsed > 0 else 0
        if seated[i]:
            state[i] = 4
        elif minimum[i] <= -.5:
            state[i] = 0
        elif minimum[i] <= 0:
            state[i] = 1
        else:
            state[i] = 3 if valid[i] and np.ptp(depth[start[i]:i+1]) <= .03 else 2
    t1 = np.zeros(len(rows), dtype=bool)
    phases = np.asarray([r['phase'] for r in rows])
    for i in range(1, len(rows)):
        if phases[i] == 'skill_face_lift' and phases[i-1] != phases[i]:
            # Supervision event supplies the rim-contact mask, features end before lift.
            t1[(times >= times[i-1]-window_s) & (times <= times[i-1]) & (state == 1)] = True
    ends = np.arange(len(rows))[valid][::stride]
    labels = dict(label_t1=np.c_[offset, tilt], mask_t1=t1,
        label_t2=state, mask_t2=valid, label_t3=seated, mask_t3=np.ones(len(rows), bool),
        label_confirmed=np.array([r['truth_seated_confirmed'] for r in rows], bool),
        label_t4=minimum <= -.5, mask_t4=np.ones(len(rows), bool),
        label_t5=tilt, mask_t5=np.isin(state, [2, 3, 4]), label_depth_velocity_mm_s=velocity,
        label_depth_mm=depth.astype(np.float32), label_min_tip_depth_mm=minimum.astype(np.float32),
        label_tip_in_hole=minimum > 0, label_legacy_jam_in_hole=depth >= 1.5)
    return dict(**sensors, phase=phases, **{k: v[ends] for k, v in labels.items()})


PROBE_PHASES=['none','settle','out','recover','return','prepare']
PROBE_EVENTS=['none','extent','drop','moment_change','axial_extent','force_limit','marker_slip','timeout','axial_envelope','settle_failed','conditioning_failed','task_failed','pad_force_limit','blocked','free','aborted']


def probe_features(e,markers,probe,legacy_aliases=False):
    """Full sensor history and separate T1v2 start labels; no future controls."""
    a,b=probe['start_row'],probe['end_row'];rows=e['trace'][a:b]
    features=sensor_features(rows,markers[a:b],legacy_aliases=legacy_aliases)
    n=len(rows);meta=[r.get('rim_probe',{}) for r in rows]
    legs=probe.get('planned_directions',[[1,0],[-1,0],[0,1],[0,-1]])
    if probe.get('mode')=='tilt':
        legs=list(legs)+[[0,0]]*(8-len(legs))
        meta=[m if m else dict(leg=7,phase='prepare')for m in meta]
    drop_steps=np.full(len(legs),-1,np.int64);events=np.zeros(len(legs),np.int8)
    positions=np.zeros((len(legs),3),np.float32)
    for leg in probe['legs']:
        k=leg['leg'];event=leg['event'];events[k]=PROBE_EVENTS.index(event)
        positions[k]=leg.get('position_mm',[0,0,0])
        if event=='drop':
            ids=[i for i,m in enumerate(meta) if m.get('leg')==k and m.get('phase')=='out']
            if 'step' in leg:drop_steps[k]=leg['step']
            elif ids:drop_steps[k]=rows[ids[-1]]['step']
    return dict(**features,leg_id=np.asarray([m.get('leg',-1)for m in meta],np.int8),
        probe_phase=np.asarray([PROBE_PHASES.index(m.get('phase','none'))for m in meta],np.int8),
        tip_wrench=np.asarray([m.get('force_tip_N',[0,0,0])+m.get('moment_tip_Nmm',[0,0,0])for m in meta],np.float32),
        command_tip_mm=np.asarray([m.get('commanded_tip_displacement_mm',[0,0,0])for m in meta],np.float32),
        command_angles_deg=np.asarray([m.get('commanded_angles_deg',[0,0])for m in meta],np.float32),
        achieved_tip_mm=np.asarray([m.get('achieved_tip_displacement_mm',m.get('commanded_tip_displacement_mm',[0,0,0]))for m in meta],np.float32),
        tangential_force_N=np.asarray([m.get('tangential_force_N',np.linalg.norm(m.get('raw_force_tip_N',m.get('force_tip_N',[0,0,0]))[:2]))for m in meta],np.float32),
        leg_moment_residual=np.asarray([next((r.get('moment_residual_nmm',[0,0])for r in probe['legs']if r['leg']==k),[0,0])for k in range(len(legs))],np.float32),
        leg_directions=np.asarray(legs,np.float32),leg_event=events,drop_step=drop_steps,leg_event_position_mm=positions,
        leg_stats=np.asarray([[next((r.get(key,0.) for r in probe['legs']if r['leg']==k),0.) or 0. for key in
            ('max_travel_mm','blocked_distance_mm','drop_distance_mm','peak_tangential_force_N','axial_advance_mm','peak_moment_residual_Nmm')]for k in range(len(legs))],np.float32),
        quality_valid=bool(probe['quality_valid']),mode=probe['mode'],probe_status=probe['status'],
        duration_sim_s=probe['duration_sim_s'],duration_total_sim_s=probe.get('duration_total_sim_s',probe['duration_sim_s']),
        schema='s2c-probe-record-v1')


def probe_record(e,markers,probe):
    features=probe_features(e,markers,probe,legacy_aliases=True)
    start=probe['label_start']
    features['label_t1v2']=np.asarray(start['truth_tip_offset_xy_mm']+start['truth_rel_tilt_deg'],np.float32)
    return features


def build(root, manifest_path, output, window_s=.5, stride=1, smoke_record=None):
    from skill_s2_collect import load_manifest
    if (manifest_path is None) == (smoke_record is None):
        raise ValueError('provide exactly one manifest or standalone smoke record')
    if smoke_record is not None:
        record = json.loads(Path(smoke_record).read_text())
        if record.get('split') != 'smoke' or Path(record['episode_id']).name != record['episode_id']:
            raise ValueError('standalone records must be diagnostic smoke episodes')
        records = {record['episode_id']: record}
    else:
        manifest = load_manifest(Path(manifest_path))
        records = {e['episode_id']: e for e in manifest['episodes']}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    index = []
    for eid, record in records.items():
        directory = Path(root)/eid
        if not directory.exists():
            continue
        from skill_s2_collect import completed
        if not completed(directory):
            raise ValueError(f'incomplete/invalid episode: {directory}')
        e = episode(directory)
        if e['seed'] != record['seed']:
            raise ValueError(f'seed mismatch {eid}')
        data = build_episode(e, next(directory.glob('markers_*.npz')), window_s, stride)
        target = output/f'{eid}.npz'
        with target.open('xb') as f:
            np.savez_compressed(f, **data, seed=record['seed'], split=record['split'],
                episode_id=eid, d_hat_mm=e['d_hat_mm'], schema='s2-dataset-v1')
        probe_paths=[]
        with np.load(next(directory.glob('markers_*.npz')),allow_pickle=False)as markers:
            for j,probe in enumerate(e.get('rim_probes',[])):
                if probe['end_row']<=probe['start_row']:continue
                p=output/f'{eid}_probe{j}.npz'
                with p.open('xb')as f:
                    np.savez_compressed(f,**probe_record(e,markers['displacement'],probe),
                        seed=record['seed'],split=record['split'],episode_id=eid,probe_index=j)
                probe_paths.append(p.name)
        index.append(dict(episode_id=eid, split=record['split'], seed=record['seed'],probe_paths=probe_paths,
            path=target.name, steps=len(data['step']), windows=len(data['window_end']),
            t1_windows=int(data['mask_t1'].sum())))
    if not index:
        raise ValueError('no complete manifest episodes found')
    with (output/'index.json').open('x') as f:
        json.dump(dict(schema='s2-dataset-v1', window_s=window_s, stride=stride,
            contact_classes=CLASSES, contact_state_definition='entry: minimum tip >0 mm; legacy jam depth threshold retained separately', wrench_columns=WRENCH,
            proprio_columns='q, q_cmd [rad], measured EE travel, FK command travel [mm]',
            marker_units='pixels', storage='per-step inputs plus causal [start,end) window indices',
            episodes=index), f, indent=2)
    return index


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--manifest', type=Path)
    source.add_argument('--smoke-record', type=Path, help='collector episode.json with split=smoke, excluded from training')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--window-s', type=float, default=.5)
    p.add_argument('--stride', type=int, default=1)
    a = p.parse_args()
    print(json.dumps(build(a.root, a.manifest, a.output, a.window_s, a.stride, a.smoke_record), indent=2))
