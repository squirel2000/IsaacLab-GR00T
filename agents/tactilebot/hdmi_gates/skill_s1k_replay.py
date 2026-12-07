"""CPU open-loop first-push comparison on fixed saved filtered wrenches.

Hold each saved wrench for six observations and filter again (S1I/J convention).
Continue beyond shadow terminals to audit latch timing; no contact response is
predicted. The first-10s metric stops at the saved sequence end if shorter.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import numpy as np
import compliant_insert as CI
from skill_s1i_replay import first_push
from skill_s1j_replay import EXCLUDED, RUNS


def replay(rows, gains):
    first = rows[0]['compliant']
    c = CI.Controller(gains, initial_depth_mm=first['tip_depth_est_mm'])
    events = dict(rim_edge_s=None, saturation_latch_s=None)
    path = 0.
    net = np.zeros(2)
    window = 0.
    for row in rows:
        old = row['compliant']
        for _ in range(gains.substeps):
            c.observe(old['f_filt_N'], old['m_filt_Nmm'])
        cmd = c.command()
        if cmd['t_s'] <= 10. + 1e-8:
            path += np.linalg.norm(cmd['d_rotvec_deg'])
            net += cmd['d_rotvec_deg']
            window = cmd['t_s']
        if events['rim_edge_s'] is None and cmd['rim_evidence_s'] >= gains.rim_hold_s - 1e-9:
            events['rim_edge_s'] = cmd['t_s']
        if events['saturation_latch_s'] is None and cmd['unloading']:
            events['saturation_latch_s'] = cmd['t_s']
    return dict(**events, window_s=window, angular_path_deg=float(path), angular_net_deg=float(np.linalg.norm(net)),
                saved_sequence_s=cmd['t_s'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    paths = {'s1j/o0.5_d270_t0': RUNS/'s1j_compliant/dhat_default/o0.5_d270_t0/attempt1/skill_recording_1.npy'}
    for selected in sorted((RUNS/'s1e_compliant/dhat_default').glob('*/selected_attempt.json')):
        if selected.parent.name in EXCLUDED:
            continue
        attempt = json.loads(selected.read_text())['attempt']
        paths['s1e/'+selected.parent.name] = selected.parent/f'attempt{attempt}/skill_recording_1.npy'
    if len(paths) != 17:
        raise ValueError(f'expected S1J + 16 healthy S1E selections, got {len(paths)}')
    result = dict(note=__doc__, runs={})
    for name, path in paths.items():
        rows = first_push(np.load(path, allow_pickle=True)[0])
        result['runs'][name] = dict(path=str(path), old=replay(rows, replace(CI.Gains(force_schedule="constant"), w_hi_deg_s=.05)),
                                  new=replay(rows, replace(CI.Gains(force_schedule="constant"), w_hi_deg_s=.30)))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result['runs'], indent=2))


if __name__ == '__main__':
    main()
