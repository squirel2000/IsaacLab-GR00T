"""One detached, serialized 4090 audit. Parent returns after launch bookkeeping, never joins a sim.

--prepare freezes agents sources; --detach returns the supervisor PID immediately; verification runs detached.
The detached supervisor alone waits for resource admission and its own sequential children.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'var/hdmi_gates/skill/s4'
TAG='s4_1'
SPEC='40,20,10,5'
WORK=ROOT/'work'
PYTHON=Path('/home/asus/miniforge3/envs/UniVTAC-isaac51/bin/python')


def write(path, value):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.replace(path)


def prepare():
    ROOT.mkdir(parents=True,exist_ok=True)
    destination=WORK/'agents/tactilebot/hdmi_gates'
    destination.mkdir(parents=True,exist_ok=True)
    hashes={}
    for source in (BASE/'hdmi_gates').glob('*.py'):
        shutil.copy2(source,destination/source.name)
        hashes[source.name]=hashlib.sha256(source.read_bytes()).hexdigest()
    engines=WORK/'engines'
    if not engines.exists():engines.symlink_to(BASE.parents[1]/'engines',target_is_directory=True)
    manifest=json.loads((BASE/'var/hdmi_gates/skill/s3_mixed/manifest.json').read_text())
    rows=manifest['episodes'][:10]
    if TAG == 's4_1b':
        # Retain exact seeds/setup from the failed audit, not a potentially changed source.
        rows=json.loads((ROOT/'s4_1_manifest.json').read_text())['episodes']
    assert [r['episode_id'].split('_')[0] for r in rows]==[f'g{i:03d}' for i in range(10)]
    write(ROOT/f'{TAG}_manifest.json',dict(source='s3_mixed/manifest.json',episodes=rows,source_sha256=hashes))


def admission():
    gpu=subprocess.check_output(['nvidia-smi','--query-gpu=index,name,memory.free','--format=csv,noheader,nounits'],text=True).strip()
    lines=gpu.splitlines()
    assert len(lines)==1 and '4090' in lines[0],gpu
    free=int(lines[0].split(',')[-1].strip())
    apps=subprocess.check_output(['nvidia-smi','--query-compute-apps=pid,process_name,used_memory','--format=csv,noheader,nounits'],text=True).strip()
    processes=[]
    for line in apps.splitlines():
        pid=int(line.split(',')[0]);path=Path(f'/proc/{pid}')
        try:
            command=(path/'cmdline').read_bytes().replace(b'\0',b' ').decode()
            uid=path.stat().st_uid
        except FileNotFoundError:continue
        processes.append(dict(pid=pid,uid=uid,command=command,nvidia_row=line))
    hdmi=sum('hdmi_lab.py' in p['command'] for p in processes)
    return dict(gpu=gpu,free_mib=free,other_hdmi_sims=hdmi,compute_processes=processes,admitted=free>=12288 and hdmi<=1)


def verify_environment(child, cmd, timeout=10., read=None, clock=time.monotonic, sleep=time.sleep):
    """Wait for exec, then require matching command and DISPLAY/OMP from /proc."""
    if read is None:
        read=lambda name: (Path(f'/proc/{child.pid}')/name).read_bytes()
    deadline=clock()+timeout
    while True:
        try:
            argv=[v.decode() for v in read('cmdline').split(b'\0') if v]
            raw=read('environ').split(b'\0')
            actual={k.decode():v.decode() for k,v in (entry.split(b'=',1) for entry in raw if b'=' in entry)
                    if k in [b'DISPLAY',b'OMP_NUM_THREADS']}
            if argv == cmd and actual == {'DISPLAY':':0','OMP_NUM_THREADS':'4'}:
                return actual
        except (FileNotFoundError, ProcessLookupError):
            pass
        if child.poll() is not None or clock() >= deadline:
            raise RuntimeError(f'owned child {child.pid} exec/DISPLAY/OMP verification failed')
        sleep(.1)


def output_errors(returncode, out, spec):
    """Exit zero alone is insufficient: require every pose and both RGB-D cameras."""
    from skill_vis_audit import audit_poses
    out=Path(out);errors=[]
    if returncode != 0:errors.append(f'returncode={returncode}')
    try:
        audit=json.loads((out/'visibility_audit.json').read_text())
        rows=audit['heights']
        expected=audit_poses(spec)
        if [r['pose'] for r in rows] != expected:errors.append('pose set incomplete or mismatched')
        for pose in expected:
            directory=out/pose['name']
            visibility=json.loads((directory/'visibility.json').read_text())
            for camera in ('head','wrist'):
                metrics=visibility['cameras'][camera]
                for key in ('visible_frac','px_per_mm_min','plug_tip_contour'):
                    if key not in metrics:errors.append(f'{pose["name"]}/{camera}: missing {key}')
                for suffix in ('rgb.png','rgbd.npz','calibration.json'):
                    path=directory/f'{camera}_{suffix}'
                    if not path.is_file() or path.stat().st_size == 0:errors.append(f'missing/empty {path.name}')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f'missing/invalid audit outputs: {exc}')
    return errors


def command(row, out):
    cmd=[str(PYTHON),'-u',str(WORK/'agents/tactilebot/hdmi_gates/hdmi_lab.py'),'g2b','--skill',
        '--skill-vis-audit',SPEC,'--grasp-depth-mm','.05','--g2c-stop-n','40','--g2c-cap-n','45',
        '--eps-velocity','.001','--arm-stiffness','1.25e6','--arm-damping','2500','--g2b-dirs','1',
        '--g2b-speed-mm-s','1','--g2b-skip-rock','--g2b-tactile-every','2','--skill-oracle','face',
        '--skill-insert-mode','compliant','--seeds',str(row['seed']),'--grasp-rot-deg',str(row['grasp_rot_deg']),
        '--g2c-squeeze-n',str(row['squeeze_n']),'--out',str(out)]
    for flag,key in [('offset-mm','offset_mm'),('offset-dir-deg','offset_dir_deg'),('tilt-deg','tilt_deg'),('tilt-dir-deg','tilt_dir_deg')]:
        cmd+=['--skill-start-'+flag,str(row[key])]
    return cmd


def run(notify):
    lock=open(ROOT/f'{TAG}.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    manifest=json.loads((ROOT/f'{TAG}_manifest.json').read_text());records=[]
    env=os.environ.copy();env.update(DISPLAY=':0',OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='4',
        XAUTHORITY='/run/user/1000/gdm/Xauthority',XDG_RUNTIME_DIR='/run/user/1000',XDG_SESSION_TYPE='x11',
        OMNI_KIT_ACCEPT_EULA='YES',ACCEPT_EULA='Y',PRIVACY_CONSENT='Y')
    site=BASE/'var/hdmi_gates/skill/s3_readouts_env/lib/python3.11/site-packages'
    env['PYTHONPATH']=str(site)+(os.pathsep+env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    failed=False
    try:
        for row in manifest['episodes']:
            out=ROOT/f'{TAG}_data'/row['episode_id'];out.mkdir(parents=True,exist_ok=True)
            # Resume: a seed whose outputs already validate is not re-simulated.
            if (out/'launch.json').exists() and not output_errors(0,out,SPEC):
                record=json.loads((out/'launch.json').read_text());record.update(resumed=True,audit_complete=True,output_errors=[])
                data=json.loads((out/'visibility_audit.json').read_text())
                record['measurements']=[dict(height_mm=h['requested_height_mm'],pose=h['pose'],camera=name,
                    visible_frac=c['visible_frac'],px_per_mm_min=c['px_per_mm_min'],passes=c['visibility_gate'],
                    plug_tip_contour=c['plug_tip_contour'])
                    for h in data['heights'] for name,c in h['cameras'].items()]
                records.append(record);continue
            check=admission()
            while not check['admitted']:
                queued=dict(state='queued_for_4090',supervisor_pid=os.getpid(),preflight=check)
                write(ROOT/f'{TAG}_queue.json',queued);notify(queued)
                time.sleep(60)
                check=admission()
            cmd=command(row,out)
            with open(out/'run.log','wb') as log:
                child=subprocess.Popen(cmd,cwd=BASE,env=env,stdout=log,stderr=subprocess.STDOUT)
                try:
                    actual=verify_environment(child, cmd)
                except BaseException:
                    child.terminate();child.wait()
                    raise
                record=dict(episode_id=row['episode_id'],seed=row['seed'],pid=child.pid,supervisor_pid=os.getpid(),
                    command=cmd,environment_from_proc=actual,proc_environ=f'/proc/{child.pid}/environ',preflight=check,started_unix=time.time())
                write(out/'launch.json',record)
                if actual!={'DISPLAY':':0','OMP_NUM_THREADS':'4'}:
                    child.terminate();child.wait();raise RuntimeError('owned child DISPLAY/OMP verification failed')
                notify(dict(state='launched',**record))
                code=child.wait()  # Only this detached supervisor waits; required to serialize the 10 seeds.
            record.update(returncode=code,finished_unix=time.time())
            audit=out/'visibility_audit.json'
            errors=output_errors(code,out,SPEC)
            record['audit_complete']=not errors
            record['output_errors']=errors
            failed |= bool(errors)
            if not errors:
                data=json.loads(audit.read_text())
                record['measurements']=[dict(height_mm=h['requested_height_mm'],pose=h['pose'],camera=name,
                    visible_frac=c['visible_frac'],px_per_mm_min=c['px_per_mm_min'],passes=c['visibility_gate'],
                    plug_tip_contour=c['plug_tip_contour'])
                    for h in data['heights'] for name,c in h['cameras'].items()]
            records.append(record);write(ROOT/f'{TAG}_batch.json',dict(records=records,complete=False))
            # The first seed is the smoke; fail closed before launching any further seed.
            if errors:
                raise RuntimeError(f"{row['episode_id']} failed output validation: {errors}")
        measurements=[m for r in records for m in r.get('measurements',[])]
        any_pass=any(m['passes'] for m in measurements)
        decision=('Existing camera has at least one passing pose; inspect per-seed coverage before S4-2.' if any_pass else
            'No measured pose meets >=50% visible and >=5 px/mm. Camera placement requires a user decision; no camera moved.')
        write(ROOT/f'{TAG}_batch.json',dict(records=records,complete=True,failed=failed,decision=decision,
            expected_seeds=10,noise_model='measurement only, noise-free; S4-2 must evaluate realistic noise'))
    except BaseException:
        failed=True
        write(ROOT/f'{TAG}_error.json',dict(error=traceback.format_exc(),records=records))
        write(ROOT/f'{TAG}_batch.json',dict(records=records,complete=True,failed=True,expected_seeds=10))
        notify(dict(state='launcher_error',error=traceback.format_exc(),supervisor_pid=os.getpid()))
        raise
    finally:
        if failed:(ROOT/f'FAILED_{TAG}').touch()
        if not failed or TAG == 's4_1':(ROOT/f'DONE_{TAG}').touch()


def detach():
    assert not (ROOT/f'DONE_{TAG}').exists(),'refusing to overwrite a completed audit'
    assert not (ROOT/f'FAILED_{TAG}').exists(),'refusing to overwrite a failed audit'
    read_fd,write_fd=os.pipe();pid=os.fork()
    if pid:
        os.close(write_fd)
        with os.fdopen(read_fd) as pipe:
            # Startup bookkeeping only; child notifies before its first simulation wait.
            message=pipe.readline()
        print(message.strip() or json.dumps(dict(state='supervisor_start_failed',supervisor_pid=pid)),flush=True)
        return
    os.close(read_fd);os.setsid()
    log=os.open(ROOT/f'{TAG}_supervisor.log',os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o644)
    os.dup2(log,1);os.dup2(log,2);os.close(log)
    sent=False
    def notify(value):
        nonlocal sent
        if not sent:
            write(ROOT/f'{TAG}_launch.json',value)
            os.write(write_fd,(json.dumps(value)+'\n').encode());os.close(write_fd);sent=True
    try:
        notify(dict(state='detached_pending_admission',supervisor_pid=os.getpid(),spec=SPEC))
        run(notify)
    except BaseException:traceback.print_exc()
    finally:
        if not sent:os.close(write_fd)
        os._exit(0)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--detach',action='store_true')
    parser.add_argument('--combined',action='store_true')
    args=parser.parse_args()
    if args.combined:
        TAG='s4_1b';SPEC='40,20,10,5,side';WORK=ROOT/'work_s4_1b'
    if args.prepare:
        if args.combined:
            old=ROOT/'s4_1_data';archive=ROOT/'s4_1_data.failed_r1'
            if old.exists():
                if not (ROOT/'FAILED_s4_1').exists():
                    raise RuntimeError('archive requires FAILED_s4_1')
                if archive.exists():raise RuntimeError('refusing to overwrite failed archive')
                old.rename(archive)
        if (ROOT/f'{TAG}_data').exists():raise RuntimeError('refusing to overwrite audit data')
        prepare();print('S4 visibility source/manifest frozen')
    elif args.detach:detach()
    else:parser.error('choose --prepare or --detach')
