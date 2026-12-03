"""Offline M1-3 calibration. GT labels are read here only, never in runtime decisions.

Usage: python -m openarm_agent calibrate RUN_ROOT --out RUN_ROOT/analysis
Default input is calib_* arms only. --smoke selects smoke_* for harness inspection.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np


LABELS = {'G1': ('holding',), 'G2': ('placed',), 'G3': ('upright',),
          'G4': ('holding',), 'G5': ('placed',), 'G6': ('holding', 'upright', 'placed')}
PRIMARY = {'holding': 'stall_max_rad', 'upright': 'mug_z_top_m', 'placed': 'mug_mat_xy_m'}


def features(row):
    c = row['candidate']
    p = c['proprio']
    perception = c.get('perception') or {}
    objects = perception.get('objects', {})
    mug = objects.get('mug', {})
    mat = objects.get('mug_mat', {})
    gaps = np.asarray(p['gap_rad'], float)
    values = {'stall_max_rad': float(np.max(np.abs(gaps))) if gaps.size else None,
              'grasp_active': float(p['grasp_active']), 'eef_z_m': p['eef_pos_m'][2],
              'closure_z_m': p.get('closure_z_m'),
              'lift_completed': float(p['lift']['completed']) if p.get('lift') else None,
              'mug_z_top_m': mug.get('z_top'), 'mug_radius_m': mug.get('radius'),
              'mug_n_points': mug.get('n_points'), 'mug_ok': float(bool(mug.get('ok'))),
              'mat_z_top_m': mat.get('z_top'), 'mat_n_points': mat.get('n_points'),
              'mug_mat_xy_m': perception.get('mug_mat_xy_m'),
              'mug_z_top_rise_m': perception.get('mug_z_top_rise_m')}
    values.update({'gap_' + n + '_rad': float(v) for n, v in zip(p['joint_names'], gaps)})
    values.update({'joint_pos_' + n + '_rad': float(v)
                   for n, v in zip(p['joint_names'], p.get('joint_pos_rad', []))})
    values.update({'joint_target_' + n + '_rad': float(v)
                   for n, v in zip(p['joint_names'], p.get('joint_targets_rad', []))})
    values.update(eef_x_m=p['eef_pos_m'][0], eef_y_m=p['eef_pos_m'][1],
                  mat_ok=float(bool(mat.get('ok'))), mat_radius_m=mat.get('radius'))
    for prefix, obj in (('mug', mug), ('mat', mat)):
        xy = obj.get('xy')
        for index, axis in enumerate(('x', 'y')):
            values[prefix + '_' + axis + '_m'] = xy[index] if xy is not None else None
    return values


def threshold(values, labels):
    """Midpoint of strict class extrema gap; otherwise diagnostic median midpoint only.

    Overlap and single-class inputs never produce a recommended threshold. No search
    over evaluation seeds or minimum-error tuning. Units follow the named signal.
    """
    a = np.array([v for v, y in zip(values, labels) if v is not None and not y], float)
    b = np.array([v for v, y in zip(values, labels) if v is not None and y], float)
    result = {'negative_n': len(a), 'positive_n': len(b), 'threshold': None,
              'direction': None, 'margin': None, 'separates': False}
    if not len(a) or not len(b):
        result['reason'] = 'missing GT class among valid signals'
        return result
    gap_up, gap_down = float(b.min()-a.max()), float(a.min()-b.max())
    up = gap_up >= gap_down
    result['direction'] = '>=' if up else '<='
    gap = gap_up if up else gap_down
    if gap > 0:
        result.update(threshold=float((b.min()+a.max())/2 if up else (a.min()+b.max())/2),
                      margin=gap/2, separates=True, reason='strict observed class gap; margin is half the gap')
    else:
        result.update(diagnostic_threshold=float((np.median(a)+np.median(b))/2),
                      reason='classes overlap; no separating threshold proposed')
    return result


def confusion(rows, signal, label, proposal):
    counts = Counter(TP=0, FP=0, TN=0, FN=0, abstain_positive=0, abstain_negative=0)
    t = proposal.get('threshold')
    if t is None:
        t = proposal.get('diagnostic_threshold')
    for row in rows:
        x, y = features(row).get(signal), row['gt'][label]
        if x is None or t is None:
            counts['abstain_positive' if y else 'abstain_negative'] += 1
        else:
            pred = x >= t if proposal['direction'] == '>=' else x <= t
            counts[('TP' if y else 'FP') if pred else ('FN' if y else 'TN')] += 1
    return dict(counts)


def load(root, smoke=False):
    files = sorted(Path(root).glob(('smoke_*' if smoke else 'calib_*') + '/verifier/gates.jsonl'))
    if not files:
        raise ValueError('no calibration gate logs found')
    rows = []
    for file in files:
        for line in file.read_text().splitlines():
            row = json.loads(line)
            if row['gate'] not in LABELS:
                raise ValueError('unknown gate')
            if 'gt' in row['candidate']:
                raise ValueError('GT contaminated candidate dictionary')
            rows.append(row)
    return rows, files


def analyze(root, out, smoke=False):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, files = load(root, smoke)
    result = {'source_files': [str(f) for f in files], 'rows': len(rows), 'gates': {},
              'row_grain': 'one gate snapshot; repeated within seed; not independent trial evidence',
              'holding_signal_selection': 'first strictly separating signal in fixed DESIGN anatomical priority: index MCP, thumb CMC pitch, pinky DIP, max stall, perceived top rise' }
    lines = ['# M1-3 offline calibration', '',
        'Calibration evidence only. Strict class gaps use their midpoint with half-gap margin. '
        'Overlapping classes have no recommended threshold; their median-midpoint confusion is diagnostic. '
        'Missing measurements abstain. Repeated rows within a seed are correlated. '
        'Injected-state and unreached final snapshots are explicitly separate from executed decisions. No phase B decisions are implemented.', '',
        '| Gate / label | Signal | Threshold | Margin | Separation | TP | FP | TN | FN | Abstain + / − |',
        '|---|---|---:|---:|---|---:|---:|---:|---:|---:|']
    for gate, labels in LABELS.items():
        group = [r for r in rows if r['gate'] == gate]
        reached = [r for r in group if r['decision_reached']]
        result['gates'][gate] = {'rows': len(group), 'executed_rows': len(reached),
            'snapshot_rows': len(group)-len(reached), 'seeds': len({(r['arm'], r['seed']) for r in group}), 'labels': {}}
        for label in labels:
            fs = [features(r) for r in group]
            names = sorted(set().union(*(f.keys() for f in fs)))
            y = [r['gt'][label] for r in group]
            proposals = {n: threshold([f.get(n) for f in fs], y) for n in names}
            primary = PRIMARY[label]
            if label == 'holding':
                # Predeclared anatomical priority from DESIGN.md; do not rank by accuracy.
                preferred = [n for part in ('index_mcp', 'thumb_cmc_pitch', 'pinky_dip')
                             for n in names if n.startswith('gap_') and part in n.lower()]
                preferred += ['stall_max_rad', 'mug_z_top_rise_m']
                primary = next((n for n in preferred if proposals[n]['separates']), primary)
            proposal = proposals[primary]
            table = confusion(group, primary, label, proposal)
            result['gates'][gate]['labels'][label] = {'primary': primary, 'proposal': proposal,
                'confusion_all': table, 'confusion_executed': confusion(reached, primary, label, proposal),
                'confusion_snapshots': confusion([r for r in group if not r['decision_reached']], primary, label, proposal),
                'by_arm': {arm: confusion([r for r in group if r['arm'] == arm], primary, label, proposal)
                           for arm in sorted({r['arm'] for r in group})}, 'all_signals': proposals,
                'valid_ranges': {n: {str(value): {'n': len(v := [f[n] for f, yy in zip(fs, y) if yy == value and f.get(n) is not None]),
                    'min': min(v) if v else None, 'max': max(v) if v else None} for value in (False, True)} for n in names}}
            t = proposal.get('threshold', None)
            if t is None:
                t = proposal.get('diagnostic_threshold')
            tstr = f"{proposal['direction']} {t:.6g}" if t is not None else 'unavailable'
            margin = f"{proposal['margin']:.6g}" if proposal['margin'] is not None else 'none'
            lines.append(f"| {gate} / {label} | {primary} | {tstr} | {margin} | {'yes' if proposal['separates'] else 'NO'} | "
                         f"{table['TP']} | {table['FP']} | {table['TN']} | {table['FN']} | {table['abstain_positive']} / {table['abstain_negative']} |")
            # Every scalar candidate, including each left joint gap, has its full observed distribution.
            cols = 4
            fig, axes = plt.subplots((len(names)+cols-1)//cols, cols, figsize=(16, 2.5*((len(names)+cols-1)//cols)), squeeze=False)
            for ax, name in zip(axes.flat, names):
                for value, color, marker in [(False, '#b35400', 'x'), (True, '#006c9a', 'o')]:
                    vals = sorted(f[name] for f, yy in zip(fs, y) if yy == value and f.get(name) is not None)
                    if vals:
                        ax.plot(vals, np.arange(1, len(vals)+1)/len(vals), marker=marker, markersize=3,
                                color=color, label=f'GT {value} n={len(vals)}')
                ax.set_title(name, fontsize=8)
                ax.set_ylabel('Empirical CDF', fontsize=8)
                ax.grid(alpha=.2)
                ax.set_ylim(0, 1.05)
                ax.xaxis.set_major_locator(MaxNLocator(4))
                ax.tick_params(axis='x', labelrotation=15, labelsize=7)
                if not ax.get_legend_handles_labels()[0]:
                    ax.text(.5, .5, 'No valid measurements', ha='center', transform=ax.transAxes, fontsize=8)
                if ax.get_legend_handles_labels()[0]:
                    ax.legend(fontsize=6)
                if proposals[name]['threshold'] is not None:
                    ax.axvline(proposals[name]['threshold'], color='black', linestyle='--', linewidth=.8)
            for ax in list(axes.flat)[len(names):]:
                ax.set_visible(False)
            fig.suptitle(f'{gate}: GT {label}; executed decisions + marked calibration snapshots', fontsize=13)
            fig.tight_layout(rect=(0, 0, 1, .975))
            fig.savefig(out / f'{gate}_{label}.png', dpi=130)
            plt.close(fig)
    # DESIGN defines stall after closure and completed lift. Keep this cohort
    # separate from the conservative per-gate tables, which include open-hand snapshots.
    lifted = [r for r in rows if r['gate'] == 'G1' and r['stage'] == 'post_lift' and r['decision_reached']]
    if lifted:
        lifted_features = [features(r) for r in lifted]
        lifted_labels = [r['gt']['holding'] for r in lifted]
        lifted_names = sorted(lifted_features[0])
        lifted_proposals = {n: threshold([f.get(n) for f in lifted_features], lifted_labels) for n in lifted_names}
        preferred = [n for part in ('index_mcp', 'thumb_cmc_pitch', 'pinky_dip')
                     for n in lifted_names if n.startswith('gap_') and part in n.lower()]
        preferred += ['stall_max_rad', 'mug_z_top_rise_m']
        signal = next((n for n in preferred if lifted_proposals[n]['separates']), 'stall_max_rad')
        proposal = lifted_proposals[signal]
        counts = confusion(lifted, signal, 'holding', proposal)
        rise_proposal = lifted_proposals['mug_z_top_rise_m']
        rise_counts = confusion(lifted, 'mug_z_top_rise_m', 'holding', rise_proposal)
        result['postlift_holding'] = {'rows': len(lifted), 'primary': signal, 'proposal': proposal,
            'confusion': counts, 'all_signals': lifted_proposals,
            'perception_rise': {'proposal': rise_proposal, 'confusion': rise_counts},
            'by_arm': {arm: confusion([r for r in lifted if r['arm'] == arm], signal, 'holding', proposal)
                       for arm in sorted({r['arm'] for r in lifted})}}
        t = proposal['threshold'] if proposal['threshold'] is not None else proposal.get('diagnostic_threshold')
        cutoff = f"{proposal['direction']} {t:.6g}" if t is not None else 'unavailable'
        lines += ['', '## Holding after completed pick/lift', '',
            'This predeclared DESIGN cohort uses actual G1 post-lift rows only. It excludes initial open-hand '
            'and unreached-final snapshots. The signal priority and strict-gap rule are unchanged. '
            'This is calibration evidence, not a deployed holding verifier.', '',
            '| Rows | Signal | Cutoff | Margin | Separation | TP | FP | TN | FN | Abstain + / - |',
            '|---:|---|---:|---:|---|---:|---:|---:|---:|---:|',
            f"| {len(lifted)} | {signal} | {cutoff} | {proposal['margin']} | {proposal['separates']} | "
            f"{counts['TP']} | {counts['FP']} | {counts['TN']} | {counts['FN']} | {counts['abstain_positive']} / {counts['abstain_negative']} |", '',
            '![Post-lift holding candidates](postlift_holding.png)', '']
        # Report the head-camera alternative explicitly, including unavailable classes.
        lines[-3:] = []  # place its table row before the image paragraph
        if signal != 'mug_z_top_rise_m':
            rise_t = rise_proposal['threshold'] if rise_proposal['threshold'] is not None else rise_proposal.get('diagnostic_threshold')
            rise_cut = f"{rise_proposal['direction']} {rise_t:.6g}" if rise_t is not None else 'unavailable'
            lines += [f"| {len(lifted)} | mug_z_top_rise_m | {rise_cut} | {rise_proposal['margin']} | {rise_proposal['separates']} | "
                      f"{rise_counts['TP']} | {rise_counts['FP']} | {rise_counts['TN']} | {rise_counts['FN']} | {rise_counts['abstain_positive']} / {rise_counts['abstain_negative']} |"]
        totals = lifted_proposals['stall_max_rad']
        lines += ['', f"Head-camera rise is available for {rise_proposal['positive_n']}/{totals['positive_n']} GT-positive and "
                  f"{rise_proposal['negative_n']}/{totals['negative_n']} GT-negative post-lift samples. "
                  f"{rise_proposal['reason']}. Missing captures abstain.", '',
                  '![Post-lift holding candidates](postlift_holding.png)', '']
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))
        for ax, name in zip(axes, (signal, 'mug_z_top_rise_m' if signal != 'mug_z_top_rise_m' else 'stall_max_rad')):
            for value, color, marker in [(False, '#b35400', 'x'), (True, '#006c9a', 'o')]:
                vals = sorted(f[name] for f, yy in zip(lifted_features, lifted_labels) if yy == value and f.get(name) is not None)
                if vals:
                    ax.plot(vals, np.arange(1, len(vals)+1)/len(vals), marker=marker, markersize=3,
                            color=color, label=f'GT {value} n={len(vals)}')
            ax.set_title(name)
            ax.set_ylabel('Empirical CDF')
            ax.set_ylim(0, 1.05)
            ax.grid(alpha=.2)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(fontsize=8)
            else:
                ax.text(.5, .5, 'No valid measurements', ha='center', transform=ax.transAxes)
            if lifted_proposals[name]['threshold'] is not None:
                ax.axvline(lifted_proposals[name]['threshold'], color='black', linestyle='--')
        fig.tight_layout()
        fig.savefig(out / 'postlift_holding.png', dpi=150)
        plt.close(fig)
    lines += ['', '## Gate coverage', '', '| Gate | Executed rows | Calibration snapshot rows | Arm-seed pairs |', '|---|---:|---:|---:|']
    for gate, value in result['gates'].items():
        lines.append(f"| {gate} | {value['executed_rows']} | {value['snapshot_rows']} | {value['seeds']} |")
    lines += ['', '## Distributions', '']
    for gate, labels in LABELS.items():
        for label in labels:
            lines += [f'![{gate} {label} signal distributions]({gate}_{label}.png)', '']
    failed = [f'{g}/{label}' for g, v in result['gates'].items() for label, x in v['labels'].items() if not x['proposal']['separates']]
    lines += ['## Plain-language conclusion', '', ('STOP before phase B: no separating primary threshold for ' + ', '.join(failed) + '.'
              if failed else 'Observed primary signals separate in this calibration sample. Review margins and missingness before phase B.'),
              '', 'The deployed combination must also check grasp activity, completed FK lift, upright state, and hand opening as appropriate. '
              'These one-signal tables do not establish the combined verifier or real-robot performance. '
              'Existing GT-driven recovery bookkeeping remains in phase A and can affect downstream grasp_active; '
              'do not mistake that field for independent validation.']
    (out / 'summary.md').write_text('\n'.join(lines)+'\n')
    (out / 'thresholds.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--a2', action='store_true', help='A2 shapes, AND rules and mat provenance audit')
    args = parser.parse_args()
    if args.a2:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from openarm_agent.diag.m1_3_calib_a2 import analyze as analyze_a2
        analyze_a2(args.root, args.out)
        print(f'A2 analysis: {args.out}')
        return
    result = analyze(args.root, args.out, args.smoke)
    print(f"Analyzed {result['rows']} gate rows; results: {args.out / 'summary.md'}")


if __name__ == '__main__':
    main()
