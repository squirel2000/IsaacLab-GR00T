"""Offline S2 readouts. Smoke data never produces held-out gate claims.

Normal studies require 40 test seeds and tune only on episode-separated subsets
of the selected training seeds. Each learning-curve point is refitted on exactly
15/30/60/120 episodes after development selection. No simulator imports/actions.
"""
import argparse
import json
import os
from pathlib import Path
import time

import joblib
import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge, RidgeClassifier
from sklearn.multioutput import MultiOutputRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TARGETS = ('t1', 't2', 't3', 't4', 't5')
MODES = ('tactile', 'ft', 'both')
FAMILIES = ('ridge', 'gbm', 'mlp', 'cnn')
CLASS_COUNT = {'t2': 5, 't3': 2, 't4': 2}
# Attachment estimates only: raw contact-gradient and filtered duplicate channels
# remain in the dataset for audit, but are not additional deployed sensors.
ATTACHMENT_COLUMNS = list(range(6, 12)) + list(range(24, 30))


def load_dataset(root, smoke=False):
    root = Path(root)
    index = json.loads((root/'index.json').read_text())
    records = index['episodes']
    allowed = {'smoke'} if smoke else {'train', 'test'}
    if not records or any(r['split'] not in allowed for r in records):
        raise ValueError('smoke must be explicit and isolated from train/test')
    if not smoke:
        seeds = [r['seed'] for r in records]
        if len(set(seeds)) != len(seeds) or sum(r['split']=='test' for r in records) != 40:
            raise ValueError('require unique episode seeds and all 40 held-out test episodes')
    result = []
    for r in records:
        p = (root/r['path']).resolve()
        if not p.is_relative_to(root.resolve()):
            raise ValueError('dataset path escapes root')
        with np.load(p, allow_pickle=False) as z:
            d = {k: z[k].copy() for k in z.files}
        if int(d['seed']) != r['seed'] or str(d['split']) != r['split']:
            raise ValueError('index/episode identity mismatch')
        d['_record'] = r
        result.append(d)
    return result


def encode(d, mode):
    """Only whitelisted deployable inputs. No labels, phases, time or IDs enter X.

    Temporal endpoint/mean/std/change summarize F/T and proprio. Markers retain
    last/mean/std spatial grids (12 x 7 x 9). CNN also sees 16 causal F/T samples.
    Proprio/command is the identical baseline for every modality.
    """
    if mode not in MODES:
        raise ValueError('unknown modality')
    starts, ends = d['window_start'], d['window_end']
    if len(starts) != len(ends) or np.any(starts < 0) or np.any(ends > len(d['features_proprio'])) or np.any(ends <= starts):
        raise ValueError('invalid causal window indices')
    contexts, grids, sequences = [], [], []
    ft = np.asarray(d['features_ft'][:, ATTACHMENT_COLUMNS], np.float32)
    prop = np.asarray(d['features_proprio'], np.float32)
    markers = np.asarray(d['features_markers'], np.float32)
    for a, b in zip(starts, ends):
        def summary(v):
            return np.concatenate([v[-1], v.mean(0), v.std(0), v[-1]-v[0]])
        ctx = [summary(prop[a:b])]
        if mode != 'tactile':
            ctx.append(summary(ft[a:b]))
        contexts.append(np.concatenate(ctx))
        m = markers[a:b]
        grid = np.stack([m[-1], m.mean(0), m.std(0)]).transpose(0, 1, 4, 2, 3).reshape(12, 7, 9)
        grids.append(grid if mode != 'ft' else np.zeros_like(grid))
        ids = np.linspace(a, b-1, 16).astype(int)
        sequences.append(ft[ids].T if mode != 'tactile' else np.zeros((12, 16), np.float32))
    context = np.asarray(contexts, np.float32)
    grid = np.asarray(grids, np.float32)
    sequence = np.asarray(sequences, np.float32)
    flat = np.concatenate([context, grid.reshape(len(grid), -1)], 1) if mode != 'ft' else context
    if not all(np.isfinite(x).all() for x in (flat, grid, sequence, context)):
        raise ValueError('non-finite features')
    return dict(flat=flat, grid=grid, sequence=sequence, context=context)


def take(x, ids):
    return {k: v[ids] for k, v in x.items()}


def concatenate(xs):
    return {k: np.concatenate([x[k] for x in xs]) for k in xs[0]}


def target_data(episodes, target, mode, cap=None):
    xs, ys = [], []
    for d in episodes:
        ids = np.flatnonzero(d['mask_'+target])
        if cap and len(ids) > cap:
            ids = ids[np.linspace(0, len(ids)-1, cap).astype(int)]
        if not len(ids):
            continue
        # Cache input-only encoding on this in-memory episode, never on disk.
        cache = d.setdefault('_encoding', {})
        if mode not in cache:
            cache[mode] = encode(d, mode)
        xs.append(take(cache[mode], ids))
        ys.append(d['label_'+target][ids])
    return (concatenate(xs), np.concatenate(ys)) if xs else (None, None)


class TorchEstimator:
    """Torch MLP or spatial-marker/temporal-F/T CNN, with train-only scaling."""
    def __init__(self, target, family, mode, width=32, epochs=80, device='cpu', seed=7):
        self.target, self.family, self.mode = target, family, mode
        self.width, self.epochs, self.device, self.seed = width, epochs, device, seed

    def _network(self):
        import torch
        from torch import nn
        output = CLASS_COUNT.get(self.target, self.nout)
        if self.family == 'mlp':
            return nn.Sequential(nn.Linear(len(self.mean['flat']), self.width), nn.ReLU(),
                nn.Linear(self.width, self.width), nn.ReLU(), nn.Linear(self.width, output))
        # Spatial branch genuinely uses 7x9 marker fields. F/T-only uses the
        # temporal convolution branch, not fabricated marker observations.
        class Net(nn.Module):
            def __init__(net, context_dim, width, modality):
                super().__init__()
                net.modality = modality
                net.spatial = nn.Sequential(nn.Conv2d(12, 8, 3, padding=1), nn.ReLU(),
                    nn.Conv2d(8, 8, 3, padding=1), nn.ReLU(), nn.Flatten())
                net.temporal = nn.Sequential(nn.Conv1d(12, 16, 3, padding=1), nn.ReLU(),
                    nn.Conv1d(16, 8, 3, padding=1), nn.ReLU(), nn.AdaptiveAvgPool1d(1), nn.Flatten())
                size = context_dim + (504 if modality != 'ft' else 0) + (8 if modality != 'tactile' else 0)
                net.head = nn.Sequential(nn.Linear(size, width), nn.ReLU(), nn.Linear(width, output))
            def forward(net, x):
                parts = [x['context']]
                if net.modality != 'ft': parts.append(net.spatial(x['grid']))
                if net.modality != 'tactile': parts.append(net.temporal(x['sequence']))
                return net.head(torch.cat(parts, 1))
        return Net(len(self.mean['context']), self.width, self.mode)

    def _scaled(self, x):
        return {k: (v-self.mean[k])/self.std[k] for k, v in x.items()}

    def fit(self, x, y):
        import torch
        torch.set_num_threads(int(os.environ.get('OMP_NUM_THREADS', '4')))
        torch.manual_seed(self.seed)
        self.nout = y.shape[1] if y.ndim == 2 else 1
        self.mean, self.std = {}, {}
        for k, v in x.items():
            axes = (0, 2, 3) if k == 'grid' else (0, 2) if k == 'sequence' else (0,)
            keep = k in ('grid', 'sequence')
            self.mean[k] = v.mean(axis=axes, keepdims=keep)
            self.std[k] = np.maximum(v.std(axis=axes, keepdims=keep), 1e-5)
        self.ymean = y.mean(0) if self.target not in CLASS_COUNT else 0
        self.ystd = np.maximum(y.std(0), 1e-5) if self.target not in CLASS_COUNT else 1
        self.net = self._network().to(self.device)
        opt = torch.optim.Adam(self.net.parameters(), lr=.001, weight_decay=1e-4)
        z = self._scaled(x)
        rng = np.random.default_rng(self.seed)
        if self.target in CLASS_COUNT:
            counts = np.bincount(y.astype(int), minlength=CLASS_COUNT[self.target])
            weights = np.divide(len(y), np.maximum(counts, 1)*len(counts))
            loss_fn = torch.nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32, device=self.device))
        else:
            loss_fn = torch.nn.MSELoss()
        self.net.train()
        for _ in range(self.epochs):
            order = rng.permutation(len(y))
            for start in range(0, len(y), 128):
                ids = order[start:start+128]
                batch = {k: torch.as_tensor(v[ids], device=self.device) for k, v in z.items()}
                pred = self.net(batch['flat'] if self.family == 'mlp' else batch)
                yy = y[ids].astype(int) if self.target in CLASS_COUNT else (y[ids]-self.ymean)/self.ystd
                truth = torch.as_tensor(yy, device=self.device, dtype=torch.long if self.target in CLASS_COUNT else torch.float32)
                opt.zero_grad(); loss = loss_fn(pred, truth); loss.backward(); opt.step()
        # Serialize only CPU state, not a local Net class or CUDA allocation.
        self.state = {k: v.detach().cpu() for k, v in self.net.state_dict().items()}
        del self.net
        return self

    def predict(self, x):
        import torch
        net = self._network().to(self.device); net.load_state_dict(self.state); net.eval()
        scaled = self._scaled(x); predictions = []
        with torch.no_grad():
            for a in range(0, len(x['flat']), 256):
                z = {k: torch.as_tensor(v[a:a+256], device=self.device) for k, v in scaled.items()}
                p = net(z['flat'] if self.family == 'mlp' else z).cpu().numpy()
                predictions.append(p.argmax(1) if self.target in CLASS_COUNT else p*self.ystd+self.ymean)
        return np.concatenate(predictions)


def fit_model(x, y, target, family, mode, parameter=1., epochs=80, device='cpu'):
    if target in CLASS_COUNT and len(np.unique(y)) == 1:
        model = DummyClassifier(strategy='constant', constant=y[0]).fit(x['flat'], y)
    elif family == 'ridge':
        estimator = RidgeClassifier(alpha=parameter, class_weight='balanced') if target in CLASS_COUNT else Ridge(alpha=parameter)
        model = make_pipeline(StandardScaler(), estimator).fit(x['flat'], y)
    elif family == 'gbm':
        kwargs = dict(max_leaf_nodes=int(parameter), max_iter=40 if epochs <= 2 else 100,
                      min_samples_leaf=5, l2_regularization=1., random_state=7)
        estimator = HistGradientBoostingClassifier(**kwargs, class_weight='balanced') if target in CLASS_COUNT else MultiOutputRegressor(HistGradientBoostingRegressor(**kwargs))
        model = estimator.fit(x['flat'], y)
    else:
        model = TorchEstimator(target, family, mode, width=int(parameter), epochs=epochs, device=device).fit(x, y)
    return model


def predict_model(model, x):
    return model.predict(x if isinstance(model, TorchEstimator) else x['flat'])


def metrics(target, truth, predicted, validated=True):
    truth, predicted = np.asarray(truth), np.asarray(predicted)
    if not len(truth) or truth.shape != predicted.shape or not np.isfinite(predicted).all():
        raise ValueError('empty, non-finite or mismatched predictions')
    out = dict(n=len(truth))
    def p90(x): return float(np.percentile(x, 90))
    if target == 't1':
        mag, pmag = np.linalg.norm(truth[:, :2], axis=1), np.linalg.norm(predicted[:, :2], axis=1)
        ids = mag > 1e-6
        angles = np.full(int(ids.sum()), 180.)
        ok = pmag[ids] > 1e-12
        angles[ok] = np.rad2deg(np.arccos(np.clip(np.sum(truth[ids, :2][ok]*predicted[ids, :2][ok], 1)/(mag[ids][ok]*pmag[ids][ok]), -1, 1)))
        out.update(direction_p90_deg=p90(angles) if len(angles) else None, direction_n=int(ids.sum()),
            magnitude_p90_mm=p90(abs(mag-pmag)), tilt_p90_deg=p90(np.linalg.norm(truth[:, 2:]-predicted[:, 2:], axis=1)))
        passed = None if not len(angles) else out['direction_p90_deg'] <= 30 and out['magnitude_p90_mm'] <= .5 and out['tilt_p90_deg'] <= .25
    elif target == 't2':
        matrix = np.zeros((5, 5), int)
        for a, b in zip(truth.astype(int), predicted.astype(int)):
            if not 0 <= b < 5: raise ValueError('invalid contact class')
            matrix[a, b] += 1
        stuck = np.isin(truth, [1, 3])
        support = [int(np.sum(truth == c)) for c in [1, 3]]
        score = float(np.mean(truth[stuck] == predicted[stuck])) if stuck.any() else None
        out.update(stuck_type_accuracy=score, stuck_type_support=dict(rim=support[0], in_hole_stuck=support[1]),
            per_type_accuracy={str(c): float(np.mean(predicted[truth==c] == c)) if np.any(truth==c) else None for c in [1,3]},
            accuracy=float(np.mean(truth==predicted)), confusion_matrix=matrix.tolist())
        passed = score >= .95 if all(support) else None
    elif target == 't3':
        positive, negative = truth.astype(bool), ~truth.astype(bool)
        recall = float(np.mean(predicted[positive].astype(bool))) if positive.any() else None
        false = float(np.mean(predicted[negative].astype(bool))) if negative.any() else None
        out.update(recall=recall, false_seated_rate=false, positive_n=int(positive.sum()), nonseated_n=int(negative.sum()))
        passed = recall >= .98 and false <= .01 if recall is not None and false is not None else None
    elif target == 't4':
        out['accuracy'] = float(np.mean(truth == predicted)); passed = out['accuracy'] >= .98
    else:
        out['tilt_p90_deg'] = p90(np.linalg.norm(truth-predicted, axis=1)); passed = out['tilt_p90_deg'] <= .25
    out.update(threshold_check=None if passed is None else bool(passed), gate_passed=bool(passed) if passed is not None and validated else None,
               evaluation='held_out_seed' if validated else 'smoke_resubstitution_not_a_gate')
    return out


def development_split(episodes):
    ordered = sorted(episodes, key=lambda d: (d['_record']['seed'], d['_record']['episode_id']))
    ndev = max(1, int(round(len(ordered)*.2)))
    return ordered[:-ndev], ordered[-ndev:]


def development_loss(target, y, p):
    return float(np.mean(y != p)) if target in CLASS_COUNT else float(np.mean((y-p)**2))


def transfer_comparison(target, reference, transferred):
    """Transfer is evaluated after model selection; error >2x blocks deployment."""
    keys=dict(t1=['direction_p90_deg','magnitude_p90_mm','tilt_p90_deg'],
              t2=['stuck_type_accuracy'],t3=['recall','false_seated_rate'],
              t4=['accuracy'],t5=['tilt_p90_deg'])[target]
    comparisons={}
    for key in keys:
        a,b=reference.get(key),transferred.get(key)
        if a is None or b is None:continue
        if key in ('accuracy','stuck_type_accuracy','recall'):a,b=1-a,1-b
        comparisons[key]=dict(reference_error=a,transfer_error=b,
            error_ratio=None if a==0 else b/a,exceeds_2x=bool(b>2*a))
    return dict(metrics=comparisons,barrier_dependent=any(v['exceeds_2x'] for v in comparisons.values()),
                closed_loop_authorized=False)


def train_study(dataset, output, smoke=False, families=FAMILIES, modes=MODES, curves=(15,30,60,120),
                epochs=80, device='cpu', cap=2000, barrier_report=None, transfer_dataset=None):
    episodes = load_dataset(dataset, smoke)
    train = [d for d in episodes if d['_record']['split'] in ({'smoke'} if smoke else {'train'})]
    test = [] if smoke else [d for d in episodes if d['_record']['split']=='test']
    transfer=[]
    if transfer_dataset:
        if smoke:raise ValueError('transfer evaluation requires held-out seeds, not smoke')
        transfer=[d for d in load_dataset(transfer_dataset) if d['_record']['split']=='test']
        if {d['_record']['seed'] for d in transfer}!={d['_record']['seed'] for d in test}:
            raise ValueError('transfer test seeds must match reference held-out seeds')
        if any(not np.isclose(float(d['d_hat_mm']),.4) for d in transfer):
            raise ValueError('transfer episodes must use d_hat 0.4 mm')
        if any(not np.isclose(float(d['d_hat_mm']),.5) for d in episodes):
            raise ValueError('reference transfer study must use d_hat 0.5 mm')
    train.sort(key=lambda d: (d['_record']['seed'], d['_record']['episode_id']))
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    if not smoke:
        if any(n < 1 for n in curves):
            raise ValueError('learning-curve points must be positive')
        # Clamp the top point to all available training episodes (setup-failure skips are recorded
        # in skipped_failed*.jsonl); never more than 1 short per requested point is silently allowed.
        if any(n > len(train) + 1 for n in curves):
            raise ValueError('insufficient training episodes for requested learning curve')
        curves = tuple(sorted({min(n, len(train)) for n in curves}))
    curves = (len(train),) if smoke else tuple(curves)
    policy = json.loads(Path(barrier_report).read_text()).get('policy') if barrier_report else None
    report = dict(schema='s2-training-v1', smoke=smoke, tuning='fixed single candidate in smoke; training-seed development only otherwise',
        gate_definitions='S2_PLAN.md; T2 accuracy among true rim/in-hole-stuck rows, both types required',
        inputs='attachment Fw/Tw only; proprio/command baseline in all modalities; no truth geometry',
        closed_loop_authorized=False, barrier_policy=policy, results=[])
    started = time.time()
    for n in curves:
        selected = train[:n]
        fit_eps, dev_eps = development_split(selected) if not smoke else (selected, [])
        for mode in modes:
            for family in families:
                folder = output/f'n{n}_{mode}_{family}'; folder.mkdir()
                bundle = dict(schema='s2-models-v1', modality=mode, family=family, models={}, smoke=smoke,
                    training_seeds=[d['_record']['seed'] for d in selected], closed_loop_authorized=False, barrier_policy=policy)
                for target in TARGETS:
                    x, y = target_data(fit_eps, target, mode, cap)
                    record = dict(episodes=n, modality=mode, family=family, target=target)
                    if x is None:
                        record.update(status='no_training_target_windows'); report['results'].append(record); continue
                    candidates = [1.] if family=='ridge' else [7] if family=='gbm' else [32]
                    if not smoke: candidates = [0.1,1.,10.] if family=='ridge' else [7,15] if family=='gbm' else [32,64]
                    vx, vy = target_data(dev_eps, target, mode, cap) if dev_eps else (None, None)
                    best, best_loss = candidates[0], float('inf')
                    if vx is not None:
                        for parameter in candidates:
                            m = fit_model(x,y,target,family,mode,parameter,epochs,device)
                            loss = development_loss(target,vy,predict_model(m,vx))
                            if loss < best_loss: best, best_loss = parameter, loss
                    allx, ally = target_data(selected,target,mode,cap)
                    m = fit_model(allx,ally,target,family,mode,best,epochs,device)
                    bundle['models'][target] = m
                    # Test labels are consumed only here, after development choice and final refit.
                    tx, ty = (allx, ally) if smoke else target_data(test,target,mode,None)
                    record.update(status='fit', parameter=best, train_windows=len(ally),
                        development_loss=None if vx is None else best_loss,
                        development_seeds=[d['_record']['seed'] for d in dev_eps])
                    record['metrics'] = metrics(target,ty,predict_model(m,tx),not smoke) if tx is not None else dict(gate_passed=None,reason='no_test_target_windows')
                    if transfer:
                        qx,qy=target_data(transfer,target,mode,None)
                        if qx is not None:
                            record['transfer_metrics']=metrics(target,qy,predict_model(m,qx),True)
                            record['transfer_comparison']=transfer_comparison(target,record['metrics'],record['transfer_metrics'])
                    report['results'].append(record)
                # Model objects serialize from an importable module even when CLI runs as __main__.
                joblib.dump(bundle,folder/'bundle.joblib')
                (folder/'metadata.json').write_text(json.dumps({k:v for k,v in bundle.items() if k!='models'},indent=2))
    report['wall_s'] = time.time()-started
    (output/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    return report


def bundle_predict(bundle, data, device='cpu'):
    x = encode(data,bundle['modality']); out = {}
    for target, model in bundle['models'].items():
        if isinstance(model,TorchEstimator): model.device=device
        out[target] = predict_model(model,x)
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--smoke',action='store_true'); p.add_argument('--device',default='cpu')
    p.add_argument('--families',nargs='+',choices=FAMILIES,default=list(FAMILIES)); p.add_argument('--modalities',nargs='+',choices=MODES,default=list(MODES))
    p.add_argument('--learning-curves',nargs='+',type=int,default=[15,30,60,120],
                   help='episode counts; a value above the available training episodes is clamped to all of them (e.g. 119 after a skipped setup failure)')
    p.add_argument('--epochs',type=int,default=80); p.add_argument('--max-train-windows-per-episode',type=int,default=2000)
    p.add_argument('--barrier-report',type=Path)
    p.add_argument('--transfer-dataset',type=Path,help='optional d_hat 0.4 matched held-out seed dataset; never tunes')
    a=p.parse_args()
    if a.epochs<1 or a.max_train_windows_per_episode<1:p.error('positive epochs and window cap required')
    report=train_study(a.dataset,a.output,a.smoke,a.families,a.modalities,a.learning_curves,
        min(a.epochs,2) if a.smoke else a.epochs,a.device,min(a.max_train_windows_per_episode,96) if a.smoke else a.max_train_windows_per_episode,a.barrier_report,a.transfer_dataset)
    print(json.dumps(dict(output=str(a.output),fits=len(report['results']),wall_s=report['wall_s'],smoke=a.smoke)))


if __name__=='__main__':
    # Avoid __main__.TorchEstimator pickles: invoke the importable module's CLI.
    import skill_s2_train
    skill_s2_train.main()
