"""Offline R3-F evaluation summaries. Metrics never feed the robot controller."""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

ARMS = ('r3f_base_measure_old', 'r3f_base_measure_new', 'r3f_r2_measure_new', 'r3f_r2_measure_old')
SMOKE = (3425, 3441, 3412, 3445, 3411, 3415, 3422, 3439)


def exact_mcnemar(old, new):
    """Two-sided conditional binomial test on discordant matched outcomes."""
    if set(old) != set(new):
        raise ValueError('paired seed sets differ')
    gained = sum(not old[s] and new[s] for s in old)
    lost = sum(old[s] and not new[s] for s in old)
    n = gained + lost
    p = min(1., 2 * sum(math.comb(n, k) for k in range(min(gained, lost) + 1)) / 2**n) if n else 1.
    return {'gained': gained, 'lost': lost, 'p_exact_two_sided': p, 'pairs': len(old)}


def episode_summary(row):
    repair = row.get('checks', {}).get('repair', {})
    events = repair.get('fix_events', [])
    perception = repair.get('perception_events', [])
    feedback = repair.get('place_feedback', [])
    fallback = [e for e in perception if e['event'] == 'mug_prompt_fallback']
    guards = [e for e in events if e['event'] == 'reach_guard']
    return {'seed': row['seed'], 'success': row['success'], 'error_mm': repair.get('mug_mat_xy_mm'),
            'failure': '' if row['success'] else (repair.get('error') or row.get('reason') or 'task_not_done'),
            'blind_feedback': sum(f['initial_err_mm'] is None for f in feedback),
            'feedback_records': len(feedback), 'retries': sum(f['retried'] for f in feedback),
            'before_after_err_mm': [{'before': f['initial_err_mm'], 'after': f['final_err_mm']} for f in feedback if f['retried']],
            'fallback_attempts': len(fallback), 'fallback_accepted': sum(e['accepted'] for e in fallback),
            'fallback_rejections': dict(Counter(e['rejection'] for e in fallback if not e['accepted'])),
            'extra_captures': sum(e['event'] == 'clear_view_extra_capture' for e in events),
            'clearance_fallback_old': sum(e['event'] == 'clear_view_v2' and e.get('fallback_old', False) for e in events),
            'proprio_lift_triggers': sum(e['event'] == 'proprio_lift' and e['triggered'] for e in events),
            'proprio_lift_failures': sum(e['event'] == 'proprio_lift' and not e['completed'] for e in events),
            'reach_guard_triggers': sum(e['blocked'] for e in guards), 'guard_checks': guards,
            'reach_retries': sum(e['event'] == 'reach_retry' for e in events), 'final': repair.get('final', {})}


def load(root, name):
    path = root / name / 'episodes.jsonl'
    rows = [episode_summary(json.loads(line)) for line in path.read_text().splitlines()] if path.exists() else []
    if len({r['seed'] for r in rows}) != len(rows):
        raise ValueError(f'duplicate seeds in {path}')
    return rows


def table(rows):
    lines = ['| Seed | Success | Mug/mat mm | Blind | Retry | Cup accepted/attempts | Extra capture | Lift | Guard | Failure |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for r in rows:
        lines.append(f"| {r['seed']} | {r['success']} | {r['error_mm']} | {r['blind_feedback']} | {r['retries']} | "
                     f"{r['fallback_accepted']}/{r['fallback_attempts']} | {r['extra_captures']} | {r['proprio_lift_triggers']} | "
                     f"{r['reach_guard_triggers']} | {r['failure']} |")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('--smoke', default='smoke_base_measure_new')
    args = parser.parse_args()
    root = args.root
    smoke = load(root, args.smoke)
    all_rows = {name: load(root, name) for name in ARMS}
    metrics = {}
    for name, rows in all_rows.items():
        errors = [r['error_mm'] for r in rows if r['error_mm'] is not None]
        metrics[name] = {'n': len(rows), 'success': sum(r['success'] for r in rows),
                         'median_mug_mat_xy_mm': float(np.median(errors)) if errors else None,
                         'error_gt16_count': sum(e > 16 for e in errors), 'error_count': len(errors)}
        for field in ('blind_feedback', 'feedback_records', 'retries', 'fallback_attempts', 'fallback_accepted',
                      'extra_captures', 'clearance_fallback_old', 'proprio_lift_triggers', 'proprio_lift_failures',
                      'reach_guard_triggers', 'reach_retries'):
            metrics[name][field] = sum(r[field] for r in rows)
        rejections = Counter()
        for r in rows:
            rejections.update(r['fallback_rejections'])
        metrics[name]['fallback_rejections'] = dict(rejections)
        for field in ('reach_guard_triggers', 'proprio_lift_triggers', 'extra_captures', 'fallback_accepted'):
            metrics[name][field + '_episodes'] = sum(r[field] > 0 for r in rows)
    pairs = {}
    for grasp in ('base', 'r2'):
        old, new = (all_rows[f'r3f_{grasp}_measure_{v}'] for v in ('old', 'new'))
        if len(old) == len(new) == 50:
            if {r['seed'] for r in old} != set(range(3450, 3500)) or {r['seed'] for r in new} != set(range(3450, 3500)):
                raise ValueError('evaluation seed set must be 3450-3499')
            pairs[grasp] = exact_mcnemar({r['seed']: r['success'] for r in old}, {r['seed']: r['success'] for r in new})
    (root / 'metrics.json').write_text(json.dumps({'arms': metrics, 'paired': pairs, 'smoke': smoke, 'episodes': all_rows}, indent=2))
    (root / 'smoke_table.md').write_text(table(smoke))
    output = []
    for name, rows in all_rows.items():
        output.extend(['## ' + name, '', json.dumps(metrics[name], indent=2), '', table(rows)])
    output += ['## Paired McNemar', '', json.dumps(pairs, indent=2)]
    (root / 'eval_tables.md').write_text('\n'.join(output))
    retry_rows = []
    retry_table = ['| Arm | Seed | Before xy mm | After xy mm | Before norm mm | After norm mm |',
                   '|---|---:|---|---|---:|---:|']
    for name, rows in all_rows.items():
        for row in rows:
            for feedback in row['before_after_err_mm']:
                before, after = feedback['before'], feedback['after']
                bn = round(float(np.linalg.norm(before)), 3) if before is not None else None
                an = round(float(np.linalg.norm(after)), 3) if after is not None else None
                retry_rows.append({'arm': name, 'seed': row['seed'], 'before_xy_mm': before,
                                   'after_xy_mm': after, 'before_norm_mm': bn, 'after_norm_mm': an})
                retry_table.append(f"| {name} | {row['seed']} | {before} | {after} | {bn} | {an} |")
    with (root / 'retries.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['arm', 'seed', 'before_xy_mm', 'after_xy_mm', 'before_norm_mm', 'after_norm_mm'])
        writer.writeheader()
        writer.writerows(retry_rows)
    (root / 'retry_table.md').write_text('\n'.join(retry_table) + '\n')
    summary = ['| Arm | Success/n | Median xy mm | >16 mm / measured | Blind / feedback | Retries | Cup accept/attempt | Extra captures | Lift triggers | Guard triggers |',
               '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name, m in metrics.items():
        summary.append(f"| {name} | {m['success']}/{m['n']} | {m['median_mug_mat_xy_mm']} | {m['error_gt16_count']}/{m['error_count']} | "
                       f"{m['blind_feedback']}/{m['feedback_records']} | {m['retries']} | {m['fallback_accepted']}/{m['fallback_attempts']} | "
                       f"{m['extra_captures']} | {m['proprio_lift_triggers']} | {m['reach_guard_triggers']} |")
    (root / 'summary_table.md').write_text('\n'.join(summary) + '\n')


if __name__ == '__main__':
    main()
