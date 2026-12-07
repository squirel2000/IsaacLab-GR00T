"""S2-A deterministic manifest and bounded, resumable S1M collector (no controls/residual)."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import zipfile
import subprocess
import time
import uuid

import numpy as np
from skill_s1b_run import BASE, COMMON, episode

ROOT = BASE / 'var/hdmi_gates/skill/s2_data/dhat_0.5'


def manifest(master_seed=220026):
    rng = np.random.default_rng(master_seed)
    seeds = rng.choice(2**31-1, 160, replace=False)
    rows = []
    for i, seed in enumerate(seeds):
        r = np.random.default_rng(int(seed))
        rows.append(dict(episode_id=f'e{i:03d}_s{seed}', split='train' if i < 120 else 'test',
            seed=int(seed), offset_mm=float(r.uniform(0, 2)), offset_dir_deg=float(r.uniform(0, 360)),
            tilt_deg=float(r.uniform(0, 1.2)), tilt_dir_deg=float(r.uniform(0, 360)),
            squeeze_n=int(r.choice([30, 40, 60])), grasp_rot_deg=float(r.uniform(-5, 5))))
    return dict(schema='s2-manifest-v1', master_seed=master_seed, episodes=rows)


def probe_manifest(master_seed=440026):
    sources=[ROOT.parent/'manifest.json',ROOT.parents[1]/'s3_gate/manifest.json']
    forbidden={int(e['seed']) for path in sources for e in json.loads(path.read_text())['episodes']}
    rng=np.random.default_rng(master_seed);seen=set(forbidden);rows=[]
    while len(rows)<80:
        seed=int(rng.integers(0,2**31-1))
        if seed in seen:continue
        seen.add(seed);r=np.random.default_rng(seed);i=len(rows)
        rows.append(dict(episode_id=f'p{i:03d}_s{seed}',split='train' if i<60 else 'test',seed=seed,
            offset_mm=float(r.uniform(0,2)),offset_dir_deg=float(r.uniform(0,360)),tilt_deg=float(r.uniform(0,1.2)),
            tilt_dir_deg=float(r.uniform(0,360)),squeeze_n=int(r.choice([30,40,60])),grasp_rot_deg=float(r.uniform(-5,5))))
    return dict(schema='s2c-probe-manifest-v1',master_seed=master_seed,forbidden_seeds=sorted(forbidden),episodes=rows)


def load_manifest(path, master_seed=220026, probe=False):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x') as f:
            json.dump(probe_manifest(master_seed) if probe else manifest(master_seed), f, indent=2)
    data = json.loads(path.read_text())
    rows = data['episodes']
    is_probe=data.get('schema')=='s2c-probe-manifest-v1'
    count,train,test=(80,60,20) if is_probe else (160,120,40)
    if len(rows)!=count or len({e['seed'] for e in rows})!=count or len({e['episode_id'] for e in rows})!=count:
        raise ValueError(f'manifest must contain {count} unique seeds and episode IDs')
    if sum(e['split']=='train' for e in rows)!=train or sum(e['split']=='test' for e in rows)!=test:
        raise ValueError(f'manifest requires {train} train and {test} held-out test episodes')
    if is_probe:
        if data!=probe_manifest(data['master_seed']):raise ValueError('probe manifest differs or overlaps S2/S3 seeds')
    for e in rows:
        if Path(e['episode_id']).name != e['episode_id'] or e['episode_id'] in ('.', '..'):
            raise ValueError('unsafe episode ID')
        for key, low, high in [('offset_mm', 0, 2), ('offset_dir_deg', 0, 360),
                              ('tilt_deg', 0, 1.2), ('tilt_dir_deg', 0, 360), ('grasp_rot_deg', -5, 5)]:
            if not math.isfinite(e[key]) or not low <= e[key] <= high:
                raise ValueError(f'invalid {key}')
        if e['squeeze_n'] not in (30, 40, 60):
            raise ValueError('invalid squeeze')
    return data


def command(e, out, d_hat_mm, barrier=False, init=False, headless=False, rim_probe="none", probe_only=False):
    # Last occurrence overrides scalar argparse defaults in COMMON.
    cmd = list(COMMON) + ['--skill-oracle', 'face', '--skill-insert-mode', 'compliant',
        '--skill-log-markers', '--video-every', '0',
        '--seeds', str(e['seed']), '--grasp-rot-deg', str(e['grasp_rot_deg']),
        '--g2c-squeeze-n', str(e['squeeze_n']), '--skill-start-offset-mm', str(e['offset_mm']),
        '--skill-start-offset-dir-deg', str(e['offset_dir_deg']), '--skill-start-tilt-deg', str(e['tilt_deg']),
        '--skill-start-tilt-dir-deg', str(e['tilt_dir_deg']), '--out', str(out)]
    if abs(d_hat_mm - .5) > 1e-9:
        # Diagnostic path (Info solver logs, extra renders) only for non-default d_hat;
        # default 0.5 mm matches the S1M runs exactly.
        cmd += ['--diagnostic-d-hat-mm', str(d_hat_mm)]
    if rim_probe!='none':cmd+=['--skill-rim-probe',rim_probe]
    if probe_only:cmd.append('--skill-rim-probe-only')
    if barrier:
        cmd.append('--skill-barrier-floor')
    if init:
        cmd.append('--skill-init-only')
    if headless:
        # Pegasus's dedicated H100 venv; no dependency on desktop conda or X11.
        cmd = [os.environ['S2_SIM_PYTHON'], '-u', os.environ['S2_TASK_RUNNER'],
               str(BASE / 'hdmi_gates/hdmi_lab.py')] + cmd[1:] + ['--headless', '--device', 'cuda:0',
               '--kit_args', f"--portable-root {shlex.quote(os.environ.get('S2_KIT_ROOT', str((out/'kit').resolve())))} "
               '--/renderer/multiGpu/enabled=false --/renderer/multiGpu/maxGpuCount=1 '
               f"--/renderer/activeGpu={int(os.environ.get('S2_RENDER_GPU', '0'))}"]
    return cmd


def preflight(headless=False):
    gpu = os.environ.get('CUDA_VISIBLE_DEVICES', '0').split(',')[0]
    query = subprocess.run(['nvidia-smi', '-i', gpu,
        '--query-gpu=uuid,memory.free,utilization.gpu', '--format=csv,noheader,nounits'],
        capture_output=True, text=True, check=True).stdout.strip().split(',')
    free = int(query[1])
    if free < int(os.environ.get('HDMI_MIN_FREE_MIB', '12000')):
        raise RuntimeError(f'GPU {gpu}: insufficient free VRAM ({free} MiB); no launch')
    live = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            tokens = (proc/'cmdline').read_bytes().split(b'\0')
            # Ignore conda wrappers and shell command strings.
            if len(tokens)>1 and Path(os.fsdecode(tokens[0])).name.startswith('python') and any(
                x.endswith(b'/hdmi_lab.py') or x == b'hdmi_gates/hdmi_lab.py' for x in tokens[1:3]):
                live.append(int(proc.name))
        except (PermissionError, FileNotFoundError, ProcessLookupError):
            continue
    cap = min(2, int(os.environ.get('HDMI_MAX_CONCURRENT', '1')))
    if headless:
        # The previous episode's process can take a few seconds to release the card;
        # wait (bounded) for it to drain instead of stopping the whole shard.
        deadline = time.time() + float(os.environ.get('S2_CARD_DRAIN_S', '240'))
        while True:
            apps = subprocess.run(['nvidia-smi', '-i', gpu, '--query-compute-apps=pid',
                '--format=csv,noheader,nounits'], text=True, capture_output=True, check=True).stdout.strip()
            util = int(subprocess.run(['nvidia-smi', '-i', gpu, '--query-gpu=utilization.gpu',
                '--format=csv,noheader,nounits'], text=True, capture_output=True, check=True).stdout.strip())
            if not apps and util <= 5:
                break
            if time.time() > deadline:
                raise RuntimeError('H100 card occupied; refusing launch')
            time.sleep(10)
    elif len(live) >= cap:
        raise RuntimeError(f'HDMI concurrency cap {cap} reached: {live}')
    return dict(gpu=gpu, free_mib=free, live_hdmi_pids=live)


def completed(directory, init=False, require_barrier=False):
    try:
        launch = json.loads((directory/'launch.json').read_text())
        if launch['returncode'] != 0:
            return False
        if init:
            return (directory/'init_complete.json').exists()
        e = episode(directory)
        if e is None or not e.get('collection_complete') or not e.get('start', {}).get('valid'):
            return False
        if require_barrier and not e.get('barrier_floor', {}).get('valid', False):
            return False
        rows = e['trace']
        sidecars = list(directory.glob('markers_*.npz'))
        if len(sidecars) != 1:
            return False
        with np.load(sidecars[0], allow_pickle=False) as m:
            return (np.array_equal(m['step'], [r['step'] for r in rows]) and
                    m['displacement'].shape == (len(rows), 2, 7, 9, 2) and
                    np.isfinite(m['displacement']).all())
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        return False


def preserve_invalid(directory):
    saved = directory.with_name(f"{directory.name}.invalid_{time.time_ns()}_{uuid.uuid4().hex[:8]}")
    directory.rename(saved)
    return saved


def run(e, root, d_hat, barrier=False, init=False, headless=False, timeout=900, rim_probe="none", probe_only=False):
    root.mkdir(parents=True, exist_ok=True)
    # Serialize this collector on each card, including preflight; other sessions stay untouched.
    gpu = os.environ.get('CUDA_VISIBLE_DEVICES', '0').replace('/', '_')
    with open(f'/tmp/hdmi_s2_{gpu}.lock', 'w') as lock, open(root/f".{e['episode_id']}.lock", 'w') as episode_lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Also protect an episode if two cards are accidentally assigned the same shard.
        fcntl.flock(episode_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out = root/e['episode_id']
        if completed(out, init, require_barrier=barrier) and (rim_probe=='none' or episode(out).get('rim_probe_mode')==rim_probe):
            print(json.dumps(dict(skipped=str(out))), flush=True)
            return out
        check = preflight(headless)
        if out.exists():
            preserve_invalid(out)
        out.mkdir()
        (out/'episode.json').write_text(json.dumps(e, indent=2))
        source = out/'source'
        source.mkdir()
        for name in ['hdmi_lab.py', 'compliant_insert.py', 'skill_policy.py', 'skill_verify.py',
                     'skill_control.py', 'dhat_probe_config.py', 'skill_markers.py', 'skill_s2_barrier.py', 'skill_s2_collect.py',
                     'skill_rim_probe.py','skill_probe_release.py','skill_s2_dataset.py','skill_s3_readout.py']:
            shutil.copy2(BASE/'hdmi_gates'/name, source/name)
        cmd = command(e, out.resolve(), d_hat, barrier, init, headless, rim_probe, probe_only)
        start = time.time()
        record = dict(command=cmd, preflight=check, start_epoch=start, timeout_s=timeout)
        (out/'launch.json').write_text(json.dumps(record, indent=2))
        with (out/'run.log').open('x') as log:
            proc = subprocess.Popen(cmd, cwd=BASE, env=dict(os.environ, OMP_NUM_THREADS='4', DISPLAY=':0'),
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            record['pid'] = proc.pid
            (out/'launch.json').write_text(json.dumps(record, indent=2))
            try:
                rc = proc.wait(timeout=timeout)  # blocking wait; no progress polling
            except subprocess.TimeoutExpired:
                # Only our own isolated process group, never a name match.
                import signal
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    pass
                # Kit may ignore TERM after the conda wrapper has exited.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                rc = 124
        record.update(returncode=rc, runtime_s=time.time()-start)
        (out/'launch.json').write_text(json.dumps(record, indent=2))
        print(json.dumps(dict(finished=str(out), **record)), flush=True)
        if not completed(out, init, require_barrier=barrier):
            saved = preserve_invalid(out)
            raise RuntimeError(f'invalid episode preserved: {saved}')
        return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path, default=ROOT.parent/'manifest.json')
    p.add_argument('--output-root', type=Path, default=ROOT)
    p.add_argument('--rim-probe',choices=['none','cross','rock','tilt'],default='none')
    p.add_argument('--master-seed', type=int, default=220026)
    p.add_argument('--d-hat-mm', type=float, default=.5)
    p.add_argument('--shard-index', type=int, default=0)
    p.add_argument('--shards', type=int, default=1)
    p.add_argument('--limit', type=int)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--manifest-only', action='store_true')
    p.add_argument('--barrier-floor', action='store_true')
    p.add_argument('--init-only', action='store_true')
    p.add_argument('--canonical-smoke', action='store_true', help='seed1 o1_d0_t0, q40 rot0; separate smoke root required')
    p.add_argument('--headless', action='store_true', help='Pegasus venv/runner from S2_SIM_PYTHON/S2_TASK_RUNNER')
    p.add_argument('--timeout-s', type=float, default=900)
    a = p.parse_args()
    if not (0 <= a.shard_index < a.shards) or not math.isfinite(a.d_hat_mm) or a.d_hat_mm <= 0 or not math.isfinite(a.timeout_s) or not 0 < a.timeout_s <= 3600:
        p.error('invalid shard, d_hat, or timeout (maximum 3600 s for bulk; use <=900 for smokes)')
    if a.limit is not None and a.limit < 1:
        p.error('limit must be positive')
    if a.rim_probe!='none':
        if a.manifest==ROOT.parent/'manifest.json':a.manifest=ROOT.parents[1]/'s2c_data/manifest.json'
        if a.output_root==ROOT:a.output_root=ROOT.parents[1]/'s2c_data'/a.rim_probe
        if a.master_seed==220026:a.master_seed=440026
    data = load_manifest(a.manifest, a.master_seed, probe=a.rim_probe!='none')
    if a.rim_probe!='none' and data.get('schema')!='s2c-probe-manifest-v1':p.error('probe collection requires the new 60/20 manifest')
    if a.manifest_only:
        return
    rows = data['episodes'][a.shard_index::a.shards]
    if a.canonical_smoke:
        if a.output_root.resolve() == ROOT.resolve():
            p.error('canonical smoke needs a separate --output-root')
        rows = [dict(episode_id='o1_d0_t0', seed=1, split='smoke', offset_mm=1., offset_dir_deg=0.,
                     tilt_deg=0., tilt_dir_deg=0., squeeze_n=40, grasp_rot_deg=0.)]
    for e in rows[:a.limit] if a.limit else rows:
        if a.dry_run:
            print(shlex.join(command(e, a.output_root/e['episode_id'], a.d_hat_mm, a.barrier_floor, a.init_only, a.headless, a.rim_probe)))
        else:
            # Engine init/setup failures (marker hull, invalid_placement, setup_failed) are retried
            # up to S2_MAX_ATTEMPTS preserved attempts per episode, then recorded and skipped so one
            # bad episode cannot stall the shard. Skipped episodes are listed for the report.
            cap = int(os.environ.get('S2_MAX_ATTEMPTS', '3'))
            while True:
                prior = len(list(a.output_root.glob(f"{e['episode_id']}.invalid_*")))
                if prior >= cap and not completed(a.output_root/e['episode_id'], a.init_only, require_barrier=a.barrier_floor):
                    print(json.dumps(dict(skipped_failed=e['episode_id'], attempts=prior)), flush=True)
                    with open(a.output_root/'skipped_failed.jsonl', 'a') as f:
                        f.write(json.dumps(dict(episode_id=e['episode_id'], split=e.get('split'), attempts=prior)) + '\n')
                    break
                try:
                    run(e, a.output_root, a.d_hat_mm, a.barrier_floor, a.init_only, a.headless, a.timeout_s, a.rim_probe)
                    break
                except RuntimeError as exc:
                    if 'invalid episode preserved' not in str(exc):
                        raise
                    print(json.dumps(dict(retry=e['episode_id'], error=str(exc))), flush=True)


if __name__ == '__main__':
    main()
