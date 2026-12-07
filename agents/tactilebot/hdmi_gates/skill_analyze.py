"""Analyze skill episodes: python hdmi_gates/skill_analyze.py OUT [--contact-log OLD_LOG]."""
import argparse
import json
import re
from pathlib import Path
import numpy as np
try:
    from .skill_verify import episode_verdict, min_tip_depth, correction_lowload_metrics
    from .skill_policy import rotation
except ImportError:
    from skill_verify import episode_verdict, min_tip_depth, correction_lowload_metrics
    from skill_policy import rotation


def contact_d_hat(log):
    """Read recorded config rather than assuming today's contact distance for old data."""
    values = {float(v) * 1000 for v in re.findall(r'\[lab\] uipc contact:.*?\bd_hat=([0-9.eE+-]+)', Path(log).read_text())}
    if len(values) != 1:
        raise ValueError(f'{log}: expected one recorded d_hat, got {values}')
    return values.pop()


def correction_change(c):
    a, b = c.get('rotate_before', c['before']), c['after']
    R = rotation(a['truth_inhand_rotvec_deg']).T @ rotation(b['truth_inhand_rotvec_deg'])
    return float(np.rad2deg(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))))


def analyze(out, contact_log=None):
    out = Path(out)
    episodes = []
    for path in sorted(out.rglob('g2b_*.npy')):
        for i, e in enumerate(np.load(path, allow_pickle=True)):
            if e.get('schema') != 'skill-v1':
                continue
            rows = e['trace']
            d_hat, source = e.get('d_hat_mm'), 'episode'
            if d_hat is None:
                d_hat = next((r['truth_d_hat_mm'] for r in rows if r.get('truth_d_hat_mm') is not None), None)
                source = 'trace'
            if d_hat is None:
                log = Path(contact_log) if contact_log else None
                if log is None and e.get('grasp_rot_cmd') is not None and e.get('grip', {}).get('target_N') is not None:
                    log = out.parent / f"{out.name}_s{e['seed']}_r{e['grasp_rot_cmd']:g}_q{e['grip']['target_N']:g}.log"
                if log is not None and log.is_file():
                    d_hat, source = contact_d_hat(log), str(log)
                else:
                    source = 'unavailable'
            policy_rows = rows[:e.get('terminal_trace_rows', len(rows))]
            v = episode_verdict(policy_rows, e['hole_depth_mm'], d_hat)
            changes = [correction_change(c) for c in e['corrections']]
            jams = [r for r in policy_rows if r.get('skill_event') == 'jam']
            edge = [c for c in e['corrections'] if c['kind'] == 'edge']
            lowload = correction_lowload_metrics(policy_rows, e['corrections'])
            whole = [m['whole_loaded_to_unloaded_deg'] for m in lowload]
            lowangles = [m['inhand_lowload_change_deg'] for m in lowload if m['inhand_lowload_available']]
            still_in_hole = e.get('residual_plug_still_in_hole',
                e.get('unloaded_min_tip_depth_mm', min_tip_depth(rows[-1]) if rows else -1.) > 0.)
            p0 = policy_rows[0]['truth_inhand_offset_mm'][2] if policy_rows else 0.
            R0 = rotation(policy_rows[0]['truth_inhand_rotvec_deg']) if policy_rows else np.eye(3)
            peak_rot = max((float(np.rad2deg(np.arccos(np.clip(
                (np.trace(R0.T @ rotation(r['truth_inhand_rotvec_deg']))-1)/2, -1, 1))))
                for r in policy_rows), default=0.)
            v.update(oracle=e.get('oracle'), start=e.get('start'),
                     truth_seated=v['seated_new'], seated_confirmed=e.get('seated_confirmed'),
                     outcome_confirmed=('seated' if e['seated_confirmed'] and v['outcome'] != 'cap' else
                                        'unconfirmed' if v['outcome'] == 'seated' else v['outcome'])
                                       if 'seated_confirmed' in e else None,
                     seated_threshold_step=e.get('seated_threshold_step'),
                     confirmation_force_N=e.get('confirmation_force_N'),
                     confirmation_normal_force_N=e.get('confirmation_normal_force_N'),
                     confirmation_hold_duration_s=e.get('confirmation_hold_duration_s'),
                     extra_commanded_travel_mm=e.get('extra_commanded_travel_mm'),
                     final_min_tip_depth_mm=e.get('final_min_tip_depth_mm', v['final_min_tip_depth_mm']),
                     residual_axial_mm=e.get('residual_axial_mm'), unload_force_N=e.get('unload_force_N'),
                     residual_axial_out_mm=e.get('residual_axial_out_mm'),
                     residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
                     residual_out_force_N=e.get('residual_out_force_N'),
                     residual_out_min_tip_depth_mm=e.get('residual_out_min_tip_depth_mm'),
                     residual_out_step=e.get('residual_out_step'), residual_out_hold_s=e.get('residual_out_hold_s'),
                     withdraw_residual_valid=e.get('withdraw_residual_valid'),
                     withdraw_provisional_accepted=e.get('withdraw_provisional_accepted'),
                     withdraw_residual_outcome=e.get('withdraw_residual_outcome'),
                     withdraw_clear_hold_cycles=e.get('withdraw_clear_hold_cycles'),
                     loaded_peak_inhand_deg=e.get('loaded_peak_inhand_deg', peak_rot),
                     unloaded=e.get('unloaded'), residual_plug_still_in_hole=still_in_hole,
                     residual_axial_note=('Measured with plug still in hole; confounded by hole friction.' if still_in_hole else
                                          'Tip is above slot at residual measurement; not uniquely identified permanent sliding.'),
                     peak_axial_offset_mm=max((abs(r['truth_inhand_offset_mm'][2]-p0) for r in policy_rows), default=0.),
                     edge_corrections=len(edge), in_hole_corrections=len(e['corrections'])-len(edge),
                     max_inhand_rotation_per_correction_deg=(max(lowangles) if lowangles else None if lowload else 0.),
                     max_whole_loaded_to_unloaded_deg=max(whole, default=0.),
                     inhand_lowload_all_accepted=all(m['inhand_lowload_accepted'] for m in lowload),
                     corrections_lowload_metrics=lowload,
                     edge_correction_errors=[dict(before_offset_xy_mm=c['before'].get('truth_tip_offset_xy_mm'),
                          after_offset_xy_mm=c['after'].get('truth_tip_offset_xy_mm'),
                          before_tilt_deg=c['before']['truth_rel_tilt_deg'], after_tilt_deg=c['after']['truth_rel_tilt_deg'],
                          **c.get('inhand_change', {}), lift_clear=c.get('lift_clear'),
                          rotation_only_change=c.get('rotation_only_change'), **m)
                          for c,m in zip(e['corrections'],lowload) if c['kind']=='edge'])
            v.update(file=str(path), episode=i, corrections=len(changes), correction_inhand_deg=changes,
                     max_correction_inhand_deg=max(changes, default=0.), d_hat_source=source,
                     min_tip_source='logged' if rows and all('truth_min_tip_depth_mm' in r for r in rows) else
                                    'saved_slot_top_z_minus_plug_min_z' if rows and all(min_tip_depth(r) is not None for r in rows) else 'unavailable',
                     seed=e.get('seed'), grasp_rot_deg=e.get('grasp_rot_cmd'), squeeze_N=e.get('grip', {}).get('target_N'),
                     jam_depth_mm=jams[-1]['truth_depth_mm'] if jams else None,
                     jam_min_tip_depth_mm=min_tip_depth(jams[-1]) if jams else None)
            episodes.append(v)
            print(f"{path.relative_to(out)}:{i} new={v['outcome'] or 'N/A'} legacy={v['outcome_legacy']} "
                  f"tilt={v['max_truth_tilt_deg']} centroid={v['final_depth_mm']} min_tip={v['final_min_tip_depth_mm']} "
                  f"corrections={v['corrections']} slip_axial_mm={v['max_axial_slip_mm']} "
                  f"slip_mm={v['max_slip_mm']} slip_deg={v['max_slip_deg']}")
    # A failed setup is an attempted condition, not an episode silently dropped from rates.
    for path in sorted(out.rglob('results.json')):
        for r in json.loads(path.read_text()):
            if r.get('n_samples', 0) == 0 and (r.get('error') or r.get('status') not in (None, 'ok')):
                episodes.append(dict(file=str(path), outcome='setup_failed', outcome_legacy='setup_failed',
                                     seating_available=True, setup_status=r.get('status', r.get('error')),
                                     seed=r.get('seed'), grasp_rot_deg=r.get('grasp_rot'), squeeze_N=r.get('squeeze_target_N'),
                                     oracle=r.get('oracle'), start=r.get('skill_start'), truth_seated=False,
                                     seated_confirmed=False, outcome_confirmed='setup_failed'))
                print(f"{path.relative_to(out)} setup_failed: {r.get('status', r.get('error'))}")
    known = [e for e in episodes if e['seating_available']]
    rate = sum(e['outcome'] == 'seated' for e in known) / len(known) if known else None
    legacy = sum(e['outcome_legacy'] == 'seated' for e in episodes) / len(episodes) if episodes else 0.
    report = dict(episodes=episodes, success_rate=rate, success_rate_new=rate, success_rate_legacy=legacy,
                  success_rate_confirmed=(sum(e.get('outcome_confirmed') == 'seated' for e in episodes) / len(episodes)
                                          if episodes and any(e.get('seated_confirmed') is not None for e in episodes) else None),
                  attempts=len(episodes), new_definition_available=len(known), new_definition_unavailable=len(episodes)-len(known))
    (out / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(f"success_rate_new={rate if rate is not None else 'N/A'} legacy={legacy:.3f} "
          f"({len(known)}/{len(episodes)} attempts have new-definition evidence)")
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    p.add_argument('--contact-log', type=Path, help='recorded contact config for historical episodes without d_hat metadata')
    a = p.parse_args()
    analyze(a.out, a.contact_log)
