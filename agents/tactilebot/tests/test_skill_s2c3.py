from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'hdmi_gates'))
import numpy as np
from skill_probe_release import Release
from skill_s3_guard import live_collectors,error_ending


def test_release_starts_at_current_force_and_has_no_velocity_jump():
    r=Release(1.7);first=r.command(1.7)
    assert first['v_into_mm_s']==0 and first['target_n']==1.7
    last=0.
    for _ in range(120):
        cmd=r.command(1.7)
        assert abs(cmd['v_into_mm_s']-last)<=2*r.dt+1e-10
        assert abs(cmd['v_into_mm_s'])<=.5
        last=cmd['v_into_mm_s']
    assert abs(cmd['target_n']-.3)<1e-10 and not cmd['done']


def test_release_requires_sensor_clear_and_extra_travel():
    r=Release(.3)
    for _ in range(120):assert not r.command(.3,False)['done']
    start=r.lift_mm
    for _ in range(120):
        cmd=r.command(.3,True)
        if cmd['done']:break
    assert cmd['done']and r.lift_mm-start>=.25
    assert r.clear_held>=.15 and r.lift_mm-r.clear_at>=.25


def test_release_does_not_treat_low_force_as_t4_clear():
    r=Release(1.)
    for _ in range(300):cmd=r.command(.1,False)
    assert not cmd['done']


def test_guard_matches_exact_collector_not_own_or_sim_command(tmp_path):
    root=Path('/data/own');proc=tmp_path/'proc';proc.mkdir()
    for pid,args in enumerate([
        ['python','/code/skill_s3_gate.py','run','--output-root',str(root/'data')],
        ['python','/code/skill_s3_guard.py','--workspace',str(root)],
        ['python','/code/skill_s3_gate.py','run','--output-root','/data/foreign/data'],
        ['python','/code/hdmi_lab.py','--text','skill_s3_gate.py']
    ],1):
        p=proc/str(pid);p.mkdir();(p/'cmdline').write_bytes(('\0'.join(args)+'\0').encode())
    assert live_collectors(root,proc)==[1]
    log=tmp_path/'run.log';log.write_text('Traceback:\nRuntimeError: engine init failed\n')
    assert error_ending(log)
    log.write_text('RuntimeError: old\ncompleted\n');assert not error_ending(log)


def test_guard_restart_cap_and_error_ending(monkeypatch,tmp_path):
    import hashlib,json
    import skill_s3_guard as G
    bundle=tmp_path/'bundle.joblib';bundle.write_bytes(b'fixed')
    started=[]
    class Child:
        pid=12345
        def poll(self):return 1
    def spawn(cmd,**kw):
        started.append(cmd);kw['stdout'].write('RuntimeError: engine init failed\n');kw['stdout'].flush()
        return Child()
    monkeypatch.setattr(G,'live_collectors',lambda w:[])
    monkeypatch.setattr(G.time,'sleep',lambda seconds:None)
    monkeypatch.setattr(G.subprocess,'Popen',spawn)
    monkeypatch.setattr(sys,'argv',['guard','--workspace',str(tmp_path),'--gpu','GPU-test','--bundle',str(bundle),
        '--sha256',hashlib.sha256(bundle.read_bytes()).hexdigest(),'--max-restarts','2'])
    G.main();state=json.loads((tmp_path/'guard_state.json').read_text())
    assert len(started)==3 and state['restarts']==2 and state['status']=='restart_limit'
    assert all(cmd[-4:]==['--targets','T3,T4','--truth-targets','T1']for cmd in started)


def test_guard_does_not_restart_nonerror_exit(monkeypatch,tmp_path):
    import hashlib,json
    import skill_s3_guard as G
    bundle=tmp_path/'bundle.joblib';bundle.write_bytes(b'fixed')
    started=[]
    class Child:
        pid=12345
        def poll(self):return 7
    def spawn(cmd,**kw):
        started.append(cmd);kw['stdout'].write('normal terminal\n');kw['stdout'].flush();return Child()
    monkeypatch.setattr(G,'live_collectors',lambda w:[])
    monkeypatch.setattr(G.time,'sleep',lambda seconds:None)
    monkeypatch.setattr(G.subprocess,'Popen',spawn)
    monkeypatch.setattr(sys,'argv',['guard','--workspace',str(tmp_path),'--gpu','GPU-test','--bundle',str(bundle),
        '--sha256',hashlib.sha256(bundle.read_bytes()).hexdigest()])
    G.main();state=json.loads((tmp_path/'guard_state.json').read_text())
    assert len(started)==1 and state['status']=='stopped_without_error_ending'
