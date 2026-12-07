"""Fresh paired truth/readout S3 gate. No launches without explicit `run`.

Each shard owns complete pairs. Infrastructure skips remain missing pairs and
never silently shrink the 40-seed gate. Simulator failures are completed results.
"""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import numpy as np
from scipy.stats import binomtest
import skill_s2_collect as C
from skill_s1b_run import BASE,episode

ROOT=BASE/'var/hdmi_gates/skill/s3_gate'
MASTER_SEED=330026


def manifest(s2,master_seed=MASTER_SEED):
    excluded={int(e['seed']) for e in s2['episodes']}
    rng=np.random.default_rng(master_seed);records=[]
    while len(records)<40:
        seed=int(rng.integers(0,2**31-1))
        if seed in excluded:continue
        excluded.add(seed);r=np.random.default_rng(seed)
        records.append(dict(episode_id=f'g{len(records):03d}_s{seed}',seed=seed,split='gate',
            offset_mm=float(r.uniform(0,2)),offset_dir_deg=float(r.uniform(0,360)),
            tilt_deg=float(r.uniform(0,1.2)),tilt_dir_deg=float(r.uniform(0,360)),
            squeeze_n=int(r.choice([30,40,60])),grasp_rot_deg=float(r.uniform(-5,5))))
    return dict(schema='s3-gate-v1',master_seed=master_seed,episodes=records,
        s2_seeds_sha256=hashlib.sha256(json.dumps(sorted(int(e['seed']) for e in s2['episodes'])).encode()).hexdigest())


def load_manifest(path,s2_path):
    s2=json.loads(Path(s2_path).read_text());path=Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x')as f:json.dump(manifest(s2),f,indent=2)
    data=json.loads(path.read_text());rows=data['episodes']
    if data!=manifest(s2,data['master_seed']):raise ValueError('gate manifest differs from deterministic specification')
    if len(rows)!=40 or len({r['seed'] for r in rows})!=40:raise ValueError('require 40 fresh unique seeds')
    if {r['seed']for r in rows}&{r['seed']for r in s2['episodes']}:raise ValueError('S2/gate seed overlap')
    return data


def bundle_file(bundle):
    bundle=Path(bundle).resolve();return bundle/'bundle.joblib' if bundle.is_dir()else bundle


def identity(e,arm,bundle,targets,truth_targets="",iterative=None):
    result=dict(record=e,arm=arm,targets=targets,truth_targets=truth_targets,source_sha256={name:hashlib.sha256((BASE/'hdmi_gates'/name).read_bytes()).hexdigest() for name in ('hdmi_lab.py','skill_s3_readout.py','skill_s2_dataset.py','skill_s2_train.py','compliant_insert.py','skill_rim_probe.py','skill_s2c_train.py')},bundle_sha256=hashlib.sha256(bundle_file(bundle).read_bytes()).hexdigest())
    if iterative:result['iterative_T1']=dict(probe=iterative['probe'],max_tries=iterative['max_tries'],step_mm=.5,probe_bundle_sha256=hashlib.sha256(Path(iterative['probe_bundle']).read_bytes()).hexdigest())
    return result


def command(e,out,arm,bundle,targets,headless=False,truth_targets="",iterative=None):
    cmd=C.command(e,out,.5,headless=headless)
    if not headless:cmd[0]=str(BASE/'hdmi_gates/skill_s3_run_lab.sh')
    if arm=='readout':cmd+=['--skill-readout-bundle',str(bundle_file(bundle)),'--skill-readout-targets',targets]
    if arm=='readout' and truth_targets:cmd+=['--skill-truth-targets',truth_targets]
    if arm=='readout'and iterative:
        cmd+=['--skill-readout-iterative','--skill-t1-probe-bundle',str(Path(iterative['probe_bundle']).resolve()),'--skill-rim-probe',iterative['probe'],'--skill-readout-max-tries',str(iterative['max_tries'])]
    return cmd


def completed(path,expected=None):
    try:
        if not C.completed(path):return False
        e=episode(path)
        meta=json.loads((path/'s3_run.json').read_text())
        return ('s3' in e and e['s3']['mode']==('mixed' if meta['arm']=='readout' and meta.get('truth_targets') else meta['arm']) and (expected is None or meta==expected))
    except (ValueError,OSError,KeyError):return False


def run_arm(e,root,arm,bundle,targets,headless=False,timeout=1800,truth_targets="",iterative=None):
    out=Path(root)/arm/e['episode_id'];out.parent.mkdir(parents=True,exist_ok=True)
    expected=identity(e,arm,bundle,targets,truth_targets,iterative)
    gpu=os.environ.get('CUDA_VISIBLE_DEVICES','0').replace('/','_')
    with open(f'/tmp/hdmi_s2_{gpu}.lock','w')as card,open(out.parent/f".{e['episode_id']}.lock",'w')as lock:
        fcntl.flock(card,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if completed(out,expected):return out
        check=C.preflight(headless) # preserves drain wait, VRAM and shared-GPU rules
        if out.exists():C.preserve_invalid(out)
        out.mkdir();(out/'episode.json').write_text(json.dumps(e,indent=2))
        (out/'s3_run.json').write_text(json.dumps(expected,indent=2))
        source=out/'source';source.mkdir()
        for path in (BASE/'hdmi_gates').glob('*.py'):shutil.copy2(path,source/path.name)
        cmd=command(e,out.resolve(),arm,bundle,targets,headless,truth_targets,iterative);start=time.time()
        record=dict(command=cmd,preflight=check,start_epoch=start,timeout_s=timeout)
        with (out/'run.log').open('x')as log:
            proc=subprocess.Popen(cmd,cwd=BASE,env=dict(os.environ,OMP_NUM_THREADS='4',DISPLAY=':0'),
                stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            record['pid']=proc.pid;(out/'launch.json').write_text(json.dumps(record,indent=2))
            try:rc=proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Only the process group created above, never foreign jobs/name matches.
                import signal
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=15)
                except subprocess.TimeoutExpired:pass
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait();rc=124
        record.update(returncode=rc,runtime_s=time.time()-start)
        (out/'launch.json').write_text(json.dumps(record,indent=2))
        if not completed(out,expected):
            setup=out/'s3_setup_failure.json'
            failure=(json.loads(setup.read_text()) if setup.exists() else
                     dict(outcome='infrastructure_failure',s3=dict(success=False,failure_node='controller',
                         first_divergence=None,attribution_note='no completed decision trace; engine/runner failure')))
            (out/'s3_attempt_failure.json').write_text(json.dumps(dict(returncode=rc,**failure),indent=2))
            saved=C.preserve_invalid(out)
            raise RuntimeError(f'invalid episode preserved: {saved}')
        return out


def summarize_episode(e):
    rows=e['trace'][:e.get('terminal_trace_rows',len(e['trace']))]
    seated=next((r for r in rows if r['truth_seated']),None)
    base=rows[0]
    from skill_policy import rotation
    R0=rotation(base['truth_inhand_rotvec_deg'])
    loaded=[r for r in rows if np.linalg.norm(np.asarray(r['Fw_left'])+np.asarray(r['Fw_right']))>=2.]
    deltas=[np.asarray(r['truth_inhand_offset_mm'])-base['truth_inhand_offset_mm'] for r in loaded]
    angles=[np.rad2deg(np.arccos(np.clip((np.trace(R0.T@rotation(r['truth_inhand_rotvec_deg']))-1)/2,-1,1)))for r in loaded]
    return dict(success=e['outcome']=='seated',outcome=e['outcome'],control_mode=e['s3'].get('mode','unknown'),
        readout_targets=e['s3'].get('targets',[]),truth_targets=e['s3'].get('truth_targets',[]),
        failure_node=e['s3'].get('failure_node'),fallback_count=e['s3'].get('in_hole_fallback_count',0),
        time_to_seat_s=None if seated is None or e['outcome']!='seated' else seated['time_s']-base['time_s'],
        raw_loaded_peak_translation_mm=max((float(np.linalg.norm(d))for d in deltas),default=None),
        raw_loaded_peak_axial_mm=max((float(abs(d[2]))for d in deltas),default=None),
        raw_loaded_peak_rotation_deg=max((float(a)for a in angles),default=None))


def invalid_attempts(root):
    results=[]
    for arm in ('truth','readout'):
        for path in sorted((Path(root)/arm).glob('*.invalid_*')):
            setup=path/'s3_attempt_failure.json'
            if not setup.exists():setup=path/'s3_setup_failure.json'
            details=json.loads(setup.read_text()) if setup.exists() else dict(outcome='infrastructure_failure',s3=dict(failure_node='controller'))
            results.append(dict(arm=arm,path=str(path),**details))
    return results


def summary(values):
    return dict(n=len(values),median=float(np.median(values)) if values else None,
                p90=float(np.percentile(values,90)) if values else None)


def analyze(root,data):
    # Selective copy-back keeps reduced JSON traces for successful pairs. Full
    # marker/recording validation was performed on the source before hashing.
    def copied_episode(path):
        compact=path/'analysis_episode.json'
        return json.loads(compact.read_text()) if compact.exists() else episode(path)
    def copied_completed(path):
        if not (path/'analysis_episode.json').exists():return completed(path)
        e=copied_episode(path)
        return (e['copy_validation']['completed_on_source'] is True
                and e['collection_complete'] and e['start']['valid']
                and json.loads((path/'launch.json').read_text())['returncode']==0)
    pairs=[];missing=[];hist={arm:Counter()for arm in ('truth','readout')}
    table=dict(both_success=0,truth_only=0,readout_only=0,both_fail=0)
    identities=set()
    for r in data['episodes']:
        paths={a:Path(root)/a/r['episode_id'] for a in ('truth','readout')}
        if not all(copied_completed(p)for p in paths.values()):missing.append(r['episode_id']);continue
        meta={a:json.loads((p/'s3_run.json').read_text())for a,p in paths.items()}
        if any(m['record']!=r or m['arm']!=a for a,m in meta.items()):raise ValueError('pair metadata mismatch')
        if any(meta['truth'][k]!=meta['readout'][k] for k in ('bundle_sha256','targets','source_sha256')) or meta['truth'].get('truth_targets','')!=meta['readout'].get('truth_targets',''):raise ValueError('paired bundle/source identity mismatch')
        identities.add((meta['readout']['bundle_sha256'],meta['readout']['targets'],meta['readout'].get('truth_targets',''),json.dumps(meta['readout']['source_sha256'],sort_keys=True)))
        if len(identities)>1:raise ValueError('gate mixes different bundles or target selections')
        arms={a:summarize_episode(copied_episode(p))for a,p in paths.items()}
        t,q=arms['truth']['success'],arms['readout']['success']
        table['both_success' if t and q else 'truth_only' if t else 'readout_only' if q else 'both_fail']+=1
        for a,m in arms.items():
            if not m['success']:hist[a][m['failure_node'] or 'controller']+=1
        pairs.append(dict(episode_id=r['episode_id'],seed=r['seed'],**arms))
    n=len(pairs);truth=sum(p['truth']['success']for p in pairs);readout=sum(p['readout']['success']for p in pairs)
    discord=table['truth_only']+table['readout_only'];ratio=readout/truth if truth else None
    return dict(schema='s3-gate-analysis-v1',expected_pairs=40,completed_pairs=n,missing_pairs=missing,
        truth_successes=truth,readout_successes=readout,truth_success_rate=truth/n if n else None,
        readout_success_rate=readout/n if n else None,success_ratio=ratio,
        gate_passed=bool(ratio>=.9)if n==40 and ratio is not None else None,
        paired_table=table,mcnemar_exact_p=float(binomtest(table['truth_only'],discord,.5).pvalue)if discord else 1.,
        failure_node_histogram={a:dict(h)for a,h in hist.items()},pairs=pairs,
        invalid_attempts=invalid_attempts(root),
        arm_summaries={arm:{key:summary([p[arm][key]for p in pairs if p[arm][key] is not None])
            for key in ('time_to_seat_s','raw_loaded_peak_translation_mm','raw_loaded_peak_axial_mm','raw_loaded_peak_rotation_deg')}
            for arm in ('truth','readout')},
        inhand_note='raw loaded peaks relative to episode baseline; no subtraction of controls/residuals',
        pairing_note='same fresh randomized conditions/seed; independent reset per arm, no assumed identical physical states')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['manifest','run','analyze'])
    p.add_argument('--manifest',type=Path,default=ROOT/'manifest.json')
    p.add_argument('--s2-manifest',type=Path,default=C.ROOT.parent/'manifest.json')
    p.add_argument('--output-root',type=Path,default=ROOT/'runs')
    p.add_argument('--bundle',type=Path);p.add_argument('--targets',default='T1,T3,T4');p.add_argument('--truth-targets',default='')
    p.add_argument('--iterative-t1',action='store_true');p.add_argument('--t1-probe-bundle',type=Path)
    p.add_argument('--rim-probe',choices=['cross','tilt'],default='cross');p.add_argument('--max-t1-tries',type=int,choices=range(1,5),default=4)
    p.add_argument('--shards',type=int,default=1);p.add_argument('--shard-index',type=int,default=0)
    p.add_argument('--timeout-s',type=int,default=1800);p.add_argument('--headless',action='store_true')
    p.add_argument('--dry-run',action='store_true');p.add_argument('--smoke',action='store_true')
    p.add_argument('--report',type=Path)
    a=p.parse_args()
    if not 0<=a.shard_index<a.shards or not 1<=a.timeout_s<=3600:p.error('invalid shard or timeout')
    data=load_manifest(a.manifest,a.s2_manifest)
    if a.action=='manifest':print(json.dumps(data,indent=2));return
    if a.action=='analyze':
        if a.report is None:p.error('--report required')
        report=analyze(a.output_root,data)
        with a.report.open('x')as f:json.dump(report,f,indent=2,allow_nan=False)
        print(json.dumps({k:v for k,v in report.items()if k!='pairs'}));return
    if a.bundle is None:p.error('--bundle required for both arms (pins paired model identity)')
    # Validate models, target selection and pickle dependencies before launching any sim.
    from skill_s3_readout import LiveReadout
    if a.iterative_t1 != (a.t1_probe_bundle is not None):p.error('iterative T1 requires --t1-probe-bundle')
    iterative=dict(probe_bundle=a.t1_probe_bundle,probe=a.rim_probe,max_tries=a.max_t1_tries)if a.iterative_t1 else None
    LiveReadout(a.bundle,a.targets,probe_bundle=a.t1_probe_bundle)
    explicit={t.strip().upper()for t in a.truth_targets.split(',')if t.strip()}
    if not explicit<={'T1'} or explicit & {t.strip().upper()for t in a.targets.split(',')}:p.error('mixed truth may name only T1, disjoint from readout targets')
    records=data['episodes'][a.shard_index::a.shards];arms=('truth','readout')
    if a.smoke:
        records=[dict(episode_id='o1_d0_t0',seed=1,split='smoke',offset_mm=1.,offset_dir_deg=0.,tilt_deg=0.,tilt_dir_deg=0.,squeeze_n=40,grasp_rot_deg=0.)]
        arms=('readout',)
        if a.output_root.resolve()==(ROOT/'runs').resolve():p.error('smoke requires a separate --output-root')
    for r in records:
        for arm in arms:
            if a.dry_run:
                import shlex
                print(shlex.join(command(r,a.output_root/arm/r['episode_id'],arm,a.bundle,a.targets,a.headless,a.truth_targets,iterative)));continue
            cap=1 if a.smoke else int(os.environ.get('S3_MAX_ATTEMPTS','3'))
            while True:
                parent=a.output_root/arm;parent.mkdir(parents=True,exist_ok=True)
                prior=len(list(parent.glob(r['episode_id']+'.invalid_*')))
                if completed(parent/r['episode_id'],identity(r,arm,a.bundle,a.targets,a.truth_targets,iterative)):break
                if prior>=cap:
                    with (a.output_root/'skipped_failed.jsonl').open('a')as f:f.write(json.dumps(dict(episode_id=r['episode_id'],arm=arm,attempts=prior))+'\n')
                    break
                try:run_arm(r,a.output_root,arm,a.bundle,a.targets,a.headless,a.timeout_s,a.truth_targets,iterative);break
                except RuntimeError as exc:
                    if 'invalid episode preserved' not in str(exc):raise
                    print(str(exc),flush=True)


if __name__=='__main__':main()
