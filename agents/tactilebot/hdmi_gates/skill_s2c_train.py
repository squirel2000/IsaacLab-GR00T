"""T1v2 active-probe physics and learned readouts; held-out seeds never tune.

One record per probe; multiple probes of an episode stay grouped by seed. Normal
studies require all 20 held-out test episodes in the index. No-rim episodes need
no T1 correction and have no fabricated probe. Bad/aborted records are reported.
"""
import argparse,json,time
from pathlib import Path
import joblib
import numpy as np
import skill_s2_dataset as D
import skill_s2_train as ST
from skill_rim_probe import physics_estimate

FEATURE_SCHEMA="s2c2-leg-v4-preparation"


def encode(record):
    # All channels are sensors/commanded motions. Labels and quality gates never
    # enter X; the latter only select which completed probes are trainable.
    ft=record['features_ft'][:,ST.ATTACHMENT_COLUMNS]
    markers=record['features_markers'].astype(np.float32).reshape(len(ft),-1)
    physical=np.c_[ft,record['features_proprio'],record['tip_wrench'],record['command_tip_mm'],record['command_angles_deg'],record.get('achieved_tip_mm',record['command_tip_mm']),
                   record.get('tangential_force_N',np.zeros(len(ft)))[:,None]]
    values=np.c_[physical,markers]
    flat=[];sequence=[]
    for leg in range(8):
        ids=np.flatnonzero(record['leg_id']==leg)
        direction=record['leg_directions'][leg]if leg<len(record['leg_directions'])else np.zeros(2)
        event=int(record['leg_event'][leg])if leg<len(record['leg_event'])else 0
        hit=event==D.PROBE_EVENTS.index('drop')
        pos=record['leg_event_position_mm'][leg,:2]if leg<len(record['leg_event'])else np.zeros(2)
        if len(ids):
            data=values[ids];rms=np.sqrt(np.mean(record['features_markers'][ids].astype(np.float32)**2,axis=(2,3,4)))
            compact=np.c_[physical[ids],rms]
            summary=np.concatenate([compact[-1],compact.mean(0),compact.std(0),compact.min(0),compact.max(0),compact[-1]-compact[0]])
            elapsed=record['time_s'][ids[-1]]-record['time_s'][ids[0]]
            # Relative time and leg identity preserve the commanded trajectory.
            trace=np.c_[data,record['time_s'][ids]-record['time_s'][ids[0]],np.tile(direction,(len(ids),1)),record['probe_phase'][ids]/4.,
                        (record['step'][ids]>=record['drop_step'][leg])*hit,np.ones(len(ids))]
            samples=np.linspace(0,len(ids)-1,96)
            sequence.append(np.stack([np.interp(samples,np.arange(len(ids)),trace[:,k])for k in range(trace.shape[1])]))
        else:
            summary=np.zeros((physical.shape[1]+2)*6);elapsed=0.
            sequence.append(np.zeros((values.shape[1]+6,96)))
        stats=record.get('leg_stats',np.zeros((8,6)))
        stats=stats[leg]if leg<len(stats)else np.zeros(6)
        residual=record.get('leg_moment_residual',np.zeros((8,2)))
        residual=residual[leg]if leg<len(residual)else np.zeros(2)
        flat.extend([*stats,*residual,*summary,*direction,float(hit),float(event==D.PROBE_EVENTS.index('blocked')),*pos,float(elapsed),bool(len(ids))])
    flat=np.asarray(flat,np.float32);seq=np.concatenate(sequence,axis=1).astype(np.float32)
    if not np.isfinite(flat).all()or not np.isfinite(seq).all():raise ValueError('nonfinite probe inputs')
    return dict(flat=flat,sequence=seq)


class ProbeCNN(ST.TorchEstimator):
    def _network(self):
        from torch import nn
        channels=self.mean['sequence'].shape[1]
        class Net(nn.Module):
            def __init__(net):
                super().__init__();net.layers=nn.Sequential(nn.Conv1d(channels,16,5,padding=2),nn.ReLU(),
                    nn.Conv1d(16,16,3,padding=1),nn.ReLU(),nn.AdaptiveAvgPool1d(8),nn.Flatten(),nn.Linear(128,32),nn.ReLU(),nn.Linear(32,4))
            def forward(net,x):return net.layers(x['sequence'])
        return Net()


def fit(x,y,family,parameter=1.,epochs=80,device='cpu'):
    if family=='gbm':
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.multioutput import MultiOutputRegressor
        # These are tens of episodes, not thousands of per-step windows. The
        # window learner's default 20-row leaves can otherwise prevent any split.
        return MultiOutputRegressor(HistGradientBoostingRegressor(max_leaf_nodes=int(parameter),
            min_samples_leaf=3,l2_regularization=1.,max_iter=40 if epochs<=2 else 150,random_state=7)).fit(x['flat'],y)
    if family=='cnn':return ProbeCNN('t1','cnn','both',epochs=epochs,device=device).fit(x,y)
    return ST.fit_model(x,y,'t1',family,'both',parameter,epochs,device)


def score(y,p,validated=True,total=None):
    total=len(y)if total is None else total
    m=ST.metrics('t1',y,p,validated)
    xy=np.linalg.norm(y[:,:2]-p[:,:2],axis=1);tilt=np.linalg.norm(y[:,2:]-p[:,2:],axis=1)
    true_mag=np.linalg.norm(y[:,:2],axis=1);pred_mag=np.linalg.norm(p[:,:2],axis=1);ids=true_mag>1e-6
    angles=np.full(int(ids.sum()),180.);ok=pred_mag[ids]>1e-12
    angles[ok]=np.rad2deg(np.arccos(np.clip(np.sum(y[ids,:2][ok]*p[ids,:2][ok],axis=1)/(true_mag[ids][ok]*pred_mag[ids][ok]),-1,1)))
    direction=float(np.median(angles))if len(angles)else None
    magnitude=float(np.median(abs(true_mag-pred_mag)))
    passed=None if direction is None else direction<=30. and magnitude<=.5
    m.update(direction_median_deg=direction,magnitude_median_mm=magnitude,tilt_median_deg=float(np.median(tilt)),
        gate_definition='held-out MEDIAN direction <=30 deg and magnitude <=0.5 mm; p90 and tilt reported; S3 iterative success is final judge',
        threshold_check=passed,gate_passed=passed if validated else None,
        tilt_diagnostic_median_le_025=bool(np.median(tilt)<=.25))
    m.update(coverage=len(y)/total if total else 0.,
        entry_xy_tolerance_mm=.2,entry_tilt_tolerance_deg=.15,
        proxy_entry_xy_fraction=float(np.sum(xy<=.2)/total)if total else None,
        proxy_entry_xy_tilt_fraction=float(np.sum((xy<=.2)&(tilt<=.15))/total)if total else None,
        proxy_note='rigid correction of probe-start offset/tilt; no dynamics, slip or calibration error model')
    m['conditional_gate_passed']=m['gate_passed']
    if m['coverage']<1:
        m['gate_passed']=None
        m['gate_note']='incomplete application coverage; errors above are conditional on available estimates'
    return m


def load(root,smoke=False):
    root=Path(root);index=json.loads((root/'index.json').read_text());entries=index['episodes']
    allowed={'smoke'}if smoke else {'train','test'}
    if not entries or any(r['split']not in allowed for r in entries):raise ValueError('isolated --smoke required for smoke data')
    if not smoke and (sum(e['split']=='test'for e in entries)!=20 or len({e['seed']for e in entries})!=len(entries)):
        raise ValueError('require all 20 held-out test seeds and unique episode seeds')
    records=[]
    for e in entries:
        for name in e.get('probe_paths',[]):
            path=(root/name).resolve()
            if not path.is_relative_to(root.resolve()):raise ValueError('unsafe probe path')
            with np.load(path,allow_pickle=False)as a:r={k:a[k].copy()for k in a.files}
            if int(r['seed'])!=e['seed']or str(r['split'])!=e['split']:raise ValueError('probe identity mismatch')
            records.append(r)
    return records,entries


def stack(records):
    enc=[encode(r)for r in records]
    return {k:np.stack([e[k]for e in enc])for k in enc[0]},np.stack([r['label_t1v2']for r in records])


def run(dataset,output,smoke=False,epochs=80,device='cpu'):
    records,entries=load(dataset,smoke);valid=[r for r in records if bool(r['quality_valid'])]
    train=[r for r in valid if str(r['split'])in({'smoke'}if smoke else{'train'})]
    test_all=records if smoke else [r for r in records if str(r['split'])=='test']
    test=train if smoke else [r for r in valid if str(r['split'])=='test']
    if not train or not test:raise ValueError('no eligible training/evaluation probe records')
    seeds=sorted({int(r['seed'])for r in train});dev_seeds=set(seeds[-max(1,len(seeds)//5):])if not smoke and len(seeds)>2 else set()
    dev=[r for r in train if int(r['seed'])in dev_seeds];fit_records=[r for r in train if int(r['seed'])not in dev_seeds]
    x,y=stack(fit_records);allx,ally=stack(train);tx,ty=stack(test)
    output=Path(output);output.mkdir(parents=True,exist_ok=False);started=time.monotonic()
    report=dict(schema='s2c-t1v2-study-v1',feature_schema=FEATURE_SCHEMA,smoke=smoke,train_episodes=len(seeds),train_probes=len(train),test_probes=len(test),
        test_episodes_with_probe=len({int(r['seed']) for r in test_all}),
        test_episodes_with_usable_probe=len({int(r['seed']) for r in test}),application_test_probes=len(test_all),complete_episodes=len(entries),no_probe_episodes=sum(not r.get('probe_paths')for r in entries),
        aborted_or_bad_probes=len(records)-len(valid),development_seeds=sorted(dev_seeds),closed_loop_authorized=False,results={})
    for family in ('ridge','gbm','mlp','cnn'):
        candidates=([.1,1.,10.]if family=='ridge'else[5,10]if family=='gbm'else[32,64]if family=='mlp'else[16])if dev else[1. if family=='ridge' else 5 if family=='gbm' else 32]
        best=candidates[0];loss=float('inf')
        if dev:
            vx,vy=stack(dev)
            for parameter in candidates:
                model=fit(x,y,family,parameter,epochs,device);err=float(np.mean((ST.predict_model(model,vx)-vy)**2))
                if err<loss:best,loss=parameter,err
        model=fit(allx,ally,family,best,epochs,device)
        pred=ST.predict_model(model,tx)
        report['results'][family]=dict(parameter=best,metrics=score(ty,pred,not smoke,total=len(test_all)),development_loss=loss if dev else None)
        joblib.dump(dict(model=model,family=family,schema='s2c-t1v2-model-v1',feature_schema=FEATURE_SCHEMA,closed_loop_authorized=False),output/f'{family}.joblib')
    physics=[];ids=[]
    for i,r in enumerate(test):
        legs=[dict(event=D.PROBE_EVENTS[int(event)],position_mm=pos.tolist(),direction=direction.tolist(),distance_mm=float(np.linalg.norm(pos[:2])))for event,pos,direction in zip(r['leg_event'],r['leg_event_position_mm'],r['leg_directions'])]
        estimate=physics_estimate(legs)
        if estimate is not None:ids.append(i);physics.append(estimate)
    report['results']['physics']=score(ty[ids],np.asarray(physics),not smoke,total=len(test_all))if ids else dict(coverage=0.,gate_passed=None,proxy_entry_xy_fraction=0.,proxy_entry_xy_tilt_fraction=0.,reason='no usable directional evidence; abstained')
    report['wall_s']=time.monotonic()-started
    (output/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False));return report


def predict_bundle(bundle,record):
    if bundle.get('feature_schema')!=FEATURE_SCHEMA:raise ValueError('probe feature schema mismatch')
    x={k:v[None]for k,v in encode(record).items()}
    return ST.predict_model(bundle['model'],x)[0]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--smoke',action='store_true');p.add_argument('--epochs',type=int,default=80);p.add_argument('--device',default='cpu');a=p.parse_args()
    r=run(a.dataset,a.output,a.smoke,min(a.epochs,2)if a.smoke else a.epochs,a.device)
    print(json.dumps(dict(output=str(a.output),train_probes=r['train_probes'],test_probes=r['test_probes'],wall_s=r['wall_s'])))


if __name__=='__main__':
    import skill_s2c_train
    skill_s2c_train.main()
