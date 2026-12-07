"""Offline counterfactual decisions on frozen sensor windows; never steps a sim.

This is decision readout replay, not physical trajectory replay. The recorded
trajectory is unchanged; propagated dynamics or success rates are not inferred.
"""
import argparse
import json
from pathlib import Path
import joblib
import numpy as np
from skill_policy import face_correction, tilt_correction
from skill_s2_train import bundle_predict
from skill_s2_dataset import build_episode
from skill_s1b_run import episode


def dummy_predictions(data):
    """Nominal zero-offset/free/not-seated/not-clear baseline; no truth access."""
    n=len(data['window_end'])
    return dict(t1=np.zeros((n,4)),t2=np.zeros(n,int),t3=np.zeros(n,bool),t4=np.zeros(n,bool),t5=np.zeros((n,2)))


def compare(data, predictions, force_norm=None, xy_tolerance=.05, tilt_tolerance=.05):
    n=len(data['window_end'])
    predictions={k:np.asarray(v) for k,v in predictions.items()}
    for target,width in [('t1',4),('t2',None),('t3',None),('t4',None),('t5',2)]:
        p=np.asarray(predictions[target]);shape=(n,width)if width else(n,)
        if p.shape!=shape or not np.isfinite(p).all():raise ValueError(f'invalid {target} predictions')
    if np.any(~np.isin(predictions['t2'],range(5))):raise ValueError('invalid contact class')
    inhole=np.isin(predictions['t2'],[2,3,4]);truth_inside=data['label_tip_in_hole'].astype(bool)
    legacy=data['label_legacy_jam_in_hole'].astype(bool)
    force_gate=np.ones(n,bool)if force_norm is None else np.asarray(force_norm)<=2.
    clear=predictions['t4'].astype(bool)&force_gate;truth_clear=data['label_t4'].astype(bool)&force_gate
    seated=predictions['t3'].astype(bool);true_seated=data['label_t3'].astype(bool)
    ids=np.flatnonzero(data['mask_t1']);xy_error=[];angle_error=[]
    vectors=[]
    for i in ids:
        txy,tr=face_correction(data['label_t1'][i,:2],data['label_t1'][i,2:])
        pxy,pr=face_correction(predictions['t1'][i,:2],predictions['t1'][i,2:])
        xy_error.append(np.linalg.norm(pxy-txy));angle_error.append(np.linalg.norm(pr-tr))
        vectors.append(dict(step=int(data['step'][data['window_end'][i]-1]),truth_xy_mm=txy.tolist(),model_xy_mm=pxy.tolist(),
            truth_rotvec_deg=tr.tolist(),model_rotvec_deg=pr.tolist()))
    xe,ae=np.asarray(xy_error),np.asarray(angle_error)
    tilt_ids=np.flatnonzero(data['mask_t5'])
    tilt_errors=np.array([np.linalg.norm(tilt_correction(predictions['t5'][i],.7,.3)-
        tilt_correction(data['label_t5'][i],.7,.3)) for i in tilt_ids])
    per_window=dict(step=data['step'][data['window_end']-1].astype(int).tolist(),
        saturated_handover_diff=(inhole!=truth_inside).tolist(),legacy_jam_handover_diff=(inhole!=legacy).tolist(),
        lift_clear_diff=(clear!=truth_clear).tolist(),seated_diff=(seated!=true_seated).tolist())
    return dict(windows=n,decisions=dict(
        saturated_handover=dict(compared=n,different=int(np.sum(inhole!=truth_inside))),
        legacy_jam_handover=dict(compared=n,different=int(np.sum(inhole!=legacy))),
        face_correction=dict(compared=len(ids),different=int(np.sum((xe>xy_tolerance)|(ae>tilt_tolerance))),
            xy_error_p90_mm=float(np.percentile(xe,90))if len(xe)else None,
            tilt_error_p90_deg=float(np.percentile(ae,90))if len(ae)else None),
        lift_clear=dict(compared=n,different=int(np.sum(clear!=truth_clear))),
        seated=dict(compared=n,different=int(np.sum(seated!=true_seated))),
        in_hole_tilt_correction=dict(compared=len(tilt_ids),different=int(np.sum(tilt_errors>tilt_tolerance)),
            error_p90_deg=float(np.percentile(tilt_errors,90))if len(tilt_errors)else None)),
        tolerances=dict(face_xy_mm=xy_tolerance,face_tilt_deg=tilt_tolerance),
        per_window=per_window,face_vectors=vectors,
        legacy_mapping_note='T2 primary classes encode minimum-tip entry. Its class->kind map can differ structurally from the legacy centroid >=1.5 mm rule even with perfect primary classes.',
        force_guard='same logged pad-derived net force <=2 N guard on both clearance decisions' if force_norm is not None else 'T4 clearance only; no additional force guard supplied')


def replay(directory, output, bundle_path=None, dummy=False, device='cpu', xy_tolerance=.05, tilt_tolerance=.05):
    if bool(bundle_path)==bool(dummy):raise ValueError('provide one model bundle or --dummy')
    directory=Path(directory);e=episode(directory)
    if e is None:raise ValueError('no saved episode')
    data=build_episode(e,next(directory.glob('markers_*.npz')))
    bundle=joblib.load(bundle_path)if bundle_path else None
    predictions=dummy_predictions(data)if dummy else bundle_predict(bundle,data,device)
    if set(predictions)!= {'t1','t2','t3','t4','t5'}:raise ValueError('bundle must contain all five targets for replay')
    forces=np.array([e['trace'][j-1]['truth_force_N']for j in data['window_end']])
    result=compare(data,predictions,forces,xy_tolerance,tilt_tolerance)
    steps=data['step'][data['window_end']-1]
    actual=[]
    calls={c['end_step']:c.get('outcome') for c in e.get('compliant',{}).get('calls',[]) if 'end_step' in c}
    for c in e.get('corrections',[]):
        step=c.get('before',{}).get('step')
        if step is None:continue
        j=int(np.searchsorted(steps,step,side='right')-1)
        if j<0:continue
        event=calls.get(step)
        kind='edge' if event=='rim_edge' else 'in_hole' if int(predictions['t2'][j]) in (2,3,4) else 'edge'
        item=dict(step=int(step),window_step=int(steps[j]),recorded_kind=c['kind'],model_kind=kind,
                  event=event,kind_diff=kind!=c['kind'])
        if c['kind']=='edge' and 'translation_hole_mm' in c:
            pxy,pr=face_correction(predictions['t1'][j,:2],predictions['t1'][j,2:])
            txy,tr=face_correction(data['label_t1'][j,:2],data['label_t1'][j,2:])
            item.update(recorded_translation_mm=c['translation_hole_mm'],model_translation_mm=pxy.tolist(),
                recorded_rotation_deg=c['rotvec_hole_deg'],model_rotation_deg=pr.tolist(),
                model_translation_error_mm=float(np.linalg.norm(pxy-np.asarray(c['translation_hole_mm']))),
                model_rotation_error_deg=float(np.linalg.norm(pr-np.asarray(c['rotvec_hole_deg']))),
                rim_truth_to_recorded_translation_mm=float(np.linalg.norm(txy-np.asarray(c['translation_hole_mm']))),
                rim_truth_to_recorded_rotation_deg=float(np.linalg.norm(tr-np.asarray(c['rotvec_hole_deg']))))
        actual.append(item)
    phases=data['phase'][data['window_end']-1]
    result['recorded_supervisor_events']=dict(corrections=actual,compared=len(actual),kind_different=sum(x['kind_diff']for x in actual),
        push_until_compared=int(np.sum(phases=='push')),
        push_until_seated_different=int(np.sum(np.asarray(result['per_window']['seated_diff'])[phases=='push'])),
        lift_phase_compared=int(np.sum(phases=='skill_face_lift')),
        lift_phase_clear_different=int(np.sum(np.asarray(result['per_window']['lift_clear_diff'])[phases=='skill_face_lift'])))
    result['face_event_note']='T1 uses the pre-lift rim window. Actual teacher commands remeasure after unloading/lift; oracle-rim vs recorded-command errors expose this structural shift separately.'
    result.update(schema='s2-decision-replay-v1',episode=str(directory),seed=e['seed'],dummy=dummy,
        physical_replay=False,closed_loop_authorized=False,barrier_policy=bundle.get('barrier_policy')if bundle else None,
        note='Frozen expert trajectory; counts do not estimate closed-loop success. Dummy is a constant nominal baseline, not an oracle.')
    output=Path(output)
    with output.open('x')as f:json.dump(result,f,indent=2,allow_nan=False)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--episode',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    source=p.add_mutually_exclusive_group(required=True);source.add_argument('--bundle',type=Path);source.add_argument('--dummy',action='store_true')
    p.add_argument('--device',default='cpu');p.add_argument('--xy-tolerance-mm',type=float,default=.05);p.add_argument('--tilt-tolerance-deg',type=float,default=.05)
    a=p.parse_args()
    if a.xy_tolerance_mm<0 or a.tilt_tolerance_deg<0:p.error('nonnegative discrepancy tolerances required')
    result=replay(a.episode,a.output,a.bundle,a.dummy,a.device,a.xy_tolerance_mm,a.tilt_tolerance_deg)
    print(json.dumps(dict(output=str(a.output),decisions=result['decisions'],events=result['recorded_supervisor_events'])))
