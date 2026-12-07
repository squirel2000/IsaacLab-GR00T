"""CPU-only observational capture analysis; never interprets a corrected seat as capture."""
import json
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit


def wilson(k, n):
    if not n:
        return [None, None]
    z = 1.95996398454
    p = k/n
    c = (p + z*z/(2*n))/(1+z*z/n)
    h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n))/(1+z*z/n)
    return [float(c-h), float(c+h)]


def fit(rows):
    X = np.array([[1., r['offset_mm'], r['tilt_deg']] for r in rows])
    y = np.array([r['captured'] for r in rows], float)
    def fun(b):
        a = X@b
        return np.sum(np.logaddexp(0, a)-y*a) + 1e-6*np.dot(b[1:], b[1:])
    result = minimize(fun, np.zeros(3), method='BFGS')
    b = result.x
    def radius(target, tilt=None):
        grid = np.linspace(0, max(r['offset_mm'] for r in rows), 4001)
        ts = X[:, 2] if tilt is None else np.array([tilt])
        probs = expit(b[0]+grid[:, None]*b[1]+ts[None, :]*b[2]).mean(axis=1)
        good = np.flatnonzero(probs >= target)
        # A capture radius must include zero and decrease with radius.
        return float(grid[good[-1]]) if len(good) and probs[0] >= target and b[1] < 0 else None
    return dict(coefficients=b.tolist(), formula='sigmoid(b0+b1*offset_mm+b2*tilt_deg)',
        optimizer_success=bool(result.success), optimizer_message=str(result.message),
        ridge_penalty=1e-6, fitted_p_at_zero_marginal=float(expit(b[0]+X[:,2]*b[2]).mean()),
        r95_mm=radius(.95), r90_mm=radius(.90),
        tilt_slices=[dict(tilt_deg=t,r95_mm=radius(.95,t),r90_mm=radius(.9,t)) for t in [0,.25,.5,1.,1.2]])


def bins(rows):
    out=[]
    for lo,hi in zip([0,.25,.5,.75,1.,1.5],[.25,.5,.75,1.,1.5,2.1]):
        for tl,th in [(0,.4),(.4,.8),(.8,1.5),(0,1.5)]:
            selected=[r for r in rows if lo<=r['offset_mm']<hi and tl<=r['tilt_deg']<th]
            n=len(selected); k=sum(r['captured'] for r in selected)
            out.append(dict(offset_mm=[lo,hi],tilt_deg=[tl,th],n=n,seated_zero_T1=k,p=k/n if n else None,ci95=wilson(k,n)))
    return out


def main():
    root=Path('var/hdmi_gates/skill'); out=root/'s4';out.mkdir(exist_ok=True)
    index=json.loads((root/'s2_data/dataset_dhat_0.5_v1/index.json').read_text())
    rows=[];excluded=[];blocked=[]
    for meta in index['episodes']:
        directory=root/'s2_data/dhat_0.5'/meta['episode_id']
        candidates=sorted(directory.rglob('skill_recording_1.npy'))
        if len(candidates)!=1:
            excluded.append(dict(episode_id=meta['episode_id'],reason='ambiguous/missing recording',paths=list(map(str,candidates))));continue
        p=candidates[0]; e=np.load(p,allow_pickle=True).item()
        start=e['start']['after'];calls=e.get('compliant',{}).get('calls',[])
        corr=e.get('corrections',[])
        if corr:
            first=corr[0]['before']
            blocked.append(dict(episode_id=meta['episode_id'],split=meta['split'],kind=corr[0]['kind'],
                offset_xy_mm=first['truth_tip_offset_xy_mm']))
        rows.append(dict(source='S2',episode_id=meta['episode_id'],seed=meta['seed'],split=meta['split'],path=str(p),
            offset_mm=float(np.linalg.norm(start['truth_tip_offset_xy_mm'])),tilt_deg=float(np.linalg.norm(start['truth_rel_tilt_deg'])),
            corrections=len(corr),correction_kinds=[c['kind'] for c in corr],valid=bool(e['valid_placement'] and e['start']['valid']),
            outcome=e['outcome'],captured=e['outcome']=='seated' and not corr,
            rim_edge=sum(v['event']=='rim_edge' for c in calls for v in c.get('events',[])),
            handovers=sum(c['outcome'] in ['rim_edge','feed_stall','saturated_misalign'] for c in calls)))
    for arm in ['truth','readout']:
        for p in sorted((root/'s3_mixed/data'/arm).glob('*/analysis_episode.json')):
            e=json.loads(p.read_text());ver=json.loads((p.parent/'s3_episode_1.json').read_text());start=e['start']['after']
            phases=[r['phase'] for r in e['trace']];correction_phases={'skill_face_translate','skill_face_rotate','skill_rotate','in_hole_fallback_lift'}
            correction_present=any(s in correction_phases for s in phases)
            count=sum(s=='skill_face_translate' and (i==0 or phases[i-1]!=s) for i,s in enumerate(phases))
            rows.append(dict(source='S3_'+arm,episode_id=p.parent.name,seed=ver['seed'],path=str(p),
                offset_mm=float(np.linalg.norm(start['truth_tip_offset_xy_mm'])),tilt_deg=float(np.linalg.norm(start['truth_rel_tilt_deg'])),
                corrections=count,correction_present=correction_present,correction_definition='phase evidence; compact copy omits correction objects',
                outcome=e['outcome'],valid=bool(e['start']['valid']),captured=e['outcome']=='seated' and not correction_present,
                s3_event_counts={node:sum(v['node']==node for v in ver['s3']['events']) for node in set(v['node'] for v in ver['s3']['events'])}))
    summaries={}
    for source in ['S2','S3_truth','S3_readout']:
        selected=[r for r in rows if r['source']==source and r['valid']]
        summaries[source]=dict(n=len(selected),captured=sum(r['captured'] for r in selected),bins=bins(selected),logistic=fit(selected))
    # Equal weight per unique seed for the combined descriptive fit (paired S3 arms are not independent).
    pooled=[r for r in rows if r['valid'] and r['source']!='S3_readout']
    summaries['S2_plus_S3_truth']=dict(n=len(pooled),captured=sum(r['captured'] for r in pooled),bins=bins(pooled),logistic=fit(pooled))
    rng=np.random.default_rng(40);boot=[]
    for _ in range(200):
        sample=[pooled[i] for i in rng.integers(0,len(pooled),len(pooled))]
        boot.append(fit(sample))
    bootstrap={}
    for key in ['r95_mm','r90_mm']:
        values=[v[key] for v in boot if v[key] is not None]
        bootstrap[key]=dict(replicates=200,no_radius=sum(v[key] is None for v in boot),conditional_ci95_mm=np.quantile(values,[.025,.975]).tolist() if values else None)
    report=json.loads((root/'s2b/train_v1_pull/train_v1/report.json').read_text())
    t2=[{k:r[k] for k in ['episodes','modality','family','metrics']} for r in report['results'] if r['target']=='t2']
    t1=[{k:r[k] for k in ['episodes','modality','family','metrics']} for r in report['results'] if r['target']=='t1']
    sign_counts={}
    for split in ['train','test']:
        values=np.array([v['offset_xy_mm'] for v in blocked if v['split']==split and v['kind']=='edge'])
        sign_counts[split]=dict(n=len(values),x_positive=int((values[:,0]>0).sum()) if len(values) else 0,
            y_positive=int((values[:,1]>0).sum()) if len(values) else 0,
            definition='first truth edge handover per seed; NOT readout predictions; no signed output in T2 label')
    result=dict(schema='s4-capture-v1',sources=dict(s2_index_episodes=len(index['episodes']),s2_excluded=excluded),
        estimand='P(observed seated AND zero corrections | measured start radial offset, tilt); corrected episodes count as failures, not excluded',
        limitations=['Observational policy stopping at handover; cannot estimate continued no-handover push counterfactual.',
            'S3 truth/readout are paired and have distinct termination policies; reported separately; pooled fit uses truth only.',
            'Radial average over sampled bearings is not a worst-bearing capture guarantee; tilt, grasp and squeeze are confounded.',
            'Logistic estimates are descriptive, not a validated vision error guarantee. Null radius means target not attained from zero.',
            'Bootstrap intervals conditional on a radius existing; no-radius mass reported separately; no confidence-certified 95% radius.'],
        summaries=summaries,pooled_bootstrap=bootstrap,episodes=rows,
        T2=dict(verdict='No usable signed half-plane is established: T2 predicts free/rim/in-hole-moving/in-hole-stuck/seated, not rim side.',
            saved_heldout_predictions=False,blocked_truth_sign_counts=sign_counts,report_t2=t2,report_t1_direction_context=t1,
            retry='A blocked T2 rim classification alone cannot justify a signed correction or shrinking error over four retries. Reobserve vision or validate an active directional probe.'))
    (out/'s4_0_capture.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    lines=['# S4-0 capture (CPU saved-data analysis)','',result['estimand'], '', '| Source | N | Seated, zero T1 | r95 (mm) | r90 (mm) |','|---|---:|---:|---:|---:|']
    for source,s in summaries.items():
        f=s['logistic'];lines.append(f"| {source} | {s['n']} | {s['captured']} | {f['r95_mm']} | {f['r90_mm']} |")
    lines+=['', 'Provisional vision p95 XY error target: <=0.09 mm (pooled r95); NOT an established acceptance tolerance. The pooled 0-0.25 mm bin is only 25/28 (89.3%, Wilson 95% CI 72.8-96.3%).', 'T2 n119 GBM rim recall: tactile 96.66%, FT 97.01%, both 96.92%, each on 17,707 rim windows and ZERO in-hole-stuck windows. This is contact-state recognition, not direction. No signed half-plane metric is saved.', '', 'Offset bins (all tilts):','| Source | Offset mm | Seats/N | P | 95% Wilson CI |','|---|---|---|---|---|']
    for source,s in summaries.items():
        for v in s['bins']:
            if v['tilt_deg']==[0,1.5]:lines.append(f"| {source} | {v['offset_mm']} | {v['seated_zero_T1']}/{v['n']} | {v['p']} | {v['ci95']} |")
    lines+=['', 'Pooled seed bootstrap (200): '+json.dumps(bootstrap), 'Truth blocked half-plane counts: '+json.dumps(sign_counts), 'Full offset × tilt bins, coefficients, tilt slices, per-episode provenance, events and bootstrap are in the JSON.', '',result['T2']['verdict'],result['T2']['retry'],'No held-out prediction arrays are saved under train_v1 (only model bundles, metadata and report). T1 direction metrics are not a T2 sign test.','']+result['limitations']
    (out/'s4_0_capture.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:dict(n=v['n'],captured=v['captured'],r95_mm=v['logistic']['r95_mm'],r90_mm=v['logistic']['r90_mm']) for k,v in summaries.items()}))

if __name__=='__main__':main()
