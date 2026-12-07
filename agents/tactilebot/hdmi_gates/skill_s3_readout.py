"""Sensor-only S3 decisions, plus a separate evaluation-only attribution sink.

Setup, hole frame and the once-per-episode free-air tip calibration remain
privileged. No loaded plug geometry or truth labels are accepted by decisions.
"""
from pathlib import Path
import numpy as np
from skill_s2_dataset import sensor_features
from skill_policy import face_correction

CLEARED_TARGETS={'T1','T3','T4'}
NODES=('approach','rim_detect','T1 correction','lift-clear T4','seated T3','in-hole fallback','controller')


class SensorRow(dict):
    """Reject accidental simulator truth reads at the live-policy boundary."""
    def __getitem__(self,key):
        if str(key).startswith('truth_'):raise RuntimeError('truth read in readout control: '+key)
        return super().__getitem__(key)
    def get(self,key,default=None):
        if str(key).startswith('truth_'):raise RuntimeError('truth read in readout control: '+key)
        return super().get(key,default)


def sensor_row(row):
    keys=['phase','step','time_s','q','q_cmd','sensor_proprio_travel_mm','sensor_commanded_travel_mm']
    keys += [f'{kind}_{side}' for side in ('left','right') for kind in ('F','T','Fw','Tw','Ff','Tf')]
    return SensorRow({**{k:row[k] for k in keys},**({'rim_probe':row['rim_probe']}if 'rim_probe'in row else {})})


def iterative_correction(estimate,step_mm=.5):
    """Bounded XY-only update; predicted tilt is diagnostic until cleared."""
    estimate=np.asarray(estimate,float)
    if estimate.shape!=(4,)or not np.isfinite(estimate).all():raise ValueError('invalid probe prediction')
    xy=-estimate[:2];xy*=min(1.,step_mm/max(float(np.linalg.norm(xy)),1e-12))
    return np.r_[xy,0.],np.zeros(3)


class LiveReadout:
    def __init__(self,path,targets='T1,T3,T4',window_s=.5,probe_bundle=None):
        self.targets={x.strip().upper() for x in targets.split(',')}
        if not self.targets or not self.targets<=CLEARED_TARGETS:raise ValueError('only T1,T3,T4 may be selected')
        path=Path(path);path=path/'bundle.joblib' if path.is_dir() else path
        import joblib
        self.bundle=joblib.load(path)
        self.probe_bundle=joblib.load(probe_bundle)if probe_bundle is not None else None
        if self.probe_bundle is not None:
            from skill_s2c_train import FEATURE_SCHEMA
            if 'T1'not in self.targets or self.probe_bundle.get('feature_schema')!=FEATURE_SCHEMA:
                raise ValueError('active T1 needs selected T1 and current probe feature schema')
        missing={x.lower() for x in self.targets if x!='T1'or self.probe_bundle is None}-set(self.bundle['models'])
        if missing:raise ValueError('missing target models: '+str(missing))
        self.bundle=dict(self.bundle,models={k:v for k,v in self.bundle['models'].items() if k.upper() in self.targets})
        self.window_s=window_s;self.cached_step=None;self.cached={};self.decisions=[]
        self.threshold_commanded_mm=None;self.fallback_count=0

    def predict(self,rows,marker_log):
        if not rows:return {}
        step=rows[-1]['step']
        if step==self.cached_step:return self.cached
        if marker_log is None or marker_log.steps[-1]!=step:raise ValueError('live markers missing/misaligned')
        times=np.asarray([r['time_s'] for r in rows])
        start=int(np.searchsorted(times,times[-1]-self.window_s,side='right')-1)
        self.cached_step=step;self.cached={}
        if start<0:return self.cached  # fail closed until a full history exists
        selected=rows[start:]
        if marker_log.steps[start:] != [r['step'] for r in selected]:raise ValueError('marker history misaligned')
        features=sensor_features([sensor_row(r) for r in selected],marker_log.fields[start:],self.window_s)
        # Only evaluate the current causal endpoint. Preserve all per-step inputs.
        features['window_start']=features['window_start'][-1:]
        features['window_end']=features['window_end'][-1:]
        if not len(features['window_end']):return self.cached
        from skill_s2_train import bundle_predict
        predicted=bundle_predict(self.bundle,features,device='cpu')
        self.cached={k:np.asarray(v)[0] for k,v in predicted.items()}
        return self.cached

    def seated(self,rows,markers):
        value=bool(self.predict(rows,markers).get('t3',False))
        if value and self.threshold_commanded_mm is None:
            self.threshold_commanded_mm=float(sensor_row(rows[-1])['sensor_commanded_travel_mm'])
        return value

    def clear(self,rows,markers,force_norm):
        return bool(self.predict(rows,markers).get('t4',False)) and force_norm<=2.

    def face(self,rows,markers,probe=None):
        if self.probe_bundle is not None:
            if probe is None or not probe['quality_valid']:raise ValueError('completed valid probe required')
            if markers is None or list(markers.steps)!=[r['step']for r in rows]:raise ValueError('probe marker history misaligned')
            from skill_s2_dataset import probe_features
            from skill_s2c_train import predict_bundle
            # Restrict labels at the boundary, including the nested probe metadata.
            meta={k:v for k,v in probe.items()if k not in ('label_start','conditioning_label_start')}
            features=probe_features({'trace':[sensor_row(r)for r in rows]},markers.fields,meta)
            prediction=predict_bundle(self.probe_bundle,features)
            correction=iterative_correction(prediction)
            self.decisions.append(dict(target='T1v2',step=rows[-1]['step'],estimate=prediction.tolist(),xy_mm=correction[0].tolist(),tilt_applied=False))
            return correction
        p=self.predict(rows,markers).get('t1')
        if p is None:raise ValueError('T1 unavailable at pre-lift rim window')
        return face_correction(p[:2],p[2:])

    @staticmethod
    def handover(event):
        # Ambiguous jam/saturation is always lifted. No uncleared in-hole classifier
        # or T5 correction is used. rim_edge is an existing sensor-controller event.
        return 'edge' if event=='rim_edge' else 'in_hole_fallback_lift'

    @staticmethod
    def stalled(rows):
        tail=[]
        for row in reversed(rows):
            r=sensor_row(row)
            if r['phase']!='push':break
            tail.append(r)
            if rows[-1]['time_s']-r['time_s']>=.5:
                forces=[np.linalg.norm(np.asarray(x['Fw_left'])+x['Fw_right']) for x in tail]
                return min(forces)>20 and np.ptp([x['sensor_proprio_travel_mm'] for x in tail])<.03
        return False


class Attribution:
    """Evaluation sink only. Its contents never select/modify a control command."""
    def __init__(self):self.events=[]
    def record(self,node,step,diverged,**details):
        if node not in NODES:raise ValueError('unknown attribution node')
        self.events.append(dict(node=node,step=int(step),diverged=bool(diverged),**details))
    def seated(self,row,selected):
        reference=bool(row['truth_seated'])
        self.record('seated T3',row['step'],selected!=reference,selected=selected,reference=reference)
    def clear(self,row,selected,force_norm):
        reference=bool(row['truth_min_tip_depth_mm']<=-.5 and force_norm<=2.)
        self.record('lift-clear T4',row['step'],selected!=reference,selected=selected,reference=reference)
    def rim(self,row):
        self.record('rim_detect',row['step'],False,selected='sensor contact',
                    reference='same S1M pad-force contact detector in both arms',
                    reference_min_tip_depth_mm=row['truth_min_tip_depth_mm'])
    def face(self,row,xy,rv,iterative=False):
        tx,tr=face_correction(row['truth_tip_offset_xy_mm'],row['truth_rel_tilt_deg'])
        if iterative:tx,tr=iterative_correction(np.r_[row['truth_tip_offset_xy_mm'],row['truth_rel_tilt_deg']])
        self.record('T1 correction',row['step'],np.linalg.norm(xy-tx)>.5 or np.linalg.norm(rv-tr)>.25,
                    xy_error_mm=float(np.linalg.norm(xy-tx)),tilt_error_deg=float(np.linalg.norm(rv-tr)),
                    reference='pre-lift truth; teacher post-lift remeasurement deliberately not used')
    def finish(self,success,terminal_node='controller'):
        first=next((e for e in sorted(self.events,key=lambda e:e['step']) if e['diverged']),None)
        return dict(success=bool(success),failure_node=None if success else first['node'] if first else terminal_node,
            first_divergence=first,events=self.events,
            attribution_note='first observed decision mismatch on this trajectory; not a causal counterfactual proof')
