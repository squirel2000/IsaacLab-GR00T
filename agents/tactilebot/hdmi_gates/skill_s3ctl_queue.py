"""Detached per-card S3-CTL queue; no cross-card or name-based process signals.

Each pair runs insertion then control. Retry only incomplete engine startup,
with at most eight restarts per card; preserve every failed attempt verbatim.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import uuid


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2) + '\n')
    tmp.replace(path)


def preflight(gpu):
    apps = subprocess.check_output(['nvidia-smi', '-i', gpu, '--query-compute-apps=pid',
                                    '--format=csv,noheader,nounits'], text=True).strip()
    # Never share a card with another user's job: wait for it to drain (cap S3CTL_DRAIN_S, default 12 h).
    deadline = time.time() + float(os.environ.get('S3CTL_DRAIN_S', '43200'))
    while apps:
        if time.time() > deadline:
            raise RuntimeError(f'card occupied; refusing launch: {gpu}: {apps}')
        time.sleep(60)
        apps = subprocess.check_output(['nvidia-smi', '-i', gpu, '--query-compute-apps=pid',
                                        '--format=csv,noheader,nounits'], text=True).strip()
    return dict(gpu=gpu, compute_apps=[], checked_epoch=time.time())


def complete(out):
    try:
        result = json.loads((out / 'results.json').read_text())
        return (len(result) == 1 and result[0]['status'] == 'ok'
                and len(result[0]['episodes']) == 1 and len(list(out.glob('g2b_*.npy'))) == 1)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def engine_init_error(out):
    log = (out / 'run.log').read_text(errors='replace').lower()
    # Never rerun a completed task or a motion/setup failure as an init error.
    if list(out.glob('g2b_*.npy')) or (out / 's3_setup_failure.json').exists():
        return False
    return any(token in log for token in (
        'engineexception', 'engine init', 'engine::init', 'engine initialization',
        'failed to initialize', 'modulenotfounderror', 'importerror',
        'cuda error', 'vk_error', 'failed to build', 'uipc error',
        'runtimeerror: engine', 'assertionerror: engine')) or (
            'traceback' in log and 'task = ' not in log and 'engine' in log)


def run_queue(work, gpu, card):
    state_path = work / f'status_{card}.json'
    if state_path.exists():  # keep the previous attempt's record for provenance
        state_path.rename(state_path.with_name(f'status_{card}.prev_{time.time_ns()}.json'))
    state = dict(status='starting', launcher_pid=os.getpid(), gpu=gpu, restarts=0,
                 started_epoch=time.time(), completed_runs=[])
    save(state_path, state)
    try:
        with (work / f'queue_{card}.lock').open('w') as lock, \
                open(f'/tmp/hdmi_s2_{gpu}.lock', 'w') as card_lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(card_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manifest = json.loads((work / 'manifest.json').read_text())
            bundle = Path(manifest['bundle'])
            for episode in manifest['episodes']:
                if episode['card8'] != card:
                    continue
                eid = episode['episode_id']
                for arm in ('insertion', 'control'):
                    out = work / 'data' / arm / eid
                    if out.exists():
                        if complete(out):  # resume: keep a finished run
                            state['completed_runs'].append(f'{eid}/{arm}')
                            save(state_path, state)
                            continue
                        out.rename(out.with_name(f'{eid}.invalid_resume_{time.time_ns()}'))
                    while True:
                        if hashlib.sha256(bundle.read_bytes()).hexdigest() != manifest['bundle_sha256']:
                            raise RuntimeError('bundle changed')
                        check = preflight(gpu)
                        out.mkdir(parents=True)
                        save(out / 'episode.json', episode)
                        cmd = list(episode['command'])
                        cmd[cmd.index('--out') + 1] = str(out)
                        if arm == 'control':
                            cmd += ['--skill-control-hold', '--skill-control-ref',
                                    str(work / 'data/insertion' / eid / 'results.json')]
                        record = dict(command=cmd, preflight=check, start_epoch=time.time())
                        state.update(status='running', episode_id=eid, arm=arm)
                        with (out / 'run.log').open('x') as log:
                            child = subprocess.Popen(cmd, cwd=work / 'agents/tactilebot', stdin=subprocess.DEVNULL,
                                                     stdout=log, stderr=subprocess.STDOUT)
                            record['pid'] = child.pid
                            state['simulation_pid'] = child.pid
                            save(out / 'launch.json', record)
                            save(state_path, state)
                            rc = child.wait()
                        record.update(returncode=rc, runtime_s=time.time() - record['start_epoch'])
                        save(out / 'launch.json', record)
                        if rc == 0 and complete(out):
                            state['completed_runs'].append(f'{eid}/{arm}')
                            save(state_path, state)
                            break
                        retry = engine_init_error(out)
                        saved = out.with_name(f'{eid}.invalid_{time.time_ns()}_{uuid.uuid4().hex[:8]}')
                        out.rename(saved)
                        if not retry or state['restarts'] >= 8:
                            raise RuntimeError(f'failed run rc={rc}; engine_init={retry}; preserved {saved}')
                        state['restarts'] += 1
                        state.update(status='restarting_engine_init', invalid_attempt=str(saved))
                        save(state_path, state)
            state.update(status='completed', finished_epoch=time.time())
    except Exception as exc:
        state.update(status='failed', error=str(exc), finished_epoch=time.time())
        raise
    finally:
        save(state_path, state)
        # Terminal marker; inspect status JSON to distinguish completion/failure.
        (work / f'DONE_{card}').touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--gpu', required=True)
    args = parser.parse_args()
    card = args.gpu.removeprefix('GPU-').split('-')[0]
    work = args.workspace.resolve()
    port = Path('/data/VLA/tingying/univtac_h100')
    site = '/data/VLA/tingying/s2_readouts_env/lib/python3.11/site-packages'
    index = subprocess.check_output(['nvidia-smi', '-i', args.gpu, '--query-gpu=index',
                                     '--format=csv,noheader,nounits'], text=True).strip()
    os.environ.update(CUDA_VISIBLE_DEVICES=args.gpu, OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='4',
                      PYTHONPATH=site + (':' + os.environ['PYTHONPATH'] if os.environ.get('PYTHONPATH') else ''),
                      VK_ICD_FILENAMES='/data/VLA/tingying/vulkan_icd/nvidia_icd.json',
                      OMNI_KIT_ACCEPT_EULA='YES', ACCEPT_EULA='Y', PRIVACY_CONSENT='Y', MPLBACKEND='Agg',
                      LD_LIBRARY_PATH='/usr/local/cuda/lib64' + (':' + os.environ['LD_LIBRARY_PATH']
                                                                if os.environ.get('LD_LIBRARY_PATH') else ''),
                      S2_RENDER_GPU=index, S2_SIM_PYTHON=str(port / 'env/bin/python'),
                      S2_TASK_RUNNER=str(port / 'task_runner.py'))
    for key, name in [('XDG_CACHE_HOME', 'cache'), ('TMPDIR', 'tmp'), ('XDG_CONFIG_HOME', 'config')]:
        path = work / f'{name}_{card}'
        path.mkdir(exist_ok=True)
        os.environ[key] = str(path)
    for key, name in [('CUDA_CACHE_PATH', 'cuda'), ('TORCH_EXTENSIONS_DIR', 'torch'),
                      ('__GL_SHADER_DISK_CACHE_PATH', 'gl')]:
        os.environ[key] = str(work / f'cache_{card}' / name)
    run_queue(work, args.gpu, card)


if __name__ == '__main__':
    main()
