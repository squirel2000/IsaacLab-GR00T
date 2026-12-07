"""CPU-only first-push replay; reads saved rows, never imports the simulator.

Already-filtered saved wrenches are held for six observations (filtered again,
as in S1E). New commands accumulate independently. Contacts cannot respond to
these commands: report detection and unload initiation, never claim unloading
or correction success from this fixed-input replay.
"""
import json
from pathlib import Path

import numpy as np

try:
    from . import compliant_insert as CI
except ImportError:
    import compliant_insert as CI

BASE = Path(__file__).resolve().parents[1]
GRID = BASE / 'var/hdmi_gates/skill/s1b_runs/s1e_compliant/dhat_default'
CONDITIONS = ('o0.5_d270_t0', 'o1.5_d0_t0')


def first_push(episode):
    rows = []
    for row in episode['trace']:
        if 'compliant' not in row:
            continue
        if rows and row['compliant']['update'] <= rows[-1]['compliant']['update']:
            break
        rows.append(row)
    if not rows:
        raise ValueError('missing first compliant push')
    return rows


def replay(rows):
    first = rows[0]['compliant']
    ctrl = CI.Controller(CI.Gains(force_schedule="constant"), initial_depth_mm=first['tip_depth_est_mm'])
    detected = None
    for row in rows:
        old = row['compliant']
        for _ in range(ctrl.g.substeps):
            ctrl.observe(old['f_filt_N'], old['m_filt_Nmm'])
        cmd = ctrl.command()
        if detected is None and (cmd['unloading'] or cmd['terminal']):
            detected = dict(event='saturated_misalign_pending_unload' if cmd['unloading'] else cmd['event'],
                            t_s=cmd['t_s'], saved_step=row['step'],
                            saved_clearance_mm=-row['truth_min_tip_depth_mm'],
                            saved_centroid_depth_mm=row['truth_depth_mm'],
                            replay_depth_est_mm=cmd['tip_depth_est_mm'])
        if cmd['terminal']:
            break
    return dict(detection=detected, end_event=cmd['event'], end_t_s=cmd['t_s'],
                terminal=cmd['terminal'], final_force_reference_N=cmd['force_reference_N'],
                note='Fixed-input timing only; saved contacts do not respond to new commands.')


def saved_evidence(rows):
    """Reconstruct the OLD rim factors from its logged inputs, for cause audit."""
    g = CI.Gains(force_schedule="constant")
    def snapshot(row):
        c = row['compliant']
        f, m, xy = np.array(c['f_filt_N']), np.array(c['m_filt_Nmm']), np.array(c['cum_lateral_mm'])
        def ramp(x):
            u = float(np.clip(x, 0., 1.))
            return u * u * (3. - 2. * u)
        # Logs carry post-update cumulative XY, whereas the old rim scheduler
        # used pre-update XY. Subtract the logged delta for its exact factor.
        xy -= c['d_lateral_mm']
        return dict(t_s=c['t_s'], saved_step=row['step'], force_N=f.tolist(),
                    moment_xy_Nmm=float(np.linalg.norm(m[:2])), depth_est_mm=c['tip_depth_est_mm'],
                    clearance_mm=-row['truth_min_tip_depth_mm'], centroid_depth_mm=row['truth_depth_mm'],
                    advance_mm=c['rim_window_advance_mm'], old_confidence=c['rim_confidence'],
                    near_force=ramp(1. - abs(f[2] - g.f_ref_n) / g.rim_force_band_n),
                    no_progress=ramp(1. - c['rim_window_advance_mm'] / g.rim_progress_mm),
                    at_rim=ramp((g.rim_depth_mm - c['tip_depth_est_mm']) / (.5 * g.rim_depth_mm)),
                    lateral=ramp((np.linalg.norm(xy) / g.lat_total_cap_mm - .8) / .2) *
                            ramp(np.dot(f[:2], xy) / (g.lat_total_cap_mm * max(g.lat_deadband_n, .05))),
                    eccentric=ramp((np.linalg.norm(m[:2]) - g.rim_moment_nmm) / g.rim_moment_nmm))
    result = dict(first_push_updates=len(rows), old_elapsed_s=rows[-1]['compliant']['t_s'],
                  samples=[snapshot(min(rows, key=lambda r: abs(r['compliant']['t_s'] - t)))
                           for t in (1., 2., 3.)])
    for key, cap in [('cum_lateral_mm', g.lat_total_cap_mm), ('cum_rotvec_deg', g.rot_total_cap_deg)]:
        hit = next((r for r in rows if np.linalg.norm(r['compliant'][key]) >= cap - 1e-9), None)
        result['first_' + key + '_cap'] = snapshot(hit) if hit else None
    return result


def main():
    result = {}
    for name in CONDITIONS:
        paths = list((GRID / name / 'attempt1').glob('g2b_*.npy'))
        if len(paths) != 1:
            raise ValueError(f'{name}: expected exactly one saved episode')
        episode = np.load(paths[0], allow_pickle=True)[0]
        rows = first_push(episode)
        result[name] = dict(replay=replay(rows), saved_evidence=saved_evidence(rows))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
