"""A2 supplement to m1_3_calib: physical candidates, executed-only tables, mat audit.

Fit rows include marked snapshots for negative coverage; confusion uses executed
rows only. Missing data abstains. Old captures never receive invented shape data.
"""
import argparse
import csv
import json
from itertools import combinations
from pathlib import Path
import numpy as np
from openarm_agent.diag.m1_3_calib import features, threshold, load

SHAPES = ['z_extent_m', 'z_top_above_table_m', 'xy_pca_ratio', 'xy_major_length_m',
          'circle_rms_m', 'circle_inlier_fraction', 'top15_fraction', 'mask_pixel_count',
          'bbox_aspect_ratio']
SIGNALS = {'holding': ['gap_L_thumb_cmc_pitch_rad', 'gap_L_index_mcp_pitch_rad',
                      'gap_L_pinky_dip_rad', 'stall_max_rad'],
           'placed': ['mug_mat_xy_m', 'mug_z_top_m', 'mug_top15_fraction', 'mug_z_extent_m'],
           'upright': ['mug_'+n for n in SHAPES]+['mug_radius_m', 'mug_z_top_m']}


def fs(row):
    out = features(row)
    mug = ((row['candidate'].get('perception') or {}).get('objects') or {}).get('mug', {})
    out.update({'mug_'+n: mug.get(n) for n in SHAPES})
    return out


def predict(rows, label, rules):
    counts = dict(TP=0, FP=0, TN=0, FN=0, abstain_positive=0, abstain_negative=0)
    for r in rows:
        y = r['gt'][label]
        vals = [fs(r).get(q['signal']) for q in rules]
        if not rules or any(v is None for v in vals):
            counts['abstain_positive' if y else 'abstain_negative'] += 1
            continue
        pred = all((v >= q['threshold'] if q['direction'] == '>=' else v <= q['threshold'])
                   for v, q in zip(vals, rules))
        counts[('TP' if y else 'FP') if pred else ('FN' if y else 'TN')] += 1
    return counts


def singles(rows, label):
    y = [r['gt'][label] for r in rows]
    result = {}
    for signal in SIGNALS[label]:
        x = [fs(r).get(signal) for r in rows]
        q = threshold(x, y)
        valid = [(v, t) for v, t in zip(x, y) if v is not None]
        q['positive_range'] = [min(v for v,t in valid if t), max(v for v,t in valid if t)] if any(t for v,t in valid) else None
        q['negative_range'] = [min(v for v,t in valid if not t), max(v for v,t in valid if not t)] if any(not t for v,t in valid) else None
        if valid and not q['separates'] and any(t for v,t in valid) and any(not t for v,t in valid):
            data = np.asarray(valid, float)
            unique = np.unique(data[:,0])
            cuts = (unique[:-1]+unique[1:])/2
            if len(cuts):
                yv = data[:,1].astype(bool)
                options = []
                for direction in ('>=', '<='):
                    pred = data[:,0,None] >= cuts if direction == '>=' else data[:,0,None] <= cuts
                    error = (~pred[yv]).mean(axis=0)+pred[~yv].mean(axis=0)
                    j = int(np.argmin(error))
                    options.append((float(error[j]), direction, float(cuts[j])))
                _, q['direction'], q['diagnostic_threshold'] = min(options)
                q['reason'] += '; diagnostic cutoff minimizes in-sample balanced error'
        t = q.get('threshold') if q['separates'] else q.get('diagnostic_threshold')
        rules = [dict(signal=signal, direction=q['direction'], threshold=t)] if t is not None else []
        c = predict(rows, label, rules)
        q.update(signal=signal, rules=rules, fit_confusion=c)
        result[signal] = q
    def rank(q):
        c = q['fit_confusion']
        # Choose complete coverage first, then strict separation / balanced error.
        abst = c['abstain_positive']+c['abstain_negative']
        error = c['FN']/max(1,c['TP']+c['FN'])+c['FP']/max(1,c['TN']+c['FP'])
        return (not bool(q['positive_n'] and q['negative_n']), not q['separates'], abst/len(rows), error)
    return result, min(result.values(), key=rank)


def and_rule(rows, label):
    """Bounded observed midpoint grid of two physical features (both directions).

    At most 180 evenly sampled midpoints plus positive-extrema neighbours per axis. This is exploratory
    in-sample fitting, never deployed. Per-axis clearance is reported in native units.
    """
    best = None
    cached = [fs(r) for r in rows]
    for a,b in combinations(SIGNALS[label],2):
        good = [(f[a],f[b],r['gt'][label]) for f,r in zip(cached,rows)
                if f.get(a) is not None and f.get(b) is not None]
        if not good: continue
        data=np.array(good); y=data[:,2].astype(bool)
        if not y.any() or y.all(): continue
        grids=[]
        for j in (0,1):
            unique=np.unique(data[:,j]); mids=(unique[:-1]+unique[1:])/2
            if len(mids)>180:
                ix=np.unique(np.r_[np.linspace(0,len(mids)-1,180).astype(int),
                                   np.searchsorted(mids,[data[y,j].min(),data[y,j].max()]).clip(0,len(mids)-1)])
                mids=mids[ix]
            grids.append(mids)
        for da in ('>=','<='):
            for db in ('>=','<='):
                pa=data[:,0,None]>=grids[0] if da=='>=' else data[:,0,None]<=grids[0]
                pb=data[:,1,None]>=grids[1] if db=='>=' else data[:,1,None]<=grids[1]
                tp=pa[y].astype(float).T @ pb[y].astype(float)
                fp=pa[~y].astype(float).T @ pb[~y].astype(float)
                loss=(y.sum()-tp)/y.sum()+fp/(~y).sum()
                if not loss.size: continue
                i,j=np.unravel_index(np.argmin(loss),loss.shape)
                score=(len(rows)-len(good),float(loss[i,j]))
                if best is None or score<best['_score']:
                    rules=[dict(signal=a,direction=da,threshold=float(grids[0][i])),
                           dict(signal=b,direction=db,threshold=float(grids[1][j]))]
                    margins=[float(np.min(np.abs(data[:,k]-r['threshold']))) for k,r in enumerate(rules)]
                    best=dict(rules=rules, separates=bool(loss[i,j]==0), margin_by_axis=margins if loss[i,j]==0 else None,
                              boundary_clearance_by_axis=margins,
                              fit_confusion=predict(rows,label,rules), _score=score)
    if best: best.pop('_score')
    return best


def audit_mat(root, out):
    episodes=[]; captures=[]
    for arm in sorted(root.glob('calib_*')):
        ep=arm/'episodes.jsonl'; cap=arm/'verifier/captures.jsonl'
        if not ep.exists() or not cap.exists(): continue
        eps={r['seed']:r for r in map(json.loads,ep.read_text().splitlines())}
        seen=set()
        for r in map(json.loads,cap.read_text().splitlines()):
            c=r['capture']; seed=r['seed']; gt=eps[seed]['objects']['mat']['pos'][:2]
            # The mat is fixed; original phase A stores its reset GT in episodes.
            gt=r.get('gt',{}).get('mug_mat',{}).get('gt_xy',gt)
            mat=c.get('objects',{}).get('mug_mat',{})
            row=dict(arm=arm.name,seed=seed,stage=r['stage'],capture_id=c['capture_id'],gt_xy_m=gt)
            for key,xy in [('reference',c.get('reference_mat_xy_m')),('live',mat.get('xy')),('robust',mat.get('robust_xy_m'))]:
                if xy is not None:
                    vector=np.asarray(xy)-gt
                    row[key+'_error_vector_mm']=(vector*1000).tolist()
                    row[key+'_error_mm']=float(np.linalg.norm(vector)*1000)
            captures.append(row)
            if seed not in seen and c.get('reference_mat_xy_m') is not None:
                episodes.append({**row,'source':c.get('reference_mat_source',{'stage':'reset_estimate','capture_id':0,'inferred_from_phase_A_source':True})})
                seen.add(seed)
    summary={}
    for key in ('reference','live','robust'):
        group=episodes if key=='reference' else captures
        x=[r[key+'_error_mm'] for r in group if key+'_error_mm' in r]
        summary[key]=dict(n=len(x),min_mm=min(x) if x else None,median_mm=float(np.median(x)) if x else None,
                          p95_mm=float(np.percentile(x,95)) if x else None,max_mm=max(x) if x else None)
    stages={}
    for stage in sorted({r['stage'] for r in captures}):
        stages[stage]={}
        for key in ('live','robust'):
            group=[r for r in captures if r['stage']==stage and key+'_error_mm' in r]
            if not group:continue
            vals=[r[key+'_error_mm'] for r in group]
            stages[stage][key]=dict(n=len(vals),median_mm=float(np.median(vals)),max_mm=max(vals),
                mean_error_vector_mm=np.mean([r[key+'_error_vector_mm'] for r in group],axis=0).tolist())
    (out/'mat_audit.json').write_text(json.dumps(dict(summary=summary,by_stage=stages,episodes=episodes,captures=captures),indent=2))
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(10,4))
    for key,group in [('reference',episodes),('live',captures),('robust',captures)]:
        vectors=np.asarray([r[key+'_error_vector_mm'] for r in group if key+'_error_vector_mm' in r])
        if not len(vectors):continue
        axes[0].scatter(vectors[:,0],vectors[:,1],s=9,alpha=.35,label=key)
        errors=np.sort(np.linalg.norm(vectors,axis=1))
        axes[1].plot(errors,np.arange(1,len(errors)+1)/len(errors),label=key)
    axes[0].set(xlabel='mat x error (mm)',ylabel='mat y error (mm)',title='Mat estimate errors vs GT')
    axes[0].axis('equal');axes[0].legend()
    axes[1].set(xlabel='mat xy error (mm)',ylabel='empirical CDF',title='One reference per episode; live/robust per capture')
    axes[1].legend();fig.tight_layout();fig.savefig(out/'mat_errors.png',dpi=150);plt.close(fig)
    return summary


def analyze(root,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    root,out=Path(root),Path(out);out.mkdir(parents=True,exist_ok=True)
    rows,files=load(root)
    cohorts={}
    for gate,label in [('G1','holding'),('G2','placed'),('G3','upright'),('G4','holding'),('G5','placed'),
                       ('G6','holding'),('G6','upright'),('G6','placed')]:
        group=[r for r in rows if r['gate']==gate and (r['decision_reached'] or gate=='G3')]
        cohorts[gate+'/'+label]=(group,label)
    cohorts['G2G5-shared/placed']=([r for r in rows if r['gate'] in ('G2','G5') and r['decision_reached']], 'placed')
    cohorts['G1-postlift/holding']=([r for r in rows if r['gate']=='G1' and r['stage']=='post_lift'], 'holding')
    # Tipped cases never pass the legacy GT guard to execute _place_error's feedback.
    # Fit post-clearance positives against initial tipped snapshots; expose this limitation.
    post=[r for r in rows if r['stage']=='G3-post']
    tipped=[r for r in rows if r['gate']=='G3' and r['stage']=='injected_snapshot' and not r['gt']['upright']]
    cohorts['G3-post/upright']=(post+tipped,'upright')
    result={'source_files':[str(f) for f in files],'cohorts':{},'mat':audit_mat(root,out)}
    lines=['# A2 calibration evidence','',
           'G1/G2/G4/G5/G6 fits use executed rows. G3 fits include explicitly marked negative snapshots. Confusion tables below use executed decisions only. '
           'Missing values abstain; separation of valid samples does not establish full coverage. '
           'All fits are in-sample, repeated captures are correlated, and A lacks the new shape fields.','',
           '| Cohort | Feature / rule | Threshold | Margin | Separates valid classes | TP | FP | TN | FN | Abstain + / - |',
           '|---|---|---|---|---|---:|---:|---:|---:|---|']
    placed_proposals, placed_best = singles(cohorts['G2G5-shared/placed'][0], 'placed')
    placed_rule = (placed_proposals['mug_mat_xy_m'] if placed_proposals['mug_mat_xy_m']['separates'] else placed_best)
    _, holding_rule = singles(cohorts['G1-postlift/holding'][0], 'holding')
    for name,(group,label) in cohorts.items():
        if not group:continue
        proposals,best=singles(group,label)
        if name in ('G2/placed','G5/placed','G2G5-shared/placed'):
            best = {**placed_rule, 'reused_from': 'G2G5-shared/placed',
                    'fit_confusion': predict(group,label,placed_rule['rules'])}
        if name == 'G4/holding':
            best = {**holding_rule, 'reused_from': 'G1-postlift/holding',
                    'separates': False, 'reason': 'open-hand cohort has no holding positives; reuse G1 signal',
                    'fit_confusion': predict(group,label,holding_rule['rules'])}
        pair=and_rule(group,label) if not best['separates'] and name!='G4/holding' else None
        executed=[r for r in group if r['decision_reached']]
        for q in [best]+([pair] if pair else []):
            q['confusion_executed']=predict(executed,label,q['rules'])
            c=q['confusion_executed']; rr=q['rules']
            desc=' AND '.join(r['signal'] for r in rr) or 'unavailable'
            cuts=' AND '.join(f"{r['direction']} {r['threshold']:.9g}" for r in rr)
            lines.append(f"| {name} | {desc} | {cuts} | {q.get('margin',q.get('margin_by_axis'))} | {q['separates']} | {c['TP']} | {c['FP']} | {c['TN']} | {c['FN']} | {c['abstain_positive']} / {c['abstain_negative']} |")
        result['cohorts'][name]=dict(rows=len(group),executed=len(executed),
            positives=sum(r['gt'][label] for r in group),best_single=best,two_feature=pair,all_single=proposals)
        signal=best['signal'];fig,ax=plt.subplots(figsize=(7,3))
        for y,labeltext in [(False,'GT negative'),(True,'GT positive')]:
            vals=[fs(r).get(signal) for r in group if r['gt'][label]==y]
            vals=[v for v in vals if v is not None]
            ax.scatter(vals,np.full(len(vals),int(y)),s=12,alpha=.4,label=labeltext)
        if best['rules']:ax.axvline(best['rules'][0]['threshold'],color='black',linestyle='--')
        ax.set(xlabel=signal,yticks=[0,1],yticklabels=['negative','positive'],title=name+' (fit cohort incl. snapshots)')
        fig.tight_layout();fig.savefig(out/(name.replace('/','_')+'.png'),dpi=150);plt.close(fig)
    # Export the exact fit rows so distributions and abstentions are independently inspectable.
    flat=[]
    for name,(group,label) in cohorts.items():
        for r in group:
            flat.append(dict(cohort=name,arm=r['arm'],seed=r['seed'],stage=r['stage'],
                             decision_reached=r['decision_reached'],label=label,gt_label=r['gt'][label],**fs(r)))
    keys=['cohort','arm','seed','stage','decision_reached','label','gt_label']
    keys+=sorted(set().union(*(r.keys() for r in flat))-set(keys))
    with (out/'fit_rows.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(flat)
    # A2 shape comparison at injected tipped snapshots and accepted post-clearance captures.
    compare=post+tipped
    fig,axes=plt.subplots(3,3,figsize=(12,8))
    for ax,shape in zip(axes.flat,SHAPES):
        for y,color in [(False,'tab:orange'),(True,'tab:blue')]:
            vals=[fs(r).get('mug_'+shape) for r in compare if r['gt']['upright']==y]
            vals=[v for v in vals if v is not None]
            ax.scatter(vals,np.full(len(vals),int(y)),s=14,alpha=.5,color=color)
        ax.set(xlabel=shape,yticks=[0,1],yticklabels=['tipped snapshot','upright post'])
    fig.suptitle('G3-post candidates: tipped injected snapshots vs executed upright feedback captures')
    fig.tight_layout();fig.savefig(out/'upright_shapes.png',dpi=150);plt.close(fig)
    (out/'thresholds_a2.json').write_text(json.dumps(result,indent=2))
    (out/'TABLES_A2.md').write_text('\n'.join(lines)+'\n')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root');parser.add_argument('--out',required=True)
    args=parser.parse_args();analyze(args.root,args.out)
