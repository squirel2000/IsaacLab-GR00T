"""Detached 120 s S3 shard guard. Match exact argv; never signal any process."""
import argparse,fcntl,hashlib,json,os,subprocess,time
from pathlib import Path


def live_collectors(root,proc=Path('/proc')):
    found=[]
    for entry in proc.iterdir():
        if not entry.name.isdigit():continue
        try:args=(entry/'cmdline').read_bytes().decode().rstrip('\0').split('\0')
        except (OSError,UnicodeError):continue
        if not any(Path(a).name=='skill_s3_gate.py'for a in args[:3])or 'run'not in args:continue
        if '--output-root'in args and args[args.index('--output-root')+1]==str(root/'data'):found.append(int(entry.name))
    return found


def error_ending(log):
    lines=log.read_text(errors='replace').strip().splitlines()if log.exists()else[]
    tail=lines[-1].lower()if lines else''
    return any(word in tail for word in ('error','exception','failed','timed out','traceback'))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',type=Path,required=True)
    p.add_argument('--gpu',required=True);p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--sha256',required=True);p.add_argument('--interval-s',type=float,default=120)
    p.add_argument('--max-restarts',type=int,default=8);a=p.parse_args();w=a.workspace.resolve()
    lock=(w/'guard.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    log=w/'shard.log';state=w/'guard_state.json';restarts=0;child=None;initial=True
    def save(status,**extra):
        state.write_text(json.dumps(dict(status=status,restarts=restarts,guard_pid=os.getpid(),updated_epoch=time.time(),**extra),indent=2))
    while True:
        existing=live_collectors(w)
        rc=child.poll()if child is not None else None
        if existing:save('running',collector_pids=existing)
        elif child is not None and rc==0:
            save('completed',returncode=0);return
        elif initial or error_ending(log):
            if not initial and restarts>=a.max_restarts:save('restart_limit',returncode=rc);return
            if hashlib.sha256(a.bundle.read_bytes()).hexdigest()!=a.sha256:save('bundle_changed');return
            if not initial:restarts+=1
            # Preserve each prior log; no restart over an alive collector.
            if log.exists():log.rename(w/f'shard_attempt_{restarts-1}.log')
            cmd=['bash',str(w/'agents/tactilebot/hdmi_gates/skill_s3_h100.sh'),a.gpu,'0','1',str(w),str(a.bundle),
                 '--targets','T3,T4','--truth-targets','T1']
            with log.open('x')as out:child=subprocess.Popen(cmd,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
            (w/'shard.pid').write_text(str(child.pid)+'\n');initial=False
            save('launched',collector_pid=child.pid,command=cmd)
        else:save('stopped_without_error_ending',returncode=rc);return
        time.sleep(a.interval_s)


if __name__=='__main__':main()
