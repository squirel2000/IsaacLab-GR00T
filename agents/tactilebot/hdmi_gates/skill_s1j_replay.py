"""CPU open-loop S1J replay; no simulator imports or writes to the source tree.

Two approximations: `commands` integrates new controller commands on fixed saved
filtered wrenches (held six samples and filtered again, like S1I replay).
`recorded_motion` instead restores saved pre-update cumulative commands and the
saved progress window before each command. It isolates supervisor timing on the
motion/force sequence that actually oscillated. Neither predicts new contact
forces, closed-loop unloading, seating, or correction success. Every saved push
is checked separately, through its full sequence even past a shadow terminal.
"""
import argparse
import json
from pathlib import Path

import numpy as np

try:
    from . import compliant_insert as CI
except ImportError:
    import compliant_insert as CI

RUNS = Path('/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/var/hdmi_gates/skill/s1b_runs')
FAILED = RUNS / 's1i_compliant/dhat_default/o0.5_d270_t0/attempt1/skill_recording_1.npy'
EXCLUDED = {'o0.5_d270_t0', 'o1.5_d0_t0'}


def pushes(episode):
    groups = []
    for row in episode['trace']:
        if 'compliant' not in row:
            continue
        if not groups or row['compliant']['update'] <= groups[-1][-1]['compliant']['update']:
            groups.append([])
        groups[-1].append(row)
    if not groups:
        raise ValueError('missing compliant samples')
    return groups


def replay(rows, mode):
    if mode not in ('commands', 'recorded_motion'):
        raise ValueError(mode)
    first = rows[0]['compliant']
    c = CI.Controller(CI.Gains(force_schedule="constant"), initial_depth_mm=first['tip_depth_est_mm'])
    onset = latch = terminal = None
    peak = 0.
    saved_progress = [(0., 0.)]
    for row in rows:
        old = row['compliant']
        if mode == 'recorded_motion':
            c.cum_xy = np.array(old['cum_lateral_mm']) - old['d_lateral_mm']
            c.cum_rv = np.array(old['cum_rotvec_deg']) - old['d_rotvec_deg']
            c.cum_axial_mm = old['cum_axial_into_mm'] - old['d_axial_into_mm']
            # rim_schedule will append the current pre-update position itself.
            c.rim_progress = saved_progress.copy()
            saved_progress.append((c.t + c.g.period_s, c.cum_axial_mm))
            saved_progress = [p for p in saved_progress
                              if c.t + c.g.period_s - p[0] <= c.g.rim_window_s + 1e-9]
        for _ in range(c.g.substeps):
            c.observe(old['f_filt_N'], old['m_filt_Nmm'])
        cmd = c.command()
        peak = max(peak, cmd['saturated_evidence_s'])
        if onset is None and cmd['saturation_confidence'] > .5:
            onset = cmd['t_s']
        if latch is None and cmd['unloading']:
            latch = cmd['t_s']
        if terminal is None and cmd['event'] == 'saturated_misalign':
            terminal = dict(t_s=cmd['t_s'], filtered_axial_N=cmd['f_filt_N'][2],
                            filtered_lateral_N=cmd['lateral_force_N'])
    return dict(evidence_onset_s=onset, latch_s=latch,
                onset_to_latch_s=None if latch is None or onset is None else latch-onset,
                axial_unload_on_saved_inputs=terminal, peak_evidence_s=peak,
                end_s=cmd['t_s'])


def evaluate(path):
    episode = np.load(path, allow_pickle=True)[0]
    return dict(path=str(path), pushes=[{mode: replay(rows, mode)
                                       for mode in ('commands', 'recorded_motion')}
                                      for rows in pushes(episode)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    healthy = {}
    for selected in sorted((RUNS / 's1e_compliant/dhat_default').glob('*/selected_attempt.json')):
        name = selected.parent.name
        if name in EXCLUDED:
            continue
        attempt = json.loads(selected.read_text())['attempt']
        path = selected.parent / f'attempt{attempt}' / 'skill_recording_1.npy'
        healthy[name] = evaluate(path)
    if not healthy:
        raise ValueError('no healthy selected runs')
    result = dict(note=__doc__, failed=evaluate(FAILED), healthy=healthy)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    bad = result['failed']['pushes'][0]['recorded_motion']
    assert bad['latch_s'] is not None and bad['onset_to_latch_s'] <= 10., bad
    for name, run in healthy.items():
        for push in run['pushes']:
            assert all(r['latch_s'] is None for r in push.values()), (name, push)
    print(json.dumps(dict(failed=result['failed']['pushes'], healthy={
        name: run['pushes'] for name, run in healthy.items()}), indent=2))


if __name__ == '__main__':
    main()
