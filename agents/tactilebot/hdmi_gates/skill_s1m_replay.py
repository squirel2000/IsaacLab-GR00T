"""CPU saved-data load/progress evidence and OPEN-LOOP S1M reference replay.

Truth labels are OFFLINE ONLY. Fixed saved filtered wrenches are filtered again
(S1I/J convention). Commands cannot change these inputs. recorded_motion also
restores saved commanded progress/authority; commands instead integrates shadow
commands. Both continue past shadow terminals, never predict slip, unloading,
seating, or physical handover timing. No simulator imports or launches.
"""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import numpy as np

try:
    from . import compliant_insert as CI
    from .skill_s1i_replay import first_push
except ImportError:
    import compliant_insert as CI
    from skill_s1i_replay import first_push

ROOT = Path(__file__).resolve().parents[1]/'var/hdmi_gates/skill'


def selected_paths():
    paths = {}
    for stage in ('s1e', 's1i', 's1j', 's1k', 's1l'):
        selections = sorted((ROOT/f's1b_runs/{stage}_compliant/dhat_default').glob('*/selected_attempt.json'))
        if not selections:
            raise ValueError(f'missing {stage} selections')
        for selected in selections:
            attempt = json.loads(selected.read_text())['attempt']
            paths[stage+'/'+selected.parent.name] = selected.parent/f'attempt{attempt}/skill_recording_1.npy'
    return paths


def push_windows(episode):
    """Adjacent 1 s windows within each continuous logged compliant push.

    Minimum tip depth labels rim (<.2 mm throughout), in_hole (>.5 throughout),
    or transition. OLS depth and commanded advance rates keep the proxy visible.
    Windows contain >=15 control logs; adjacent windows share endpoint samples.
    """
    segments, segment = [], []
    for row in episode['trace']:
        if row['phase'] != 'push' or 'compliant' not in row:
            continue
        if segment and (row['compliant']['update'] <= segment[-1]['compliant']['update']
                        or row['step']-segment[-1]['step'] > 12):
            segments.append(segment)
            segment = []
        segment.append(row)
    if segment:
        segments.append(segment)
    windows = []
    for index, segment in enumerate(segments):
        for start in np.arange(segment[0]['time_s'], segment[-1]['time_s']-.95, 1.):
            rows = [r for r in segment if start-1e-8 <= r['time_s'] <= start+1.+1e-8]
            if len(rows) < 15:
                continue
            t = np.array([r['time_s'] for r in rows])
            f = np.array([r['compliant']['f_filt_N'][2] for r in rows])
            y = np.array([r['truth_inhand_rotvec_deg'][1] for r in rows])
            depth = np.array([r['truth_min_tip_depth_mm'] for r in rows])
            command = np.array([r['compliant']['cum_axial_into_mm'] for r in rows])
            label = 'rim' if np.max(depth) < .2 else 'in_hole' if np.min(depth) > .5 else 'transition'
            pivot = CI.trend_slope(t, y)
            windows.append(dict(push=index, start_s=float(t[0]-segment[0]['time_s']), duration_s=float(np.ptp(t)),
                force_n=float(np.mean(f)), force_span_n=float(np.ptp(f)), pivot_y_deg_s=pivot,
                abs_pivot_deg_s=abs(pivot), depth_progress_mm_s=CI.trend_slope(t, depth),
                command_progress_mm_s=CI.trend_slope(t, command), depth_mm=float(np.mean(depth)), region=label))
    return windows


def summarize(windows):
    if not windows:
        return dict(n=0)
    keys = ('force_n', 'pivot_y_deg_s', 'abs_pivot_deg_s', 'depth_progress_mm_s', 'command_progress_mm_s')
    return dict(n=len(windows), runs=len({w['run'] for w in windows}),
                medians={k: float(np.median([w[k] for w in windows])) for k in keys})


def evidence(paths):
    result = dict(note=push_windows.__doc__, runs={}, windows=[], strata={})
    for name, path in paths.items():
        result['runs'][name] = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for index, episode in enumerate(np.load(path, allow_pickle=True)):
            result['windows'] += [dict(run=name, episode=index, **w) for w in push_windows(episode)]
    for region in ('rim', 'in_hole', 'transition'):
        for progress in ('stalled', 'moving'):
            for lo, hi in ((0., 1.5), (1.5, 2.5), (2.5, 4.), (4., 100.)):
                windows = [w for w in result['windows'] if w['region'] == region and lo <= w['force_n'] < hi
                           and (abs(w['depth_progress_mm_s']) < .1 if progress == 'stalled'
                                else w['depth_progress_mm_s'] >= .1)]
                result['strata'][f'{region}/{progress}/F{lo}-{hi}'] = summarize(windows)
    return result


def replay(rows, gains, mode):
    if mode not in ('commands', 'recorded_motion'):
        raise ValueError('mode must be commands|recorded_motion')
    c = CI.Controller(gains, initial_depth_mm=rows[0]['compliant']['tip_depth_est_mm'])
    history = [(0., 0.)]
    events = dict(rim_edge_s=None, saturation_latch_s=None, terminal_s=None)
    trajectory = []
    for row in rows:
        old = row['compliant']
        if mode == 'recorded_motion':
            c.cum_xy = np.array(old['cum_lateral_mm'])-old['d_lateral_mm']
            c.cum_rv = np.array(old['cum_rotvec_deg'])-old['d_rotvec_deg']
            c.cum_axial_mm = old['cum_axial_into_mm']-old['d_axial_into_mm']
            c.rim_progress = history.copy()
            history.append((c.t+gains.period_s, c.cum_axial_mm))
            history = [p for p in history if c.t+gains.period_s-p[0] <= gains.rim_window_s+1e-9]
        for _ in range(gains.substeps):
            c.observe(old['f_filt_N'], old['m_filt_Nmm'])
        cmd = c.command()
        if events['rim_edge_s'] is None and cmd['rim_evidence_s'] >= gains.rim_hold_s-1e-9:
            events['rim_edge_s'] = cmd['t_s']
        if events['saturation_latch_s'] is None and cmd['unloading']:
            events['saturation_latch_s'] = cmd['t_s']
        if events['terminal_s'] is None and cmd['terminal']:
            events['terminal_s'] = cmd['t_s']
        trajectory.append({k: cmd[k] for k in ('t_s', 'force_reference_N', 'progress_force_reference_N',
            'axial_progress_rate_mm_s', 'progress_force_weight', 'rim_evidence_s', 'saturated_evidence_s',
            'event', 'terminal')})
    refs = [r['progress_force_reference_N'] for r in trajectory]
    return dict(**events, end_s=cmd['t_s'], min_progress_reference_N=min(refs),
                end_reference_N=cmd['force_reference_N'], trajectory=trajectory)


def timing_delta(old, new):
    return {k: dict(s1j_s=old[k], s1m_s=new[k], delta_s=new[k]-old[k]
                   if old[k] is not None and new[k] is not None else None,
                   comparison='absent in both' if old[k] is None and new[k] is None else
                   'new only' if old[k] is None else 'old only' if new[k] is None else
                   'earlier' if new[k] < old[k]-1e-8 else 'later' if new[k] > old[k]+1e-8 else 'same')
            for k in ('rim_edge_s', 'saturation_latch_s', 'terminal_s')}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=ROOT/'s1m_replay.json')
    ap.add_argument('--evidence-output', type=Path, default=ROOT/'s1m_evidence.json')
    ap.add_argument('--evidence-only', action='store_true')
    args = ap.parse_args()
    paths = selected_paths()
    data = evidence(paths)
    args.evidence_output.parent.mkdir(parents=True, exist_ok=True)
    args.evidence_output.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')
    if args.evidence_only:
        return
    result = dict(note=__doc__, gains=CI.Gains().__dict__, runs={})
    for name, path in paths.items():
        rows = first_push(np.load(path, allow_pickle=True)[0])
        run = dict(**data['runs'][name], modes={})
        for mode in ('commands', 'recorded_motion'):
            old = replay(rows, replace(CI.Gains(), force_schedule='constant'), mode)
            new = replay(rows, CI.Gains(), mode)
            run['modes'][mode] = dict(s1j=old, s1m=new, timing=timing_delta(old, new))
        result['runs'][name] = run
        m = run['modes']['recorded_motion']
        print(name, 'min reference', round(m['s1m']['min_progress_reference_N'], 3), 'timing', m['timing'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')


if __name__ == '__main__':
    main()
