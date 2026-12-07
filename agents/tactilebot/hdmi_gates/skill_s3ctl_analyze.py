"""CPU-only S3 matched controls: python -m hdmi_gates.skill_s3ctl_analyze ROOT.

ROOT contains manifest.json and data/{insertion,control}/EPISODE_ID. Like S3,
the insertion gate uses loaded rows (sum of gel forces >=2 N) before the
terminal boundary. Each insertion delta is corrected by the free-air delta
at the same elapsed physics time, using SO(3) Slerp and linear translation.
The post-withdraw gate uses the final matched residual. Both angles <=0.2 deg
are required; axial displacement is reported, with no additional axial gate.
No endpoint extrapolation, scalar-angle subtraction, or invalid-pair passes.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

try:
    from . import skill_control as SC
    from . import skill_verify as SV
except ImportError:
    import skill_control as SC
    import skill_verify as SV


def load_episode(directory):
    results = json.loads((directory / 'results.json').read_text())
    files = list(directory.glob('g2b_*.npy'))
    if len(files) != 1 or len(results) != 1 or results[0]['status'] != 'ok':
        raise ValueError(f'incomplete/ambiguous results: {directory}')
    saved = np.load(files[0], allow_pickle=True)
    if len(saved) != 1 or not saved[0].get('collection_complete'):
        raise ValueError(f'incomplete checkpoint: {directory}')
    episode = saved[0]
    if len(results[0]['episodes']) != 1 or results[0]['episodes'][0]['outcome'] != episode['outcome']:
        raise ValueError(f'result/checkpoint mismatch: {directory}')
    return episode


def series(episode):
    rows = episode['trace']
    steps = np.array([r['step'] for r in rows], dtype=float)
    times = np.array([r['time_s'] for r in rows], dtype=float)
    if len(rows) < 2 or not np.all(np.diff(steps) > 0):
        raise ValueError('need increasing physics steps')
    if not np.allclose(times - times[0], (steps - steps[0]) / 120, atol=1e-8, rtol=0):
        raise ValueError('unexpected physics clock')
    rotations = np.array([SV.rotation(r['truth_inhand_rotvec_deg']) for r in rows])
    offsets = np.array([r['truth_inhand_offset_mm'] for r in rows], dtype=float)
    if not np.isfinite(rotations).all() or not np.isfinite(offsets).all():
        raise ValueError('nonfinite geometry')
    return (steps - steps[0]) / 120, rotations[0].T @ rotations, offsets - offsets[0]


def residual(episode):
    rows = episode['trace']
    hold = episode.get('residual_out_hold_s', episode['verdict'].get('residual_out_hold_s', 0))
    return SV.withdraw_residual_metrics(rows[0], rows[-1], hold)


def analyze_pair(insertion, control):
    if insertion['seed'] != control['seed'] or not control.get('control_hold'):
        raise ValueError('not a matched control seed')
    ti, ri, pi = series(insertion)
    tc, rc, pc = series(control)
    raw_i, raw_c = residual(insertion), residual(control)
    # Control rounds the requested duration upwards to a physics step.
    duration_valid = bool(0 <= tc[-1] - ti[-1] <= 1 / 120 + 1e-8)
    try:
        contact = SC.no_contact_metrics(control['trace'])
    except RuntimeError as exc:
        contact = dict(control_no_contact=False, error=str(exc))
    valid = bool(duration_valid and raw_i['withdraw_residual_valid']
                 and raw_c['withdraw_residual_valid'] and contact['control_no_contact'])
    result = dict(seed=insertion['seed'], outcome=insertion['outcome'],
                  insertion_withdraw_residual=raw_i, control_residual=raw_c,
                  duration_valid=duration_valid, control_no_contact=contact['control_no_contact'],
                  control_validation_error=contact.get('error'),
                  pair_valid=valid, rotation_pass=None, post_withdraw_pass=None, gate_pass=None,
                  insertion_raw_residual_pass=bool(raw_i['residual_inhand_rot_out_deg'] <= .2)
                  if raw_i['withdraw_residual_valid'] else None)
    if not duration_valid:
        return result
    # Left-composed correction matches S1: R_ins_delta @ R_ctl_delta.T.
    matched = Slerp(tc, Rotation.from_matrix(rc))(ti).as_matrix()
    corrected = ri @ np.swapaxes(matched, 1, 2)
    angles = np.linalg.norm(Rotation.from_matrix(corrected).as_rotvec(degrees=True), axis=1)
    delta = pi - np.column_stack([np.interp(ti, tc, pc[:, k]) for k in range(3)])
    boundary = insertion.get('terminal_trace_rows', len(ti))
    loaded = np.array([np.linalg.norm(np.asarray(r['Fw_left']) + np.asarray(r['Fw_right'])) >= 2
                       for r in insertion['trace'][:boundary]])
    indices = np.flatnonzero(loaded)
    peak_rotation = float(max(angles[indices])) if len(indices) else None
    peak_axial = float(max(abs(delta[indices, 2]))) if len(indices) else None
    result.update(control_subtracted_rotation_deg=peak_rotation,
                  control_subtracted_peak_abs_axial_mm=peak_axial,
                  control_subtracted_post_withdraw_rotation_deg=float(angles[-1]),
                  control_subtracted_post_withdraw_axial_mm=float(delta[-1, 2]),
                  loaded_rows=len(indices), insertion_elapsed_s=float(ti[-1]),
                  control_elapsed_s=float(tc[-1]))
    if valid and len(indices):
        result.update(rotation_pass=bool(peak_rotation <= .2),
                      post_withdraw_pass=bool(angles[-1] <= .2))
        result['gate_pass'] = result['rotation_pass'] and result['post_withdraw_pass']
    return result


def analyze(root):
    manifest = json.loads((root / 'manifest.json').read_text())
    rows = []
    for episode in sorted(manifest['episodes'], key=lambda e: e['episode_id']):
        eid = episode['episode_id']
        try:
            value = analyze_pair(*(load_episode(root / 'data' / arm / eid)
                                   for arm in ('insertion', 'control')))
            if value['seed'] != episode['seed']:
                raise ValueError('manifest seed mismatch')
            rows.append(dict(episode_id=eid, **value))
        except (OSError, ValueError, RuntimeError, KeyError, IndexError) as exc:
            rows.append(dict(episode_id=eid, seed=episode['seed'], pair_valid=False,
                             gate_pass=None, error=str(exc)))
    metrics = ('control_subtracted_rotation_deg', 'control_subtracted_peak_abs_axial_mm',
               'control_subtracted_post_withdraw_rotation_deg', 'control_subtracted_post_withdraw_axial_mm')
    summary = dict(expected=len(rows), valid_pairs=sum(r['pair_valid'] for r in rows),
                   gate_passes=sum(r.get('gate_pass') is True for r in rows))
    for key in metrics:
        values = [r[key] for r in rows if r['pair_valid'] and r.get(key) is not None]
        summary[key] = dict(n=len(values), median=float(np.median(values)) if values else None,
                            p90=float(np.percentile(values, 90)) if values else None)
    for label, field in [('insertion', 'insertion_withdraw_residual'), ('control', 'control_residual')]:
        for key in ('residual_inhand_rot_out_deg', 'residual_axial_out_mm'):
            values = [r[field][key] for r in rows if r['pair_valid']]
            summary[f'{label}_{key}'] = dict(n=len(values), median=float(np.median(values)) if values else None,
                                            p90=float(np.percentile(values, 90)) if values else None)
    return dict(definition=__doc__, seeds=rows, summary=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--output', type=Path, help='default: ROOT/analysis_s3ctl.json')
    args = parser.parse_args()
    report = analyze(args.root)
    output = args.output or args.root / 'analysis_s3ctl.json'
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    flat = []
    for row in report['seeds']:
        row = dict(row)
        for field in ('insertion_withdraw_residual', 'control_residual'):
            for key, value in row.pop(field, {}).items():
                if not isinstance(value, (list, dict)):
                    row[f'{field}_{key}'] = value
        flat.append(row)
    with output.with_suffix('.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted(set().union(*(r.keys() for r in flat))))
        writer.writeheader()
        writer.writerows(flat)
    print(json.dumps(report['summary'], allow_nan=False))


if __name__ == '__main__':
    main()
