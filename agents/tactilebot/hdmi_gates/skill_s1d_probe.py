"""Bounded diagnostic d_hat probes and CPU-only comparison; no default policy changes."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import numpy as np
import skill_verify as V
import skill_policy as P
from skill_s1b_run import BASE, ROOT, COMMON, conditions, ps_snapshot, lab_pids, episode

OUT=ROOT/'s1b_runs/s1c_dhat_probe'
CONDITIONS={c[0]:c for c in conditions()}
WARNING=re.compile(r'(?:\bwarn(?:ing)?\b|\berror\b|failed|failure|assertion|traceback|runtimeerror)',re.I)
SOLVER=re.compile(r'uipc|newton|solver|line.?search|cuda|penetrat|intersection|infeasible|nan\b|infinity',re.I)

def json_write(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False)+'\n')
BENIGN=('Seed not set for the environment','CCD is not supported on GPU')
def solver_problem(line):
    if any(b in line for b in BENIGN):return False
    # Isolated Newton max-iteration exits are reported (counted) but only abort when repeated.
    if 'Newton Iteration Exits' in line:return False
    return bool('[DHAT_PROBE_ABORT]' in line or 'Traceback (most recent call last)' in line
                or (WARNING.search(line) and SOLVER.search(line)))

def angle(a,b):
    m=P.rotation(a).T@P.rotation(b)
    return float(np.rad2deg(np.arccos(np.clip((np.trace(m)-1)/2,-1,1))))

def seating_definitions(e):
    rows=e['trace'][:e.get('terminal_trace_rows',len(e['trace']))]
    # Remove native metadata ONLY from a derived verifier input; never alter saved rows.
    derived=[{k:v for k,v in r.items() if k!='truth_d_hat_mm'} for r in rows]
    native=V.episode_verdict(rows,e['hole_depth_mm'],e['d_hat_mm'])
    original=V.episode_verdict(derived,e['hole_depth_mm'],.5)
    hold=e.get('confirmation')
    return dict(native_dhat_mm=e['d_hat_mm'],native_outcome=e['outcome'],
        native_threshold=native['seated_new'],native_confirmed=e.get('seated_confirmed'),
        original_05_retrospective_outcome=original['outcome'],
        original_05_threshold=original['seated_new'],
        original_05_same_hold_confirmed=None if not hold else V.seated_confirmed(hold['truth_min_tip_depth_mm'],e['hole_depth_mm'],.5),
        legacy=native['seated_legacy'],
        native_threshold_depth_mm=e['hole_depth_mm']-e['d_hat_mm']-.15,
        original_threshold_depth_mm=e['hole_depth_mm']-.5-.15,
        caveat='Retrospective label on the observed probe trajectory, not the outcome of a hypothetical 0.5 mm controller.')

def summarize(directory,name,dhat,runtime=None):
    e=episode(directory)
    if e is None:return dict(condition=name,d_hat_mm=dhat,episode_available=False)
    rows=e['trace'];base=rows[0];push=[r for r in rows if r['phase']=='push']
    first=next(i for i,r in enumerate(rows) if r['phase']=='push');initial_end=first
    while initial_end+1<len(rows) and rows[initial_end+1]['phase']=='push':initial_end+=1
    active=lambda r:angle(base['truth_inhand_rotvec_deg'],r['truth_inhand_rotvec_deg'])
    # Define contact from a sustained rise above free-space force, not a single noisy frame.
    free=[r['truth_force_N'] for r in rows if r['truth_min_tip_depth_mm']<-.8]
    free=np.array(free[:120] or [base['truth_force_N']])
    threshold=max(1.,float(np.median(free)+5*np.std(free)))
    contact=None
    for i in range(max(0,len(push)-2)):
        if all(r['truth_force_N']>=threshold for r in push[i:i+3]):contact=push[i];break
    rim=[r for r in push if -.6<=r['truth_min_tip_depth_mm']<=.3]
    pre=[float(np.linalg.norm(base['Fw_'+s])) for s in ('left','right')]
    griplog=directory/'diagnostic_grasp.jsonl'
    grasp=[json.loads(x) for x in griplog.read_text().splitlines()] if griplog.exists() else []
    result=dict(condition=name,d_hat_mm=dhat,episode_available=True,source=str(directory),
        precontact_inhand_rotvec_deg=base['truth_inhand_rotvec_deg'],
        precontact_inhand_offset_mm=base['truth_inhand_offset_mm'],precontact_pad_force_N=pre,
        precontact_net_force_N=base['truth_force_N'],grip=e.get('grip'),
        first_grasp_sample=grasp[0] if grasp else None,
        gross_grasp_alarm=any(r['slip_mm']>10 or (r['slip_mm']>5 and max(r['pad_force_N'])<1) for r in grasp),
        grasp_samples=len(grasp),max_grasp_translation_mm=max((r['slip_mm'] for r in grasp),default=None),
        contact_definition='First 3 consecutive push rows >= max(1N, free mean+5sd); free rows depth<-0.8mm (first 120).',
        contact_threshold_N=threshold,first_contact_step=None if contact is None else contact['step'],
        first_contact_height_above_rim_mm=None if contact is None else -contact['truth_min_tip_depth_mm'],
        first_contact_force_N=None if contact is None else contact['truth_force_N'],
        peak_rim_force_N=max((r['truth_force_N'] for r in rim),default=None),
        rim_window_mm=[-.6,.3],
        entry_initial_end_deg=active(rows[initial_end]),entry_push_peak_deg=max(map(active,push)),entry_end_deg=active(push[-1]),
        corrections=len(e['corrections']),setup=e.get('start'),
        residual_axial_out_mm=e.get('residual_axial_out_mm'),residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
        residual_out_force_N=e.get('residual_out_force_N'),withdraw_residual_valid=e.get('withdraw_residual_valid'),
        final_min_tip_depth_mm=e.get('final_min_tip_depth_mm'),
        runtime_s=runtime,trace_rows=len(rows),recorded_control_duration_s=rows[-1]['time_s']-rows[0]['time_s'],
        **seating_definitions(e))
    if runtime:
        data=(directory/'run.log').read_text(errors='replace')
        steps=re.findall(r'Step\s+(\d+).*?Running\s+([\d.]+)s',data)
        result['last_control_step']=int(steps[-1][0]) if steps else None
        result['last_reported_running_s']=float(steps[-1][1]) if steps else None
        result['steps_per_wall_s_including_startup']=result['last_control_step']/runtime if steps else None
        result['steps_per_reported_running_s']=int(steps[-1][0])/float(steps[-1][1]) if steps and float(steps[-1][1]) else None
    return result

def stop_owned(pids,out,reason):
    actions=[]
    for item in pids:
        pid=item['pid']
        try:
            tokens=Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
            args=[x.decode() for x in tokens if x]
            if len(args)<2 or not args[1].endswith('/hdmi_lab.py'):continue
            if '--out' not in args or Path(args[args.index('--out')+1])!=out:continue
            os.kill(pid,signal.SIGTERM);actions.append(dict(pid=pid,signal='SIGTERM',reason=reason))
        except (ProcessLookupError,FileNotFoundError):pass
    json_write(out/'owned_stop.json',actions)


def run_one(name,dhat):
    OUT.mkdir(parents=True,exist_ok=True)
    ledger=OUT/'launch_ledger.json'
    launches=json.loads(ledger.read_text()) if ledger.exists() else []
    if len(launches)>=4:raise RuntimeError('Four-simulation diagnostic ceiling reached')
    out=OUT/f'dhat_{dhat:g}mm'/name
    if out.exists():raise FileExistsError(f'Preserve existing diagnostic: {out}')
    out.mkdir(parents=True)
    while True:
        checks=ps_snapshot();json_write(out/'preflight.json',checks)
        if not checks[1]['stdout'].strip():break
        print('Waiting for empty simulation process snapshot',flush=True);time.sleep(10)
    condition=CONDITIONS[name];_,offset,od,tilt,td=condition
    cmd=COMMON+['--skill-oracle','face','--skill-withdraw-residual',
        '--skill-start-offset-mm',str(offset),'--skill-start-offset-dir-deg',str(od),
        '--skill-start-tilt-deg',str(tilt),'--skill-start-tilt-dir-deg',str(td),
        '--diagnostic-d-hat-mm',str(dhat),'--out',str(out)]
    import shutil
    snap=out/'source';snap.mkdir()
    for f in ['hdmi_lab.py','skill_policy.py','skill_verify.py','dhat_probe_config.py']:shutil.copy2(BASE/'hdmi_gates'/f,snap/f)
    start=time.time();seen=[];issues=[];position=0;last=start;newton=0
    launches.append(dict(condition=name,d_hat_mm=dhat,directory=str(out),start_epoch=start,command=cmd))
    json_write(ledger,launches)
    with (out/'run.log').open('w') as log:
        proc=subprocess.Popen(cmd,cwd=BASE,env=dict(os.environ,OMP_NUM_THREADS='4'),stdout=log,stderr=subprocess.STDOUT)
        print(json.dumps(dict(launch=name,d_hat_mm=dhat,launcher_pid=proc.pid,command=cmd)),flush=True)
        signalled=False;signal_time=None
        while proc.poll() is None:
            current=lab_pids(proc.pid)
            for p in current:
                try:env=Path(f"/proc/{p['pid']}/environ").read_bytes().split(b'\0')
                except FileNotFoundError:continue
                p['omp']=next((x.decode().split('=',1)[1] for x in env if x.startswith(b'OMP_NUM_THREADS=')),None)
                if p not in seen:seen.append(p)
                if p['display']!=':0' or p['omp']!='4':issues.append('Environment verification failed')
            with (out/'run.log').open('rb') as f:
                f.seek(position);data=f.read();position=f.tell()
            text=data.decode(errors='replace')
            for line in text.splitlines():
                if solver_problem(line):issues.append(line[-3000:])
                if 'Newton Iteration Exits' in line:
                    newton+=1
                    if newton==21:issues.append('repeated Newton max-iteration exits (>20)')
            if issues and not signalled:
                json_write(out/'stop_reasons.json',issues);stop_owned(seen,out,'diagnostic solver/grasp/environment alarm')
                signalled=True;signal_time=time.time()
            if signalled and time.time()-signal_time>20:
                # Only the exact owned executable/output pair; never broad process matching.
                for p in seen:
                    try:
                        a=Path(f"/proc/{p['pid']}/cmdline").read_bytes().split(b'\0')
                        if len(a)>1 and a[1].endswith(b'/hdmi_lab.py') and str(out).encode() in a:
                            os.kill(p['pid'],signal.SIGKILL)
                            with (out/'owned_stop.json').open('a') as f:f.write('\n'+json.dumps(dict(pid=p['pid'],signal='SIGKILL',reason='Owned diagnostic did not exit after SIGTERM')))
                    except (FileNotFoundError,ProcessLookupError):pass
                signal_time=time.time()
            if time.time()-last>=45:
                print(json.dumps(dict(progress=name,d_hat_mm=dhat,elapsed_s=round(time.time()-start),log_bytes=(out/'run.log').stat().st_size,verified=seen,alarm=bool(issues))),flush=True);last=time.time()
            time.sleep(1)
        rc=proc.wait()
    while lab_pids(proc.pid):time.sleep(1)
    log=(out/'run.log').read_text(errors='replace')
    for line in log.splitlines():
        if solver_problem(line) and line[-3000:] not in issues:issues.append(line[-3000:])
    result=dict(condition=name,d_hat_mm=dhat,directory=str(out),command=cmd,returncode=rc,
        start_epoch=start,end_epoch=time.time(),runtime_s=time.time()-start,verified=seen,issues=issues,
        warnings=[x[-2000:] for x in log.splitlines() if re.search(r'\bwarn(?:ing)?\b',x,re.I)])
    result['newton_maxiter_count']=sum('Newton Iteration Exits' in x for x in log.splitlines())
    if result['newton_maxiter_count']>20:issues.append(f"repeated Newton max-iteration exits: {result['newton_maxiter_count']}")
    result['summary']=summarize(out,name,dhat,result['runtime_s'])
    result['clean']=bool(rc==0 and seen and not issues and result['summary'].get('episode_available') and
        not result['summary'].get('gross_grasp_alarm') and (out/'diagnostic_grasp.jsonl').exists())
    json_write(out/'launch.json',result)
    print(json.dumps(dict(finished=name,d_hat_mm=dhat,returncode=rc,runtime_s=result['runtime_s'],clean=result['clean'])),flush=True)
    return result

def run():
    planned=[('o0.5_d90_t0',.2),('o1_d0_t0',.2)]
    results=[]
    for name,dhat in planned:
        r=run_one(name,dhat);results.append(r)
        json_write(OUT/'queue_results.json',results)
        if not r['clean']:
            print('STOP: diagnostic did not run cleanly; no further simulations.',flush=True);return
    if all(r['runtime_s']<1200 for r in results):
        results.append(run_one('o0.5_d90_t0',.1));json_write(OUT/'queue_results.json',results)
    else:print('Skipping 0.1 mm: a 0.2 mm run took >=20 minutes.',flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--run',action='store_true');x=a.parse_args()
    if x.run:run()
