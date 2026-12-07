"""Serialized S1(b) launches, infrastructure retry and inspectable smoke gate. No signals.

OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_run.py smoke
The grid command refuses to start until the latest smoke report passes.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import numpy as np
if __package__:
    from . import skill_verify as SV
else:
    import skill_verify as SV

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'var/hdmi_gates/skill'
COMMON=['hdmi_gates/run_lab.sh','g2b','--skill','--grasp-depth-mm','0.05','--g2c-stop-n','40',
        '--g2c-cap-n','45','--seeds','1','--grasp-rot-deg','0','--g2c-squeeze-n','40',
        '--eps-velocity','1e-3','--arm-stiffness','1.25e6','--arm-damping','2500',
        '--g2b-dirs','1','--g2b-speed-mm-s','1','--g2b-skip-rock','--g2b-tactile-every','2']


def conditions():
    return [(f'o{o:g}_d{d}_t0',o,d,0.,0.) for o in [.5,1.,1.5] for d in [0,90,180,270]] + [
        (f'o0_t1_d{d}',0.,0.,1.,d) for d in [0,90,180,270]] + [
        ('o1_d45_t1_d225',1.,45.,1.,225.),('o1_d135_t1_d315',1.,135.,1.,315.)]


def stress_conditions():
    """Additional vision-entry conditions; the historical F2 table stays fixed."""
    return [(f'o2_d{d}_t0', 2., d, 0., 0.) for d in (0, 90, 180, 270)] + [
        (f'o0_t1.5_d{d}', 0., 0., 1.5, d) for d in (0, 180, 90, 270)] + [
        ('o2_d45_t1.5_d225', 2., 45., 1.5, 225.)]


def write(path, obj):
    path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')


def episode(directory):
    files=list(directory.glob('g2b_*.npy')) or list(directory.glob('skill_recording_*.npy'))
    for p in files:
        e=np.load(p,allow_pickle=True)
        if len(e):return e[0]
    return None


def ps_snapshot():
    commands=['ps -ef | grep -E "[h]dmi_lab|[f]h_sim g2b"', 'ps -ef | grep -E "[h]dmi_lab|[r]un_lab|[f]h_sim g2b"']
    return [{'command':c, 'stdout':subprocess.run(c,shell=True,text=True,capture_output=True).stdout} for c in commands]


def concurrent_ok(snap):
    """Opt-in (HDMI_MAX_CONCURRENT>1): start alongside other sims if below the cap and GPU has room."""
    cap=int(os.environ.get('HDMI_MAX_CONCURRENT','1'))
    if cap<=1:return False
    running=[l for l in snap[0]['stdout'].splitlines() if ('hdmi_lab.py' in l or 'hdmi_gates.fh_sim g2b' in l) and 'conda' not in l]
    if len(running)>=cap:return False
    try:
        free=int(subprocess.run(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],
                                text=True,capture_output=True).stdout.split()[0])
    except Exception:return False
    return free>=int(os.environ.get('HDMI_MIN_FREE_MIB','12000'))


def lab_pids(parent):
    found=[]
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():continue
        try:
            tokens=(path/'cmdline').read_bytes().split(b'\0')
            legacy = len(tokens) > 1 and tokens[1].endswith(b'/hdmi_lab.py')
            neutral = any(tokens[i:i + 2] == [b'-m', b'hdmi_gates.fh_sim']
                          for i in range(1, min(4, len(tokens)))) and Path(os.fsdecode(tokens[0])).name.startswith('python')
            if not (legacy or neutral):continue
            ancestor=int(path.name)
            for _ in range(12):
                if ancestor==parent:break
                ancestor=int(next(x.split()[1] for x in Path(f'/proc/{ancestor}/status').read_text().splitlines() if x.startswith('PPid:')))
                if ancestor<=1:break
            if ancestor!=parent:continue
            display=next((x.decode().split('=',1)[1] for x in (path/'environ').read_bytes().split(b'\0') if x.startswith(b'DISPLAY=')),None)
            found.append(dict(pid=int(path.name),display=display))
        except (FileNotFoundError,ProcessLookupError,PermissionError):continue
    return found


def infrastructure_failures(directory, rc):
    """Engine exceptions can be recorded even when the launcher exits zero."""
    failures = ['SIGTERM rc=143'] if rc == 143 else []
    path = directory / 'results.json'
    if path.exists():
        try:
            results = json.loads(path.read_text())
        except (OSError, ValueError) as error:
            failures.append(f'unreadable results.json: {error}')
        else:
            entries = results if isinstance(results, list) else [results]
            for i, entry in enumerate(entries):
                if isinstance(entry, dict) and 'error' in entry:
                    failures.append(f'results.json entry {i} error: {entry["error"]}')
    return failures


def run_condition(directory, oracle, condition, video=0, extra_args=(), start_attempt=1, *,
                  progress_every=30, seed=None, owned_agent_episode=False):
    if start_attempt not in (1,2):raise ValueError('start_attempt must be 1 or 2')
    directory.mkdir(parents=True,exist_ok=True)
    name,offset,od,tilt,td=condition
    stop_attempt = start_attempt + 1 if owned_agent_episode else 3
    for attempt in range(start_attempt, stop_attempt):
        out=directory/f'attempt{attempt}'
        if out.exists():raise FileExistsError(f'Preserve existing attempt: {out}')
        out.mkdir()
        preflights=[]
        while True:
            snap=ps_snapshot();preflights.append(dict(time=time.time(),checks=snap))
            write(out/'preflight.json',preflights)
            if not snap[1]['stdout'].strip():break
            if concurrent_ok(snap):break
            print(json.dumps({'waiting_for_hdmi':name,'time':time.time()}),flush=True)
            time.sleep(10)
        launch_command = COMMON
        env = dict(os.environ, OMP_NUM_THREADS='4')
        if owned_agent_episode:
            # Match the desktop settings of the default launch path.
            env.update(OMNI_KIT_ACCEPT_EULA='YES', ACCEPT_EULA='Y', PRIVACY_CONSENT='Y', DISPLAY=':0',
                       XAUTHORITY='/run/user/1000/gdm/Xauthority', XDG_RUNTIME_DIR='/run/user/1000',
                       XDG_SESSION_TYPE='x11')
            launch_command = ['conda', 'run', '--no-capture-output', '-n', 'UniVTAC-isaac51',
                              'python', '-m', 'hdmi_gates.fh_sim', *COMMON[1:]]
        cmd=launch_command+['--skill-oracle',oracle,'--skill-start-offset-mm',str(offset),
            '--skill-start-offset-dir-deg',str(od),'--skill-start-tilt-deg',str(tilt),
            '--skill-start-tilt-dir-deg',str(td),'--out',str(out)]
        if seed is not None:cmd+=['--seeds', str(seed)]
        if video:cmd+=['--video-every',str(video)]
        cmd+=list(extra_args)
        snapshot=out/'source'
        snapshot.mkdir()
        for source_name in ['hdmi_lab.py','skill_policy.py','skill_verify.py']:
            shutil.copy2(BASE/'hdmi_gates'/source_name,snapshot/source_name)
        t=time.time();verified=[];last_print=t
        with (out/'run.log').open('w') as log:
            proc=subprocess.Popen(cmd,cwd=BASE,env=env,stdout=log,stderr=subprocess.STDOUT)
            print(json.dumps({'launch':name,'oracle':oracle,'attempt':attempt,'launcher_pid':proc.pid,'command':cmd}),flush=True)
            while proc.poll() is None:
                if not verified:
                    verified=lab_pids(proc.pid)
                    if verified:
                        if any(p['display']!=':0' for p in verified):raise RuntimeError('DISPLAY verification failed')
                        print(json.dumps({'verified':verified,'log_bytes':(out/'run.log').stat().st_size}),flush=True)
                if time.time()-last_print>=progress_every:
                    with (out/'run.log').open('rb') as f:
                        f.seek(max(0,(out/'run.log').stat().st_size-4096));tail=f.read().decode(errors='replace')
                    steps=re.findall(r'Step\s+(\d+).*?Running\s+([\d.]+)s',tail)
                    print(json.dumps({'progress':name,'elapsed_s':round(time.time()-t,1),'last_step':steps[-1] if steps else None,'checkpoint':bool(list(out.glob('skill_recording_*.npy')))}),flush=True)
                    last_print=time.time()
                time.sleep(1)
            rc=proc.wait()
        if rc<0:rc=128-rc
        result=dict(condition=condition,oracle=oracle,attempt=attempt,returncode=rc,
            start_utc=datetime.fromtimestamp(t,timezone.utc).isoformat(),start_epoch=t,end_epoch=time.time(),
            runtime_s=time.time()-t,command=cmd,verified=verified,log_bytes=(out/'run.log').stat().st_size)
        failures = infrastructure_failures(out, rc)
        if failures:
            result.update(infrastructure_failure=True, infrastructure_failure_reasons=failures)
        if not verified:result['verification_failed']=True
        write(out/'launch.json',result)
        print(json.dumps({'finished':name,'oracle':oracle,'rc':rc,'runtime_s':result['runtime_s']}),flush=True)
        # Wait for the actual child to exit even if its conda parent returned early.
        while lab_pids(proc.pid):time.sleep(1)
        if failures and attempt + 1 < stop_attempt:
            print('Infrastructure failure: rerunning this condition once; failed attempt preserved.',flush=True)
            continue
        write(directory/'selected_attempt.json',dict(directory=str(out),**result))
        return out


def inspect_smoke(directory):
    e=episode(directory)
    if e is None:
        setups=list(directory.glob('skill_setup_*.json'))
        report=dict(passed=False,episode_available=False,setup=json.loads(setups[0].read_text()) if setups else None,
                    reason='setup_failed or no complete episode; inspect run.log and launch.json')
    else:
        edges=[c for c in e['corrections'] if c['kind']=='edge']
        lowload=SV.correction_lowload_metrics(e['trace'],e['corrections'])
        for c,m in zip(e['corrections'],lowload):c.update(m)
        metrics=[m['inhand_lowload_change_deg'] for m in lowload]
        checks=dict(setup=e['start']['valid'],edge_correction_present=bool(edges),
            lift_clear=bool(edges) and all(c.get('lift_clear',False) for c in edges),
            edge_acceptance=bool(edges) and all(c.get('edge_accepted',False) for c in edges),
            correction_inhand_lt_02=all(m['inhand_lowload_accepted'] for m in lowload),
            threshold=e['verdict']['seated_new'],seating_confirmed=e['seated_confirmed'],
            safe_outcome=e['outcome']=='seated',unloaded=e.get('unloaded',False),
            confirmation_travel=e.get('extra_commanded_travel_mm',float('inf'))<=1.001,
            hold_03=abs(e.get('confirmation_hold_duration_s',0)-.3)<1e-8)
        report=dict(passed=all(checks.values()),checks=checks,episode_available=True,
            start=e['start'],corrections=e['corrections'],outcome=e['outcome'],
            seating={k:v for k,v in e.items() if k not in ('trace','corrections','grip','start')},
            peak_axial_mm=max(abs(r['truth_inhand_offset_mm'][2]-e['trace'][0]['truth_inhand_offset_mm'][2]) for r in e['trace'][:e['terminal_trace_rows']]),
            max_correction_inhand_deg=max((x for x in metrics if x is not None),default=0),
            inhand_acceptance_method='Successive low-load reference poses; whole_loaded_to_unloaded_deg is informational only')
    write(directory.parent/'smoke_report.json',report)
    print(json.dumps({'smoke_passed':report['passed'],'checks':report.get('checks'),'report':str(directory.parent/'smoke_report.json')},indent=2),flush=True)
    return report


def publish(source,dest):
    dest.mkdir(parents=True,exist_ok=True)
    for pattern in ['g2b_*.npy','results.json','skill_setup_*.json']:
        for p in source.glob(pattern):shutil.copy2(p,dest/p.name)
    if not list(dest.glob('g2b_*.npy')):
        for p in source.glob('skill_recording_*.npy'):shutil.copy2(p,dest/'g2b_checkpoint.npy')
    write(dest/'source.json',dict(directory=str(source)))


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('stage',choices=['smoke','inspect','grid','video','withdraw','withdraw-tiltfix']);ap.add_argument('--smoke-try',type=int,choices=[1,2],default=1);ap.add_argument('--directory',type=Path);a=ap.parse_args()
    os.chdir(BASE)
    if a.stage=='inspect':inspect_smoke(a.directory);return
    if a.stage=='smoke':
        directory=ROOT/f's1b_smoke/try{a.smoke_try}'
        source=run_condition(directory,'face',('o1_d0_t0',1.,0.,0.,0.))
        inspect_smoke(source);return
    reports=sorted((ROOT/'s1b_smoke').glob('try*/smoke_report.json'))
    if not reports or not json.loads(reports[-1].read_text())['passed']:
        raise RuntimeError('Smoke has not passed: STOP; grid/video launches refused')
    if a.stage=='withdraw-tiltfix':
        names={'o0_t1_d90','o0_t1_d180','o0_t1_d270','o1_d45_t1_d225','o1_d135_t1_d315'}
        for cond in conditions():
            if cond[0] not in names:continue
            dest=ROOT/'grid_s1b_withdraw_tiltfix'/cond[0]
            if (dest/'source.json').exists():continue
            source=run_condition(ROOT/'s1b_runs/s1b_withdraw_tiltfix'/cond[0],'face',cond,extra_args=['--skill-withdraw-residual'])
            publish(source,dest)
    elif a.stage=='withdraw':
        for cond in conditions():
            dest=ROOT/'grid_s1b_withdraw'/cond[0]
            if (dest/'source.json').exists():continue
            source=run_condition(ROOT/'s1b_runs/s1b_withdraw'/cond[0],'face',cond,extra_args=['--skill-withdraw-residual'])
            publish(source,dest)
    elif a.stage=='grid':
        for oracle,stage in [('face','s1b'),('none','s1b_s0')]:
            for cond in conditions():
                dest=ROOT/f'grid_{stage}'/cond[0]
                if (dest/'source.json').exists():continue
                source=run_condition(ROOT/f's1b_runs/{stage}'/cond[0],oracle,cond)
                publish(source,dest)
    else:
        run_condition(ROOT/'video_s1b_face','face',('o1_d0_t0',1.,0.,0.,0.),video=2)

if __name__=='__main__':main()
