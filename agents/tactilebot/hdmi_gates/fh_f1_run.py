"""F1 launcher: ForceHarness-style fixed primitive program on the 18 S1(b) start conditions. NOT run by CI.

    cd agents/tactilebot
    OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/fh_f1_run.py [--conditions ...] [--with-control] [--dry-run]

No truth correction: --skill-oracle none, --skill-insert-mode fh (hdmi_lab.fh_push -> fh_prims.f1_fixed).
The rim offset is found by `search`, not by the face oracle. Reuses skill_s1b_run.run_condition (waits while any
other hdmi_lab run is active, windowed DISPLAY=:0, one infrastructure retry, source snapshot).
Output: var/hdmi_gates/skill/fh_f1/<condition>/attempt<n>/ and fh_f1_launches.json.
"""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

from skill_s1b_run import BASE, ROOT, conditions, episode, run_condition, stress_conditions, write  # noqa: E402

OUT = ROOT / 'fh_f1'
EXTRA = ['--skill-withdraw-residual', '--skill-insert-mode', 'fh']


def silent_exit_aware(base):
    """Wrap skill_s1b_run.infrastructure_failures: a launch that exits 0 without results.json is a silent
    simulator exit (seen twice in 54 F2 launches: log stops during stage setup, no controller output), so
    run_condition relaunches it once like any other infrastructure failure."""
    def check(directory, rc):
        failures = list(base(directory, rc))
        if rc == 0 and not (Path(directory) / 'results.json').exists():
            failures.append('rc=0 without results.json (silent simulator exit)')
        return failures
    return check


def summary(directory):
    e = episode(directory)
    if e is None:
        return dict(episode_available=False)
    fh = e.get('fh', {})
    calls = fh.get('calls', [])
    return dict(episode_available=True, outcome=e['outcome'], program_outcome=fh.get('program', {}).get('outcome'),
                seated_confirmed=e.get('seated_confirmed'), elapsed_sim_s=e.get('elapsed_sim_s'),
                calls=[f"{c['name']}:{c['flags'][0] if c['flags'] else c['termination']}" for c in calls],
                probes=sum(c['quantities'].get('probes', {}).get('value', 0) for c in calls),
                prior=fh.get('prior'), truth_start_xy_mm=fh.get('truth_start_xy_mm_diagnostic'),
                peak_force_N=max([c['quantities'].get('peak_force', {}).get('value', 0) for c in calls] or [None]),
                residual_axial_out_mm=e.get('residual_axial_out_mm'),
                residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'))


def vision_result(attempt, expected_program):
    launch = json.loads((attempt / "launch.json").read_text())
    if launch["returncode"] or launch.get("infrastructure_failure") or launch.get("verification_failed"):
        raise ValueError(f"simulator launch failed in {attempt.name} (rc={launch['returncode']})")
    rows = json.loads((attempt / "results.json").read_text())
    if len(rows) != 1 or rows[0].get("program") != expected_program:
        raise ValueError(f"missing {expected_program} result")
    return rows[0]


def replay_args(extra):
    """Use the legacy free-air path for an agent-generated command stream."""
    options = dict(zip(extra, extra[1:]))
    inline = next((arg.split("=", 1)[1] for arg in extra if arg.startswith("--fh-agent=")), "off")
    if options.get("--fh-agent", inline) == "off":
        return extra
    flags = {"--fh-agent", "--fh-agent-dir", "--fh-agent-timeout-s"}
    args = iter(extra)
    control = []
    for arg in args:
        if arg in flags:
            next(args)
        elif arg.split("=", 1)[0] not in flags and arg not in ("--fh-slide-record-motion", "--fh-l1-relax-turn"):
            control.append(arg)
    return control


def match_vision_result(directory, cond, extra, run):
    import numpy as np

    from fh_motion_replay import check_clearance, rotation_residuals

    source = Path(run["artifact"])
    motion = source / "motion.json"
    if not motion.is_file():
        raise ValueError(f"run has no recorded commands ({run['outcome']})")
    control = run_condition(directory / "control", "none", cond,
                            extra_args=[*replay_args(extra), "--fh-vision-replay-motion", str(motion)], progress_every=60)
    air = vision_result(control, "vision_entry_replay")
    result = dict(attempt=str(control), summary=air)
    if air["outcome"] != "clear":
        return result, air.get("reason", air["outcome"])
    check_clearance(air["min_clearance_mm"], air["peak_external_contact_n"])
    with np.load(source / "rotation.npz") as r, np.load(Path(air["artifact"]) / "rotation.npz") as a:
        final, peak = rotation_residuals(r["inhand_deg"], a["inhand_deg"], r["contact"])
    final_valid = bool(run.get("withdraw_residual_valid"))
    result.update(final_net_deg=final if final_valid else None, peak_net_deg=peak,
                  final_r13_pass=final < .2 if final_valid else None,
                  loaded_peak_guard_pass=peak < 1. if peak is not None else None)
    return result, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    table = {c[0]: c for c in conditions() + stress_conditions()}
    table["o0_d0_t0"] = ("o0_d0_t0", 0., 0., 0., 0.)
    ap.add_argument('--conditions', nargs='+', default=[c[0] for c in conditions()], choices=table)
    ap.add_argument('--with-control', action='store_true', help='matched free-air control after each run')
    ap.add_argument('--replay-control', action='store_true',
                    help='with --with-control, replay vision_entry motion instead of holding still')
    ap.add_argument('--output-root', type=Path, default=OUT)
    ap.add_argument('--owned-agent-episode', action='store_true',
                    help='launch one single-attempt agent episode with a dedicated driver directory')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--fh-args', nargs=argparse.REMAINDER, default=[],
                    help='passed to hdmi_lab, e.g. --fh-args --fh-program guided --fh-prior-bearing-err-deg 30')
    ap.add_argument('--max-concurrent', type=int, default=1,
                    help='start while fewer than this many hdmi_lab sims run (4090: 2 fit, ~9.2 GB each)')
    a = ap.parse_args()
    extra = EXTRA + a.fh_args
    program = next((value for flag, value in zip(a.fh_args, a.fh_args[1:])
                    if flag == '--fh-program'), None)
    l1 = program == 'vision_entry' and any(flag == '--fh-agent' and value == 'l1'
                                            for flag, value in zip(a.fh_args, a.fh_args[1:]))
    owned_episode = a.owned_agent_episode or l1
    if a.owned_agent_episode and (len(a.conditions) != 1 or a.with_control or a.max_concurrent != 1
                                  or program != 'vision_entry' or '--fh-agent-dir' not in a.fh_args):
        ap.error('--owned-agent-episode requires one vision_entry condition, an agent directory and no control')
    if a.replay_control and (not a.with_control or program != 'vision_entry'
                             or '--fh-slide-record-motion' not in a.fh_args):
        ap.error('--replay-control requires --with-control and recorded vision_entry motion')
    if a.max_concurrent > 1:
        import skill_s1b_run as S
        _ps = S.ps_snapshot

        def ps_snapshot():
            snap = _ps()
            n = sum(('hdmi_lab.py g2b' in line or 'hdmi_gates.fh_sim g2b' in line) and 'conda run' not in line
                    for line in snap[1]['stdout'].splitlines())
            if n < a.max_concurrent:
                snap[1] = dict(snap[1], stdout='', note=f'{n} sims running < --max-concurrent {a.max_concurrent}')
            return snap
        S.ps_snapshot = ps_snapshot
    import skill_s1b_run as S1B
    S1B.infrastructure_failures = silent_exit_aware(S1B.infrastructure_failures)
    out = a.output_root.resolve()  # relative to the caller's cwd, before chdir
    os.chdir(BASE)
    pair_errors = []
    for name in a.conditions:
        cond = table[name]
        if a.dry_run:
            print(json.dumps(dict(condition=cond, directory=str(out / name), extra_args=extra)))
            continue
        directory = out / name
        # Aligned L1 can run two conditions for the same seed concurrently.
        ledger_dir = directory if l1 and (
            '--fh-l1-align-tilt' in extra or '--fh-l1-relax-turn' in extra) else out
        ledger = ledger_dir / 'fh_f1_launches.json'
        if not a.replay_control and (directory / 'selected_attempt.json').exists():
            print(json.dumps(dict(skip=name, reason='already selected')), flush=True)
            continue
        directory.mkdir(parents=True, exist_ok=True)
        src = directory / f'source_extra_{time.strftime("%Y%m%dT%H%M%S")}'
        src.mkdir()
        sources = ['fh_motion_replay.py', 'fh_prims.py', 'fh_lab_backend.py', 'compliant_insert.py',
                   'fh_f1_run.py', 'slide_skill.py', 'vision_entry_skill.py', 'vision_rel_pose.py', 'f2b_capture.py']
        if l1:
            sources += ['fh_l0_sequence.py', 'fh_l1_sequence.py', 'fh_vprims.py']
        for f in sources:
            shutil.copy2(BASE / 'hdmi_gates' / f, src / f)
        attempt = run_condition(directory, 'none', cond, extra_args=extra,
                                progress_every=60 if a.replay_control else 30,
                                **({'owned_agent_episode': True} if owned_episode else {}))
        launches = json.loads(ledger.read_text()) if ledger.exists() else []
        record = dict(condition=name, attempt=str(attempt), summary=summary(attempt),
                      launch=json.loads((attempt / 'launch.json').read_text()))
        launches.append(record)
        if a.replay_control:
            try:
                run = vision_result(attempt, 'vision_entry')
                record['summary'] = run
                record['control'], problem = match_vision_result(directory, cond, extra, run)
                if problem:
                    pair_errors.append(f'{name}: {problem}')
            except (ValueError, OSError, KeyError) as exc:
                record['control'] = dict(status='failed', reason=str(exc))
                pair_errors.append(f'{name}: {exc}')
        elif a.with_control and (attempt / 'results.json').exists():
            try:
                from skill_control import reference_seconds
                reference_seconds(attempt / 'results.json')
                control = run_condition(directory / 'control', 'none', cond, extra_args=extra + [
                    '--skill-control-hold', '--skill-control-ref', str(attempt / 'results.json')])
                launches[-1]['control'] = dict(attempt=str(control), summary=summary(control))
            except (ValueError, OSError) as exc:
                launches[-1]['control'] = dict(status='skipped', reason=str(exc))
        write(ledger, json.loads(json.dumps(launches, default=lambda o: o.item() if hasattr(o, 'item') else str(o))))
        print(json.dumps(dict(finished=name, summary=record['summary'],
                              control=record.get('control')), default=str), flush=True)
        if owned_episode:
            vision_result(attempt, 'vision_entry')
    if pair_errors:
        raise SystemExit('Replay failures: ' + '; '.join(pair_errors))


if __name__ == '__main__':
    main()
