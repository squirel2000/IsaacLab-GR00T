"""Saved-data-only barrier-floor analysis. Truth is a regressor/selection label.

Wrenches use attachment F/T, logged gel origins and the fixed free-air tip-in-EE
calibration with commanded EE FK, exactly the wrench shift in compliant_insert.
Default frames are the identity root/hole rotations of the saved HDMI lab;
--frames supplies root_R/root_p/hole_R for other scenes. Logged sensor-side tip
estimates independently check this assumption. No live plug pose enters wrench.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from sklearn.linear_model import Ridge
from scipy.spatial import ConvexHull, QhullError
from compliant_insert import wrench_at_tip
from skill_policy import rotation
from skill_s1b_run import episode

DEFAULT_EPISODES = [Path('var/hdmi_gates/skill/s2_smokes/barrier_0.5/o1_d0_t0'),
    Path('var/hdmi_gates/skill/s2_smokes/h100/returned/smoke/o1_d0_t0')]
CHANNELS = ['Fx_N','Fy_N','Mx_Nmm','My_Nmm','marker_left_rms_px','marker_right_rms_px',
            'marker_left_delta_rms_px','marker_right_delta_rms_px']


def sensor_wrenches(e, frames=None):
    frames = frames or {}
    root_R = np.asarray(frames.get('root_R', np.eye(3)), float)
    root_p = np.asarray(frames.get('root_p', np.zeros(3)), float)
    hole_R = np.asarray(frames.get('hole_R', np.eye(3)), float)
    for R in (root_R,hole_R):
        if R.shape!=(3,3) or not np.allclose(R.T@R,np.eye(3),atol=1e-6) or np.linalg.det(R)<.99:
            raise ValueError('invalid frame rotation')
    calibration = e['compliant']
    local_tip = np.asarray(calibration['tip_in_ee_m'])
    bias = (np.asarray(calibration['bias_f_N']),np.asarray(calibration['bias_m_Nmm']))
    values, errors = [], []
    for r in e['trace']:
        # Legacy names describe robot FK/proprio fields; not plug truth.
        tip = root_p + root_R @ (np.asarray(r['truth_ee_commanded_pos_m']) + rotation(r['truth_ee_commanded_rotvec_deg']) @ local_tip)
        f,m = wrench_at_tip([r['Fw_left'],r['Fw_right']], [r['Tw_left'],r['Tw_right']],
            [r['gel_left'][:3],r['gel_right'][:3]],tip,hole_R,bias)
        values.append(np.r_[f,m])
        if 'compliant' in r and 'tip_est_world_m' in r['compliant']:
            errors.append(np.linalg.norm(tip-np.asarray(r['compliant']['tip_est_world_m']))*1000)
    if not errors or np.percentile(errors,95)>.1:
        raise ValueError('root/frame assumption fails logged sensor-tip check; supply --frames')
    return np.asarray(values),dict(p95_logged_tip_difference_mm=float(np.percentile(errors,95)),
        max_logged_tip_difference_mm=float(max(errors)),root_R=root_R.tolist(),root_p=root_p.tolist(),hole_R=hole_R.tolist())


def commanded_rates(rows, horizon=.2):
    times=np.asarray([r['time_s'] for r in rows])
    pos=np.asarray([r['truth_ee_commanded_pos_m'] for r in rows])
    Rs=[rotation(r['truth_ee_commanded_rotvec_deg']) for r in rows]
    linear=np.full(len(rows),np.inf);angular=linear.copy()
    for i,t in enumerate(times):
        j=np.searchsorted(times,t-horizon,side='right')-1
        if j<0:continue
        elapsed=t-times[j]
        linear[i]=np.linalg.norm(pos[i]-pos[j])*1000/elapsed
        c=np.clip((np.trace(Rs[i]@Rs[j].T)-1)/2,-1,1)
        angular[i]=np.rad2deg(np.arccos(c))/elapsed
    return linear,angular


def design(geometry, gap=None, lever_mm=10.):
    """Four wall-coordinate features: tip XY and far-end XY including tilt.

    The deadzone alternative is flat when the entire centreline is within the
    specified clearance. Evaluate both 0.21 and 0.48 mm bounds: this brackets the
    CAD gap instead of pretending there is one exact circular clearance.
    """
    z=np.asarray(geometry,float)
    far=z[:,:2]+lever_mm*np.c_[np.tan(np.deg2rad(z[:,3])),-np.tan(np.deg2rad(z[:,2]))]
    x=np.c_[z[:,:2],far]
    return x if gap is None else np.sign(x)*np.maximum(abs(x)-gap,0.)


def fit_field(x,y):
    scale=np.maximum(np.std(x,0),1e-4)
    m=Ridge(alpha=1e-4).fit(x/scale,y)
    return m,scale


def cross_validation(x,y,groups,times):
    unique=np.unique(groups); predictions=np.full_like(y,np.nan,dtype=float)
    if len(unique)>=2:
        folds=[(groups!=g,groups==g) for g in unique];method='leave_episode_out (platform replicates may share a seed)'
    else:
        # Nonoverlapping 0.1 s block means, with a 0.2 s purge around test bins.
        folds=[]
        for ids in np.array_split(np.arange(len(y)),4):
            if not len(ids):continue
            test=np.zeros(len(y),bool);test[ids]=True
            train=~test & ((times<times[ids].min()-.2)|(times>times[ids].max()+.2))
            folds.append((train,test))
        method='four chronological folds, 0.2 s purge; single-episode descriptive check'
    for train,test in folds:
        if train.sum()<6:continue
        m,s=fit_field(x[train],y[train]);predictions[test]=m.predict(x[test]/s)
    ok=np.isfinite(predictions).all(1)
    if not ok.any():return dict(method=method,n=0,mse=None,r2=None)
    mse=np.mean((y[ok]-predictions[ok])**2,0)
    var=np.mean((y[ok]-y[ok].mean(0))**2,0)
    r2=np.divide(var-mse,var,out=np.full_like(var,np.nan),where=var>1e-10)
    return dict(method=method,n=int(ok.sum()),mse=mse.tolist(),r2=[float(v) if np.isfinite(v) else None for v in r2])


def summarize_field(z,y,groups,times,lever_mm,bootstrap=200):
    if len(z)<8:return dict(status='insufficient_quasistatic_blocks',blocks=len(z),barrier_dominated=None)
    x=design(z,lever_mm=lever_mm)
    m,s=fit_field(x,y);fit=m.predict(x/s)
    cv=cross_validation(x,y,groups,times)
    rng=np.random.default_rng(7);floors=[]
    for _ in range(bootstrap):
        ids=rng.integers(0,len(z),len(z));bm,bs=fit_field(x[ids],y[ids]);floors.append(bm.predict(np.zeros((1,4)))[0])
    floors=np.asarray(floors)
    rank=int(np.linalg.matrix_rank(np.c_[np.ones(len(x)),x]))
    origin_in_hull=False
    if rank==5 and len(z)>5:
        try:
            hull=ConvexHull(z);origin_in_hull=bool(np.all(hull.equations[:,-1]<=1e-9))
        except QhullError:pass
    noise=np.std(y-fit,0)
    condition=float(np.linalg.cond(np.c_[np.ones(len(x)),x]))
    result=dict(status='descriptive_fit',blocks=len(z),design_rank=rank,
        design_condition=condition if np.isfinite(condition) else None,
        lever_mm=lever_mm,design_columns=['tip_x_mm','tip_y_mm','far_x_mm','far_y_mm'],
        geometry_min=z.min(0).tolist(),geometry_max=z.max(0).tolist(),
        observed_mean=y.mean(0).tolist(),observed_std=y.std(0).tolist(),
        observed_min=y.min(0).tolist(),observed_max=y.max(0).tolist(),
        floor_predicted_at_zero=m.predict(np.zeros((1,4)))[0].tolist(),
        floor_block_bootstrap_std=floors.std(0).tolist(),
        floor_block_bootstrap_p05=np.percentile(floors,5,axis=0).tolist(),floor_block_bootstrap_p95=np.percentile(floors,95,axis=0).tolist(),
        origin_in_observed_convex_hull=origin_in_hull,
        floor_identifiable=bool(rank==5 and origin_in_hull),
        spread_note='conditional resampling of 0.1 s blocks; not independent-seed confidence; zero outside hull is extrapolation',
        linear=dict(coefficients=(m.coef_/s).tolist(),intercept=m.intercept_.tolist(),residual_std=noise.tolist(),cv=cv),deadzone=[])
    votes=[]
    for gap in [.21,.48]:
        dx=design(z,gap,lever_mm);dm,ds=fit_field(dx,y)
        dc=cross_validation(dx,y,groups,times)
        inside=np.max(abs(x),axis=1)<gap
        # Descriptive in-gap response relative to linear residual scatter.
        variation=np.std(fit[inside],0) if inside.any() else np.zeros(y.shape[1])
        snr=np.divide(variation,np.maximum(noise,1e-8))
        better=[]
        for k in range(y.shape[1]):
            valid=(cv['mse'] is not None and dc['mse'] is not None and cv['r2'][k] is not None)
            better.append(bool(inside.sum()>=8 and valid and cv['r2'][k]>.5 and
                cv['mse'][k] < .8*dc['mse'][k] and snr[k]>2))
        result['deadzone'].append(dict(gap_mm=gap,inside_blocks=int(inside.sum()),cv=dc,
            fit_residual_std=np.std(y-dm.predict(dx/ds),0).tolist(),inside_linear_response_std=variation.tolist(),
            response_to_residual_ratio=snr.tolist(),continuous_spring_evidence_by_channel=better))
        votes.append(better)
    # Require evidence in the conservative smallest gap, not just the looser bound.
    result['barrier_dominated_wrench']=bool(any(votes[0][:4]))
    result['barrier_dominated_markers']=bool(any(votes[0][4:]))
    result['barrier_dominated']=result['barrier_dominated_wrench'] or result['barrier_dominated_markers']
    return result


def analyze(directories, output, frames=None, velocity=.1, angular=.2, block_s=.1, bootstrap=200):
    regions={k:[] for k in ('in_hole','rim_face')};details=[];seeds=set();lever=[]
    for group,path in enumerate(map(Path,directories)):
        e=episode(path)
        if e is None:raise ValueError(f'no saved episode: {path}')
        rows=e['trace']
        if not any('compliant' in r and 'tip_est_world_m' in r['compliant'] for r in rows):
            # Seated on the straight approach: the compliant loop never ran, so there are no
            # sensor-side tip estimates to check frames against and no compliant contact rows.
            print(json.dumps(dict(skipped_no_compliant_rows=str(path))), flush=True)
            continue
        w,frame_check=sensor_wrenches(e,frames)
        sidecars=list(path.glob('markers_*.npz'))
        if len(sidecars)!=1:raise ValueError('exactly one per-episode marker sidecar required')
        with np.load(sidecars[0],allow_pickle=False)as a:
            if not np.array_equal(a['step'],[r['step']for r in rows]):raise ValueError('marker alignment mismatch')
            marker=a['displacement'].astype(float)
        magn=np.sqrt(np.mean(marker**2,axis=(2,3,4)))
        delta=np.sqrt(np.mean((marker-marker[0])**2,axis=(2,3,4)))
        y=np.c_[w[:,:2],w[:,3:5],magn,delta]
        z=np.array([r['truth_tip_offset_xy_mm']+r['truth_rel_tilt_deg']for r in rows])
        minimum=np.array([r['truth_min_tip_depth_mm']for r in rows]);seated=np.array([r['truth_seated']for r in rows],bool)
        t=np.array([r['time_s']for r in rows]);v,a=commanded_rates(rows)
        static=(v<=velocity)&(a<=angular)
        masks=dict(in_hole=(minimum>.5)&~seated&static,
                   rim_face=(minimum<=0)&(np.linalg.norm(w[:,:3],axis=1)>=1.)&static)
        counts={}
        for name,mask in masks.items():
            counts[name]=int(mask.sum())
            for b in np.unique(np.floor(t[mask]/block_s)):
                ids=np.flatnonzero(mask&(np.floor(t/block_s)==b))
                regions[name].append((z[ids].mean(0),y[ids].mean(0),group,t[ids].mean()))
        details.append(dict(path=str(path),seed=int(e['seed']),d_hat_mm=e['d_hat_mm'],selected_rows=counts,frame_check=frame_check))
        seeds.add(int(e['seed']));lever.append(e['hole_depth_mm'])
    report=dict(schema='s2-barrier-analysis-v1',episodes=details,episode_count=len(details),independent_seed_count=len(seeds),channels=CHANNELS,
        selection=dict(min_tip_depth_mm_gt=.5,not_seated=True,max_commanded_linear_mm_s=velocity,max_commanded_angular_deg_s=angular,
                       causal_rate_horizon_s=.2,block_s=block_s,rim_min_tip_depth_mm_le=0,rim_contact_force_n_ge=1.),
        regressors=['truth_tip_offset_x_mm','truth_tip_offset_y_mm','truth_rel_tilt_x_deg','truth_rel_tilt_y_deg'],
        wrench_source='attachment wrenches shifted with compliant_insert.wrench_at_tip, fixed free-air calibration and commanded FK; recorded free-air bias subtracted',
        geometry='CAD clearance bounds 0.21-0.48 mm, skill_s1c_geometry; deadzone uses tip/far-end centreline bounds, not an exact CAD contact solver',
        decision_rule='inside smallest gap >=8 block means; linear purged/episode CV R2 >.5, MSE <.8 deadzone MSE and response std >2 residual std in any wrench/marker channel',
        regions={})
    for name,records in regions.items():
        if not records:report['regions'][name]=dict(status='no_eligible_rows',blocks=0,barrier_dominated=None);continue
        z,y,g,t=map(np.asarray,zip(*records))
        report['regions'][name]=summarize_field(z,y,g,t,float(np.mean(lever)),bootstrap)
        report['regions'][name]['episode_groups_with_rows']=int(len(np.unique(g)))
    indication=report['regions']['in_hole'].get('barrier_dominated')
    report['policy']=dict(T5='barrier-dependent; blocked closed-loop' if indication else 'inconclusive; not cleared closed-loop',
        T2_in_hole='barrier-dependent; blocked closed-loop' if indication else 'inconclusive; not cleared closed-loop',
        T1_T4='outside-hole/rim targets unaffected by this in-hole finding; accuracy gates still required',
        independent_seed_validation=False,smoke_only=len(seeds)<2)
    report['caveat']='Dense rows are correlated. The canonical/platform smoke replicates share seed 1; no held-out-seed or causal material comparison is claimed. Zero-pose floor may be extrapolated.'
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    (output/'analysis.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    lines=['S2 barrier readout analysis (saved episodes only)',f"Episodes: {len(details)}; independent seeds: {len(seeds)}.",report['caveat']]
    for name,result in report['regions'].items():
        lines += [f'\n{name}: {result["status"]}; blocks={result["blocks"]}',json.dumps(result,indent=2)]
    lines += ['\nClosed-loop policy:',json.dumps(report['policy'],indent=2)]
    (output/'report.txt').write_text('\n'.join(lines))
    return report


def training_directories(root, manifest_path):
    """Select completed training seeds only; never create/update a manifest."""
    from skill_s2_collect import completed
    manifest=json.loads(Path(manifest_path).read_text())
    paths=[]
    for record in manifest['episodes']:
        if record['split']!='train':continue
        eid=record['episode_id']
        if Path(eid).name!=eid or eid in ('.','..'):raise ValueError('unsafe episode ID')
        path=Path(root)/eid
        if path.exists() and completed(path):
            if episode(path)['seed']!=record['seed']:raise ValueError('manifest seed mismatch')
            paths.append(path)
    if not paths:raise ValueError('no completed training episodes')
    return paths


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    source=p.add_mutually_exclusive_group()
    source.add_argument('--episodes',nargs='+',type=Path)
    source.add_argument('--root',type=Path,help='completed raw collection root; selects train only')
    p.add_argument('--manifest',type=Path)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--frames',type=Path)
    p.add_argument('--max-command-mm-s',type=float,default=.1);p.add_argument('--max-command-deg-s',type=float,default=.2)
    p.add_argument('--bootstrap',type=int,default=200)
    a=p.parse_args()
    if bool(a.root)!=bool(a.manifest):p.error('--root and --manifest must be supplied together')
    if a.max_command_mm_s<=0 or a.max_command_deg_s<=0 or a.bootstrap<1:p.error('positive rates/bootstrap required')
    directories=training_directories(a.root,a.manifest) if a.root else (a.episodes or DEFAULT_EPISODES)
    report=analyze(directories,a.output,json.loads(a.frames.read_text())if a.frames else None,a.max_command_mm_s,a.max_command_deg_s,bootstrap=a.bootstrap)
    print(json.dumps(dict(output=str(a.output),policy=report['policy'],regions={k:dict(blocks=v['blocks'],status=v['status'])for k,v in report['regions'].items()})))
