"""S1(d) compliant-insertion smoke launcher: two face-oracle conditions, serialized. NOT run by CI/tests.

    cd agents/tactilebot
    OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1d_compliant_run.py [--d-hat-mm 0.2] [--dry-run]

Reuses skill_s1b_run.run_condition (ps snapshot wait, windowed DISPLAY=:0 /proc verify,
one rc143 retry, preserved attempts, source snapshot) with
--skill-oracle face --skill-withdraw-residual --skill-insert-mode compliant.
Output: var/hdmi_gates/skill/s1b_runs/s1d_compliant/[dhat_<x>mm/]<condition>/attempt<n>/.
After each run its log is scanned with skill_s1d_probe.solver_problem (same BENIGN
whitelist); alarms are recorded in s1d_launches.json, never acted on by signals.
"""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

from skill_s1b_run import BASE, ROOT, conditions, episode, run_condition, write
from skill_s1d_probe import solver_problem

SMOKE = ['o0.5_d90_t0', 'o1_d0_t0']
OUT = ROOT / 's1b_runs/s1d_compliant'


def extra_args(d_hat_mm=None, more=()):
    args = ['--skill-withdraw-residual', '--skill-insert-mode', 'compliant']
    if d_hat_mm is not None:
        args += ['--diagnostic-d-hat-mm', str(d_hat_mm)]
    return args + list(more)


def summary(directory):
    e = episode(directory)
    if e is None:
        info = dict(episode_available=False, reason='no completed episode')
        ref = directory / 'results.json'
        if ref.exists():
            info['insertion_statuses'] = [r.get('status') for r in json.loads(ref.read_text())]
        return info
    calls = e.get('compliant', {}).get('calls', [])
    return dict(episode_available=True, outcome=e['outcome'], insert_mode=e.get('insert_mode'),
                control_hold=e.get('control_hold', False), control_valid=e.get('control_valid'),
                elapsed_sim_s=e.get('elapsed_sim_s'), baseline_step=e.get('baseline_step'),
                seated_confirmed=e.get('seated_confirmed'), corrections=len(e['corrections']),
                residual_axial_out_mm=e.get('residual_axial_out_mm'),
                residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
                compliant_outcomes=[c.get('outcome') for c in calls],
                slip_triggers=[c.get('slip_triggers') for c in calls],
                lat_deadband_fraction=[c.get('lat_deadband_fraction') for c in calls],
                mom_deadband_fraction=[c.get('mom_deadband_fraction') for c in calls])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--d-hat-mm', type=float, default=None, help='passthrough to --diagnostic-d-hat-mm')
    ap.add_argument('--conditions', nargs='+', default=SMOKE, choices=[c[0] for c in conditions()])
    ap.add_argument('--video-every', type=int, default=0, help='record RGB every N physics steps (0 disables)')
    ap.add_argument('--dry-run', action='store_true', help='print the commands only')
    ap.add_argument('--with-control', action='store_true',
                    help='after each insertion run, run a free-air control matched from its results.json')
    ap.add_argument('--output-root', type=Path, default=OUT,
                    help='separate output tree for new runs (existing attempts are preserved)')
    ap.add_argument('--extra-lab-args', nargs=argparse.REMAINDER, default=[],
                    help='additional lab flags; must be the final launcher argument')
    a = ap.parse_args()
    if a.d_hat_mm is not None and not a.d_hat_mm > 0:
        ap.error('--d-hat-mm must be positive')
    if a.video_every < 0:
        ap.error('--video-every must be nonnegative')
    video_args = ['--video-every', str(a.video_every)] + a.extra_lab_args
    os.chdir(BASE)
    out = a.output_root.resolve() / (f'dhat_{a.d_hat_mm:g}mm' if a.d_hat_mm is not None else 'dhat_default')
    table = {c[0]: c for c in conditions()}
    ledger = out / 's1d_launches.json'
    for name in a.conditions:
        cond = table[name]
        if a.dry_run:
            print(json.dumps(dict(condition=cond, directory=str(out / name), extra_args=extra_args(a.d_hat_mm, video_args))))
            if a.with_control:
                print(json.dumps(dict(condition=cond, directory=str(out / name / 'control'),
                                      extra_args=extra_args(a.d_hat_mm, ['--skill-control-hold', '--skill-control-ref',
                                                                       '<insertion-attempt>/results.json']))))
            continue
        directory = out / name
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%dT%H%M%S')
        extra_src = directory / f'source_extra_{stamp}'
        extra_src.mkdir()
        for f in ['compliant_insert.py', 'skill_control.py', 'dhat_probe_config.py', 'skill_s1d_compliant_run.py']:
            shutil.copy2(BASE / 'hdmi_gates' / f, extra_src / f)
        attempt = run_condition(directory, 'face', cond, extra_args=extra_args(a.d_hat_mm, video_args))
        log = (attempt / 'run.log').read_text(errors='replace').splitlines()
        alarms = [line[-2000:] for line in log if solver_problem(line)]
        launches = json.loads(ledger.read_text()) if ledger.exists() else []
        launches.append(dict(condition=name, d_hat_mm=a.d_hat_mm, attempt=str(attempt), extra_source=str(extra_src),
                             launch=json.loads((attempt / 'launch.json').read_text()), alarms=alarms,
                             summary=summary(attempt)))
        write(ledger, json.loads(json.dumps(launches, default=lambda o: o.item() if hasattr(o, 'item') else str(o))))
        print(json.dumps(dict(finished=name, alarms=len(alarms), summary=launches[-1]['summary']), default=str),
              flush=True)
        if a.with_control:
            # Resolve/validate duration before launching anything; old insertion
            # results are also supported via their sibling episode checkpoint.
            from skill_control import reference_seconds
            ref = attempt / 'results.json'
            try:
                duration = reference_seconds(ref)
            except (ValueError, OSError) as exc:
                # Setup failures have no episode to match. Preserve the insertion
                # entry and make the skipped control explicit, then run the next
                # condition. Also reject other unusable references without losing
                # the remainder of the grid.
                launches[-1]['control'] = dict(status='skipped', reference=str(ref), reason=str(exc))
                try:
                    results = json.loads(ref.read_text())
                    launches[-1]['control']['insertion_statuses'] = [r.get('status') for r in results]
                    launches[-1]['control']['insertion_episode_count'] = sum(len(r.get('episodes', [])) for r in results)
                except (ValueError, OSError):
                    pass
                write(ledger, launches)
                print(json.dumps(dict(condition=name, control=launches[-1]['control'])), flush=True)
                continue
            control = run_condition(directory / 'control', 'face', cond,
                                    extra_args=extra_args(a.d_hat_mm, ['--skill-control-hold',
                                                                     '--skill-control-ref', str(ref)]))
            control_alarms = [line[-2000:] for line in (control / 'run.log').read_text(errors='replace').splitlines()
                              if solver_problem(line)]
            launches[-1]['control'] = dict(attempt=str(control), reference=str(ref), elapsed_sim_s=duration,
                                           summary=summary(control), alarms=control_alarms,
                                           launch=json.loads((control / 'launch.json').read_text()))
            write(ledger, json.loads(json.dumps(launches, default=lambda o: o.item() if hasattr(o, 'item') else str(o))))


if __name__ == '__main__':
    main()
