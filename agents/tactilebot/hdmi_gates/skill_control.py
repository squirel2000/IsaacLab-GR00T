"""CPU-only timing and matched free-air residual accounting (no Isaac imports)."""
import json
from pathlib import Path

import numpy as np

try:
    from . import skill_verify as SV
except ImportError:
    import skill_verify as SV


def elapsed(rows, dt):
    """Pre-push snapshot through final residual row; excludes grasp/setup."""
    seconds = (int(rows[-1]['step']) - int(rows[0]['step'])) * dt
    if not np.isfinite(seconds) or seconds <= 0:
        raise ValueError('reference needs a positive physics-step duration')
    return float(seconds)


def reference_seconds(path):
    """Read one episode from results.json; old results use the sibling checkpoint.

    Never mistake wall runtime or absolute simulator time for episode duration.
    Reject ambiguous multi-episode files rather than silently choosing a condition.
    """
    path = Path(path)
    results = json.loads(path.read_text())
    episodes = [e for r in results for e in r.get('episodes', [])]
    if len(results) != 1 or len(episodes) != 1 or results[0].get('status') != 'ok':
        raise ValueError('control reference needs exactly one completed episode')
    value = episodes[0].get('elapsed_sim_s', episodes[0].get('verdict', {}).get('elapsed_sim_s'))
    if value is None:
        files = list(path.parent.glob('skill_recording_*.npy'))
        if len(files) != 1:
            raise ValueError('reference has no elapsed_sim_s or unique sibling checkpoint')
        saved = np.load(files[0], allow_pickle=True)
        if len(saved) != 1 or not saved[0].get('collection_complete'):
            raise ValueError('incomplete reference checkpoint')
        rows = saved[0]['trace']
        # Old Recorder rows store absolute physics time alongside step.
        dt = (rows[-1]['time_s'] - rows[0]['time_s']) / (rows[-1]['step'] - rows[0]['step'])
        value = elapsed(rows, dt)
    value = float(value)
    if not np.isfinite(value) or value < .3:
        raise ValueError('control reference duration must be finite and >= 0.3 s')
    return value


def hold_steps(seconds, dt):
    if not np.isfinite(seconds) or seconds < .3 or not np.isfinite(dt) or dt <= 0:
        raise ValueError('hold needs finite duration >= 0.3 s and positive dt')
    return int(np.ceil(seconds / dt - 1e-9))


def check_clearance(min_tip_depth_mm):
    """Geometry guard for this oracle control experiment, never insertion law."""
    if not np.isfinite(min_tip_depth_mm) or min_tip_depth_mm > -3.:
        raise RuntimeError('free-air control violated >= 3 mm socket clearance')


def no_contact_metrics(rows):
    """Require >=3 mm clearance everywhere and <=0.5 N except isolated motion spikes.

    Only named setup-motion phases qualify. Immediate recorded neighbours must
    be finite and unloaded (the first row needs its next neighbour). Hold and
    unknown phases are always checked, including single-sample force spikes.
    Exclusions affect force evidence only, never geometry or residual baselines.
    """
    for row in rows:
        check_clearance(row['truth_min_tip_depth_mm'])
    forces = [float(r['truth_force_N']) for r in rows]
    unloaded = [bool(np.isfinite(f) and f <= .5) for f in forces]
    motion = {'skill_start_translate', 'skill_start_rotate', 'skill_start_recenter'}
    excluded = []
    for i, row in enumerate(rows):
        if (np.isfinite(forces[i]) and forces[i] > .5 and row.get('phase') in motion
                and i + 1 < len(rows) and unloaded[i + 1]
                and (i == 0 or unloaded[i - 1])):
            excluded.append(dict(row_index=i, step=int(row['step']), phase=row['phase'],
                                 truth_force_N=forces[i],
                                 reason='isolated motion-phase force transient; adjacent rows <=0.5 N'))
    excluded_indices = {r['row_index'] for r in excluded}
    return dict(control_no_contact=all(ok or i in excluded_indices for i, ok in enumerate(unloaded)),
                control_clearance_valid=True,
                control_force_method='<=0.5 N on every row except isolated named setup-motion transients; geometry checked on all rows',
                control_force_excluded_rows=excluded,
                control_force_checked_rows=len(rows) - len(excluded))


def hold_summary(rows, dt, requested_s):
    """Identical baseline (first pre-motion row) and SO(3)/offset residuals."""
    actual = elapsed(rows, dt)
    if abs(actual - hold_steps(requested_s, dt) * dt) > dt * 1e-6:
        raise ValueError('control did not reach the matched duration')
    contact = no_contact_metrics(rows)
    data = SV.withdraw_residual_metrics(rows[0], rows[-1], actual)
    data.update(elapsed_sim_s=actual, control_requested_s=float(requested_s),
                baseline_step=int(rows[0]['step']), residual_end_step=int(rows[-1]['step']),
                control_min_clearance_mm=float(min(-r['truth_min_tip_depth_mm'] for r in rows)),
                **contact)
    data['control_valid'] = data['control_no_contact'] and data['withdraw_residual_valid']
    return data
