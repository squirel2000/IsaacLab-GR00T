"""Predeclared, offline four-cardinal smoke gate; truth evaluates, never controls.

No launch side effects. Bulk may be launched by the operator only for gate_passed.
"""
import argparse,json
from pathlib import Path
import numpy as np
from skill_rim_probe import physics_evidence
from skill_s2c_analyze import analyze


def evaluate(episodes,max_tangential_n=1.05):
    trials=[]
    for e in episodes:
        if len(e['probes'])!=1:
            trials.append(dict(path=e['path'],passed_safety=False,direction_consistent=False,reason='one probe required'));continue
        p=e['probes'][0];evidence=physics_evidence(p['legs']);truth=-np.asarray(p['label_offset_xy_mm'])
        direction=evidence['opening_direction'];angle=None
        if direction is not None and np.linalg.norm(truth)>1e-9:
            angle=float(np.rad2deg(np.arccos(np.clip(np.asarray(direction)@truth/np.linalg.norm(truth),-1,1))))
        no_slip=p['status']!='marker_slip' and not any(r.get('abort_reason')=='marker_slip'for r in p['legs'])
        no_force_trip=not any(token in p['status']for token in ('force_limit','force_cap')) and not any(any(token in r.get('abort_reason','')for token in ('force_limit','force_cap'))for r in p['legs'])
        safety=no_force_trip and p.get('duration_sim_s',p['duration_total_sim_s'])>0 and no_slip and p['peak_tangential_force_N']<=max_tangential_n and p['peak_axial_force_N']<=(3. if p.get('mode')=='tilt'else 2.) and p['raw_peak_inhand_rotation_deg']<=.2
        complete=p['status']=='complete'and len(p['legs'])==4 and all(r.get('return_complete',False)for r in p['legs'])
        consistent=angle is not None and angle<=30. and len(p['legs'])==4
        trials.append(dict(path=e['path'],mode=p.get('mode','cross'),passed_safety=bool(safety),probe_complete=complete,
            no_slip_abort=no_slip,no_force_cap_trip=no_force_trip,direction_consistent=bool(consistent),opening_error_deg=angle,
            physics_evidence=evidence,peak_tangential_force_N=p['peak_tangential_force_N'],
            peak_axial_force_N=p['peak_axial_force_N'],peak_loaded_rotation_deg=p['raw_peak_inhand_rotation_deg'],
            status=p['status'],duration_sim_s=p['duration_total_sim_s'],probe_wall_s=p['wall_s'],legs=p['legs']))
    axial_cap=3. if trials and all(t.get('mode')=='tilt'for t in trials)else 2.
    n=sum(t['direction_consistent']for t in trials)
    return dict(schema='s2c2-four-smoke-gate-v1',gate_passed=bool(len(trials)==4 and all(t['passed_safety']for t in trials)and n>=3),
        direction_consistent_count=n,trials=trials,
        criteria=dict(episodes=4,no_slip_abort=True,max_tangential_N=max_tangential_n,max_axial_N=axial_cap,max_loaded_rotation_deg=.2,
                      min_direction_consistent=3,max_direction_error_deg=30.,min_evidence_contrast=.1,complete_returns_reported=True),
        note=f'Lateral gate {max_tangential_n} N (S2C3 uses strict 1.0). Return completion is reported separately. Direction/magnitude heuristics are not T1 accuracy validation.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--episodes',nargs='+',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--max-tangential-n',type=float,default=1.05);a=p.parse_args()
    report=evaluate([analyze(path)for path in a.episodes],max_tangential_n=a.max_tangential_n)
    with a.output.open('x')as f:json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps(dict(gate_passed=report['gate_passed'],direction_consistent_count=report['direction_consistent_count'])))
