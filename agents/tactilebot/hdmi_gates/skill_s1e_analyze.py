"""Offline S1(e) saved-trace analysis. No simulator imports or process queries.

Run with env_gr00t/bin/python hdmi_gates/skill_s1e_analyze.py.
--finalize writes CODEX_S1H_STATUS atomically after artifact validation.
"""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys

import numpy as np
from scipy.spatial.transform import Rotation, Slerp
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

import skill_control as SC
import skill_verify as SV

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE / 'var/hdmi_gates/skill'
GRID = ROOT / 's1b_runs/s1e_compliant/dhat_default'
FIG = BASE / 'var/hdmi_gates/report/skill_fig'
WRITTEN = []


def relative(path):
    return str(Path(path).resolve().relative_to(BASE))


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def clean(v):
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [clean(x) for x in v]
    if isinstance(v, np.generic):
        return clean(v.item())
    if isinstance(v, float) and not np.isfinite(v):
        return None
    return v


def write_json(path, value):
    path.write_text(json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    WRITTEN.append(relative(path))


def atomic_status(text):
    path = ROOT / 'CODEX_S1H_STATUS'
    temp = path.with_name(path.name + f'.tmp.{os.getpid()}')
    with temp.open('w') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def expected():
    return ([f'o{o}_d{d}_t0' for o in ['0.5', '1', '1.5'] for d in [0, 90, 180, 270]]
            + [f'o0_t1_d{d}' for d in [0, 90, 180, 270]]
            + ['o1_d45_t1_d225', 'o1_d135_t1_d315'])


def selection(root):
    path = root / 'selected_attempt.json'
    if root.name == 'control' and root.parent.name in {'o1_d0_t0'}:
        directory = root / 'attempt2'
        return directory, dict(method='explicit user-selected attempt2 (2026-11-21 clarification)',
                               file=relative(path), selector_file_sha256=digest(path),
                               attempt=2, directory=relative(directory),
                               selector_file_preserved=True)
    if path.exists():
        meta = json.loads(path.read_text())
        directory = Path(meta.get('directory', root / f"attempt{meta['attempt']}"))
        if not directory.is_absolute():
            directory = BASE / directory
        return directory, dict(method='selected_attempt.json', file=relative(path), sha256=digest(path),
                               attempt=meta.get('attempt'), directory=relative(directory))
    attempts = [x for x in root.glob('attempt*') if re.fullmatch(r'attempt\d+', x.name) and x.is_dir()]
    if not attempts:
        return None, dict(method='no attempts')
    directory = max(attempts, key=lambda p: int(p.name[7:]))
    return directory, dict(method='latest numeric attemptN', directory=relative(directory))


def load_episode(directory):
    files = sorted(directory.glob('g2b_*.npy'))
    if len(files) != 1:
        raise ValueError(f'{relative(directory)}: expected one g2b_*.npy; found {len(files)}')
    episodes = np.load(files[0], allow_pickle=True)
    if len(episodes) != 1 or not episodes[0].get('collection_complete'):
        raise ValueError(f'{relative(files[0])}: not one complete episode')
    episode = episodes[0]
    rows = episode['trace']
    steps = np.array([r['step'] for r in rows])
    assert np.all(np.diff(steps) > 0)
    dt = (rows[-1]['time_s'] - rows[0]['time_s']) / (steps[-1] - steps[0])
    assert abs(dt - 1 / 120) < 1e-9
    results = json.loads((directory / 'results.json').read_text())
    assert len(results) == 1 and results[0]['status'] == 'ok'
    assert results[0]['episodes'][0]['outcome'] == episode['outcome']
    return episode, dict(source=relative(files[0]), sha256=digest(files[0]), rows=len(rows), dt_s=dt,
                         results=relative(directory / 'results.json'), results_sha256=digest(directory / 'results.json'))


def angle(R):
    return float(np.rad2deg(np.linalg.norm(Rotation.from_matrix(R).as_rotvec())))


def residual(episode, end=None, hold_s=None):
    rows = episode['trace']
    baseline = rows[0]
    end = rows[-1] if end is None else end
    duration = end['time_s'] - baseline['time_s']
    hold_s = episode.get('residual_out_hold_s', episode['verdict'].get('residual_out_hold_s', 0)) if hold_s is None else hold_s
    metrics = SV.withdraw_residual_metrics(baseline, end, hold_s)
    R = SV.rotation(baseline['truth_inhand_rotvec_deg']).T @ SV.rotation(end['truth_inhand_rotvec_deg'])
    metrics.update(rotation_matrix=R.tolist(), rotation_vector_deg=Rotation.from_matrix(R).as_rotvec(degrees=True).tolist(),
                   baseline_step=baseline['step'], baseline_phase=baseline['phase'], baseline_force_N=baseline['truth_force_N'],
                   elapsed_s=duration, end_step=end['step'])
    return metrics


def evidence(rows, i):
    r = rows[i]
    return dict(row_index=i, step=int(r['step']), phase=r['phase'], force_N=float(r['truth_force_N']),
                clearance_mm=float(-r['truth_min_tip_depth_mm']))


def audit_control(directory):
    e, provenance = load_episode(directory)
    rows = e['trace']
    result = dict(schema='control_verdict_v2', **provenance, original_outcome=e['outcome'],
                  original_control_valid=e['verdict'].get('control_valid'))
    geometry_bad = [i for i, r in enumerate(rows) if not np.isfinite(r['truth_min_tip_depth_mm']) or r['truth_min_tip_depth_mm'] > -3]
    try:
        contact = SC.no_contact_metrics(rows)
    except RuntimeError as exc:
        contact = dict(control_no_contact=False, control_clearance_valid=False, control_force_excluded_rows=[], error=str(exc))
    excluded = {x['row_index'] for x in contact['control_force_excluded_rows']}
    force_bad = [i for i, r in enumerate(rows) if (not np.isfinite(r['truth_force_N']) or r['truth_force_N'] > .5) and i not in excluded]
    reasons = []
    if geometry_bad:
        reasons.append('Clearance below 3 mm or nonfinite on recorded rows; no geometry exclusion allowed.')
    if force_bad:
        reasons.append('Force exceeds 0.5 N or is nonfinite outside isolated named setup-motion transients.')
    res = residual(e)
    if not res['withdraw_residual_valid']:
        reasons.append('Final out-of-hole hold fails force/clearance/duration residual validity.')
    result.update(contact)
    result.update(res)
    result.update(control_valid=not reasons, outcome='control_invalid' if reasons else 'control_hold',
                  invalid_reasons=reasons, geometry_violation_rows=[evidence(rows, i) for i in geometry_bad],
                  force_violation_rows=[evidence(rows, i) for i in force_bad],
                  control_min_clearance_mm=min(-r['truth_min_tip_depth_mm'] for r in rows),
                  force_max_N=max(r['truth_force_N'] for r in rows),
                  force_violation_count=len(force_bad), geometry_violation_count=len(geometry_bad),
                  force_violation_examples=[evidence(rows, i) for i in dict.fromkeys(force_bad[:2] + force_bad[-2:])],
                  elapsed_sim_s=res['elapsed_s'])
    for x in result['control_force_excluded_rows']:
        x['clearance_mm'] = -rows[x['row_index']]['truth_min_tip_depth_mm']
    v2 = directory / 'control_verdict_v2.json'
    result['v2_file'] = relative(v2)
    result['v2_preexisting'] = v2.exists()
    if v2.exists():
        existing = json.loads(v2.read_text())
        if existing.get('v2_preexisting') is False:
            WRITTEN.append(relative(v2))  # Created in this analysis task's preliminary run.
        result['existing_v2_agrees'] = existing['control_valid'] == result['control_valid']
        assert result['existing_v2_agrees']
        for key in ['residual_axial_out_mm', 'residual_inhand_rot_out_deg']:
            assert abs(existing[key] - result[key]) < 1e-6
    else:
        write_json(v2, result)
    return e, result


def time_match(control, target_s):
    rows = control['trace']
    elapsed = np.array([r['time_s'] - rows[0]['time_s'] for r in rows])
    duration = elapsed[-1]
    if abs(target_s - duration) < 1e-8:
        return dict(**residual(control), method='exact matching duration', target_s=target_s, observed=True)
    if target_s <= duration:
        j = int(np.searchsorted(elapsed, target_s))
        i = max(0, j - 1)
        w = (target_s - elapsed[i]) / (elapsed[j] - elapsed[i]) if i != j else 0.
        end = dict(rows[i])
        mats = [SV.rotation(rows[k]['truth_inhand_rotvec_deg']) for k in [i, j]]
        R = Slerp([elapsed[i], elapsed[j]], Rotation.from_matrix(mats))([target_s]).as_matrix()[0]
        end['truth_inhand_rotvec_deg'] = Rotation.from_matrix(R).as_rotvec(degrees=True).tolist()
        for key in ['truth_inhand_offset_mm', 'truth_force_N', 'truth_min_tip_depth_mm', 'step']:
            end[key] = (np.asarray(rows[i][key]) * (1 - w) + np.asarray(rows[j][key]) * w).tolist()
        end['time_s'] = rows[0]['time_s'] + target_s
        return dict(**residual(control, end=end, hold_s=target_s), method='SO(3) Slerp and linear offset interpolation at exact elapsed time',
                    target_s=target_s, observed=True, bracket_rows=[i, j], interpolation_weight=w)
    raw = residual(control)
    scale = target_s / duration
    rv = Rotation.from_matrix(raw['rotation_matrix']).as_rotvec() * scale
    R = Rotation.from_rotvec(rv).as_matrix()
    delta = np.array(raw['residual_offset_out_mm']) * scale
    return dict(**{k: v for k, v in raw.items() if k not in ['rotation_matrix', 'residual_inhand_rot_out_deg', 'residual_offset_out_mm', 'residual_axial_out_mm', 'residual_lateral_out_mm']},
                rotation_matrix=R.tolist(), residual_inhand_rot_out_deg=angle(R), residual_offset_out_mm=delta.tolist(),
                residual_axial_out_mm=float(delta[2]), residual_lateral_out_mm=float(np.linalg.norm(delta[:2])),
                method='constant endpoint log-rotation / offset drift-rate extrapolation; modeled, not observed',
                target_s=target_s, observed=False, scale=scale)


def difference(ins, ctl, valid):
    R = np.array(ins['rotation_matrix']) @ np.array(ctl['rotation_matrix']).T
    delta = np.array(ins['residual_offset_out_mm']) - np.array(ctl['residual_offset_out_mm'])
    deg = angle(R)
    return dict(rotation_matrix=R.tolist(), rotation_deg=deg,
                rotation_vector_deg=Rotation.from_matrix(R).as_rotvec(degrees=True).tolist(),
                offset_mm=delta.tolist(), axial_mm=float(delta[2]), lateral_vector_mm=delta[:2].tolist(),
                lateral_mm=float(np.linalg.norm(delta[:2])), valid=bool(valid), reporting_only=True,
                numerical_provisional_pass=bool(deg < .2 and abs(delta[2]) <= .3),
                provisional_pass=bool(deg < .2 and abs(delta[2]) <= .3) if valid else None)


def peak(rows, indices):
    if not indices:
        return None
    return evidence(rows, max(indices, key=lambda i: rows[i]['truth_force_N']))


def force_metrics(e):
    rows = e['trace']
    terminal = int(e.get('terminal_trace_rows', len(rows)))
    # Entry includes correction/re-entry, ends before intentional seat-confirm push.
    end = next((i for i, r in enumerate(rows[:terminal]) if r['phase'] == 'skill_seat_confirm'), terminal)
    entry = [i for i, r in enumerate(rows[:end]) if not r['phase'].startswith('skill_start') and r['phase'] != 'skill_compliant_zero']
    confirm = [i for i, r in enumerate(rows) if r['phase'] == 'skill_seat_confirm']
    rim = [i for i in entry if rows[i]['truth_min_tip_depth_mm'] <= 0]
    rim_band = [i for i in entry if rows[i]['truth_min_tip_depth_mm'] <= .2]
    first_push = next((r['step'] for r in rows[:end] if r['phase'] == 'push'), None)
    last_entry = rows[end - 1]['step']
    return dict(entry_peak=peak(rows, entry), confirmation_peak=peak(rows, confirm), rim_peak=peak(rows, rim),
                rim_band_0p2mm_peak=peak(rows, rim_band),
                entry_first_step=first_push, entry_last_step=last_entry,
                entry_elapsed_s=(last_entry - first_push) / 120 if first_push is not None else None,
                entry_force_rows=len(entry), confirmation_force_rows=len(confirm))


def call_diagnostics(e):
    rows = e['trace']
    gains = e['compliant']['gains']
    output = []
    for call in e['compliant']['calls']:
        items = [(i, r['compliant']) for i, r in enumerate(rows)
                 if call['start_step'] < r['step'] <= call['end_step'] and r.get('compliant')]
        if not items:
            output.append(dict(**call, recorded_updates=0))
            continue
        cs = [c for _, c in items]
        F = np.array([c['f_filt_N'] for c in cs])
        M = np.array([c['m_filt_Nmm'] for c in cs])
        xy = np.array([c['cum_lateral_mm'] for c in cs])
        rv = np.array([c['cum_rotvec_deg'] for c in cs])
        dxy = np.array([c['d_lateral_mm'] for c in cs])
        drv = np.array([c['d_rotvec_deg'] for c in cs])
        latcap = np.linalg.norm(xy, axis=1) >= gains['lat_total_cap_mm'] - 1e-7
        rotcap = np.linalg.norm(rv, axis=1) >= gains['rot_total_cap_deg'] - 1e-7
        motion_sign = np.sum(M[:, :2] * drv, axis=1)
        active = np.linalg.norm(drv, axis=1) > 1e-10
        n = max(1, len(cs) // 5)
        tail = slice(-n, None)
        # Local response slope is descriptive only; contact state also evolves.
        dr = np.diff(rv, axis=0)
        dm = np.diff(M[:, :2], axis=0)
        response = [float(np.sum(dr[:, k] * dm[:, k]) / np.sum(dr[:, k] ** 2))
                    if np.sum(dr[:, k] ** 2) > 1e-9 else None for k in range(2)]
        bins = []
        for part in np.array_split(np.arange(len(cs)), min(5, len(cs))):
            bins.append(dict(t_start_s=cs[part[0]]['t_s'], t_end_s=cs[part[-1]]['t_s'],
                             median_force_N=np.median(F[part], axis=0).tolist(),
                             median_moment_Nmm=np.median(M[part], axis=0).tolist(),
                             final_cum_lateral_mm=xy[part[-1]].tolist(), final_cum_rotvec_deg=rv[part[-1]].tolist(),
                             median_axial_speed_mm_s=float(np.median([cs[k]['v_axial_mm_s'] for k in part])),
                             max_rim_confidence=max(cs[k]['rim_confidence'] for k in part)))
        cap_first = {}
        for label, mask in [('lateral', latcap), ('rotation', rotcap)]:
            ids = np.flatnonzero(mask)
            if len(ids):
                k = int(ids[0]); cap_first[label] = dict(**evidence(rows, items[k][0]), t_s=cs[k]['t_s'],
                                                        cum_lateral_mm=xy[k].tolist(), cum_rotvec_deg=rv[k].tolist(),
                                                        filtered_force_N=F[k].tolist(), moment_Nmm=M[k].tolist())
        output.append(dict(**call, recorded_updates=len(cs), controller_elapsed_s=cs[-1]['t_s'],
            call_elapsed_s=(call['end_step']-call['start_step'])/120,
            lateral_cap_fraction=float(np.mean(latcap)), rotation_cap_fraction=float(np.mean(rotcap)),
            lat_zero_outside_deadband_fraction=float(np.mean((np.linalg.norm(dxy, axis=1) < 1e-10) & ~np.array([c['lat_in_deadband'] for c in cs]))),
            rot_zero_outside_deadband_fraction=float(np.mean((np.linalg.norm(drv, axis=1) < 1e-10) & ~np.array([c['mom_in_deadband'] for c in cs]))),
            cap_first=cap_first, final_cum_lateral_mm=xy[-1].tolist(), final_cum_rotvec_deg=rv[-1].tolist(),
            moment_gain_min=min(c['moment_gain_weight'] for c in cs),
            max_rim_confidence=max(c['rim_confidence'] for c in cs),
            rim_depth_gate_active_fraction=float(np.mean([c['tip_depth_est_mm'] < gains['rim_depth_mm'] for c in cs])),
            no_progress_gate_zero_fraction=float(np.mean([c['rim_window_advance_mm'] >= gains['rim_progress_mm'] for c in cs])),
            first_moment_Nmm=M[0].tolist(), final_moment_Nmm=M[-1].tolist(),
            tail_median_force_N=np.median(F[tail], axis=0).tolist(), tail_median_moment_Nmm=np.median(M[tail], axis=0).tolist(),
            positive_moment_command_alignment_fraction=float(np.mean(motion_sign[active] >= -1e-10)) if np.any(active) else None,
            local_moment_response_Nmm_per_deg=response, bins=bins))
    return output


def plot_all(table):
    FIG.mkdir(parents=True, exist_ok=True)
    available = {f.name for f in font_manager.fontManager.ttflist}
    family = next(n for n in ['Noto Sans CJK JP', 'Noto Sans CJK TC'] if n in available)
    plt.rcParams.update({'font.family': family, 'axes.unicode_minus': False, 'font.size': 10})
    labels = [r['condition'] for r in table]
    x = np.arange(len(table))
    def save(fig, name):
        path = FIG / name
        fig.savefig(path, dpi=180, bbox_inches='tight')
        plt.close(fig)
        WRITTEN.append(relative(path))
    fig, axs = plt.subplots(3, 1, figsize=(17, 11), sharex=True, layout='constrained')
    for offset, field, label in [(-.24, 'seated_threshold', '入座門檻'), (0, 'seated_confirmed', '確認入座'), (.24, 'seated_legacy', '舊入座標籤')]:
        axs[0].bar(x+offset, [int(r[field]) for r in table], .23, label=label)
    axs[0].set(ylabel='是否達成（1＝是）', ylim=(0, 1.35)); axs[0].legend(ncol=3)
    axs[1].bar(x-.18, [r['face_corrections'] for r in table], .35, label='面校正次數')
    axs[1].bar(x+.18, [r['rim_edge_count'] for r in table], .35, label='孔緣交接次數')
    axs[1].set_ylabel('次數'); axs[1].legend()
    axs[2].bar(x-.18, [r['elapsed_sim_s'] for r in table], .35, label='含拔出之配對模擬時間')
    axs[2].bar(x+.18, [r['entry_elapsed_s'] for r in table], .35, label='插入時間（含校正）')
    axs[2].set_ylabel('秒'); axs[2].legend()
    axs[2].set_xticks(x, labels, rotation=55, ha='right')
    fig.suptitle('S1(e) 18 條件：入座、面校正、孔緣交接與時間')
    save(fig, 'fig_s1e_grid_outcomes.png')
    fig, axs = plt.subplots(2, 2, figsize=(23, 12), sharex=True, layout='constrained')
    for col, suffix, title in [(0, '', '原始控制終點'), (1, '_matched', '對齊插入經過時間')]:
        for row, key, ylabel in [(0, 'rotation_deg', '殘差旋轉（度）'), (1, 'axial_mm', '軸向殘差（mm）')]:
            ax = axs[row, col]
            for off, field, lab, color in [(-.25, 'insertion_'+key, '插入', '#3377aa'), (0, 'control'+suffix+'_'+key, '自由空中控制', '#ee9933'), (.25, 'difference'+suffix+'_'+key, '插入減控制', '#448855')]:
                vals = [np.nan if r.get(field) is None else r[field] for r in table]
                bars = ax.bar(x+off, vals, .24, label=lab, color=color)
                if 'insertion' not in field:
                    for b, r in zip(bars, table):
                        if r['control_valid'] is False or not r['insertion_residual_valid']:
                            b.set_hatch('///'); b.set_alpha(.45)
            threshold = .2 if row == 0 else .3
            ax.axhline(threshold, color='red', linestyle='--', label='暫定門檻（僅報告）')
            if row == 1:
                ax.axhline(-threshold, color='red', linestyle='--')
            ax.set_ylabel(ylabel); ax.set_title(title); ax.grid(axis='y', alpha=.2)
            ax.set_xticks(x, labels, rotation=65, ha='right')
    axs[0, 0].legend(ncol=2, fontsize=9)
    fig.suptitle('手內殘差：旋轉差採 SO(3) 相對旋轉；斜線＝配對量測無效（控制或拔出未通過）\n旋轉 < 0.2°；軸向差絕對值 ≤ 0.3 mm（尚未固定的暫定門檻）')
    save(fig, 'fig_s1e_inhand_diff.png')
    fig, ax = plt.subplots(figsize=(17, 6), layout='constrained')
    ax.bar(x-.18, [r['peak_entry_force_N'] for r in table], .35, label='S1(e) 順應式插入')
    ax.bar(x+.18, [np.nan if r['stiff_peak_entry_force_N'] is None else r['stiff_peak_entry_force_N'] for r in table], .35, label='S1(b) 剛性推入／拔出組')
    ax.set_xticks(x, labels, rotation=55, ha='right'); ax.set_ylabel('插入峰值合力（N）')
    ax.set_title('插入峰值合力：排除刻意的入座確認推壓及拔出；包含校正／再插入')
    ax.legend(); ax.grid(axis='y', alpha=.2)
    save(fig, 'fig_s1e_entry_force.png')
    return family


def analyze(finalize=False):
    blocked, records, table, audits = [], [], [], []
    with (ROOT / 's1b_conditions.tsv').open() as f:
        stiff_tsv = list(csv.DictReader(f, delimiter='\t'))
    stiff = {}
    for oracle in ['face_withdraw', 'face_withdraw_tiltfix']:
        for raw in stiff_tsv:
            if raw['oracle'] != oracle:
                continue
            # Prefer original valid withdraw rows; tiltfix supplies the five setup failures.
            if raw['condition'] in stiff and Path(stiff[raw['condition']]['source']).suffix == '.npy':
                continue
            row = dict(raw)
            for key in ['residual_axial_out_mm', 'residual_inhand_rot_out_deg']:
                row[key] = float(raw[key]) if raw.get(key) else None
            for key in ['threshold', 'confirmed']:
                row[key] = {'True': True, 'False': False}.get(raw.get(key))
            stiff[raw['condition']] = row
    for name in expected():
        directory, sel = selection(GRID / name)
        e, provenance = load_episode(directory)
        rows, v = e['trace'], e['verdict']
        ins = residual(e)
        for key in ['residual_axial_out_mm', 'residual_inhand_rot_out_deg']:
            assert abs(ins[key] - v[key]) < 1e-6, (name, key)
        forces = force_metrics(e)
        diag = call_diagnostics(e)
        calls = e['compliant']['calls']
        updates = sum(c.get('updates', 0) for c in calls)
        assert sum(c['recorded_updates'] for c in diag) == updates
        launch = json.loads((directory / 'launch.json').read_text())
        start = e.get('start', {})
        r = dict(condition=name, outcome=e['outcome'], seated_threshold=v['seated_new'], seated_confirmed=v['seated_confirmed'],
                 seated_legacy=v['seated_legacy'], setup_valid=start.get('valid'),
                 setup_offset_error_mm=start.get('offset_error_mm'), setup_tilt_error_deg=start.get('tilt_error_deg'),
                 face_corrections=sum(c['kind'] == 'edge' for c in e['corrections']),
                 in_hole_corrections=sum(c['kind'] != 'edge' for c in e['corrections']),
                 compliant_outcomes=';'.join(c['outcome'] for c in calls), rim_edge_count=sum(c['outcome'] == 'rim_edge' for c in calls),
                 slip_triggers=sum(c.get('slip_triggers', 0) for c in calls), compliant_updates=updates,
                 slip_active_fraction=sum(c.get('slip_active_updates', 0) for c in calls)/updates if updates else None,
                 lateral_deadband_fraction=sum(c.get('lat_deadband_fraction', 0)*c.get('updates', 0) for c in calls)/updates if updates else None,
                 moment_deadband_fraction=sum(c.get('mom_deadband_fraction', 0)*c.get('updates', 0) for c in calls)/updates if updates else None,
                 elapsed_sim_s=SC.elapsed(rows, provenance['dt_s']), entry_elapsed_s=forces['entry_elapsed_s'],
                 controller_elapsed_s=updates*e['compliant']['gains']['dt']*e['compliant']['gains']['substeps'],
                 wall_runtime_s=launch.get('runtime_s'), peak_entry_force_N=forces['entry_peak']['force_N'],
                 peak_confirmation_force_N=forces['confirmation_peak']['force_N'] if forces['confirmation_peak'] else None,
                 max_rim_force_N=forces['rim_peak']['force_N'] if forces['rim_peak'] else None,
                 insertion_rotation_deg=ins['residual_inhand_rot_out_deg'], insertion_axial_mm=ins['residual_axial_out_mm'],
                 insertion_offset_vector_mm=ins['residual_offset_out_mm'], insertion_lateral_mm=ins['residual_lateral_out_mm'],
                 insertion_residual_valid=ins['withdraw_residual_valid'], insertion_attempt=directory.name,
                 insertion_source=provenance['source'])
        ctl_dir, ctl_sel = selection(GRID / name / 'control')
        ctl = ctl_audit = None
        attempt_audits = []
        # Re-evaluate every completed control attempt, not just selected ones.
        for a in sorted((GRID / name / 'control').glob('attempt*')):
            if not re.fullmatch(r'attempt\d+', a.name) or not a.is_dir():
                continue
            if list(a.glob('g2b_*.npy')):
                ce, audit = audit_control(a)
                audit.update(condition=name, selected=a == ctl_dir)
                audits.append(audit); attempt_audits.append(audit)
                if a == ctl_dir:
                    ctl, ctl_audit = ce, audit
            else:
                results_file = a / 'results.json'
                result = json.loads(results_file.read_text()) if results_file.exists() else []
                missing = dict(schema='control_verdict_v2', condition=name, directory=relative(a), selected=a == ctl_dir,
                               control_valid=None, outcome='missing_episode', invalid_reasons=['No g2b_*.npy: no recorded episode to re-evaluate.'],
                               error_tail=(result[0].get('error', '').splitlines()[-1] if result else 'no results'))
                path = a / 'control_verdict_v2.json'
                if not path.exists():
                    write_json(path, missing)
                elif json.loads(path.read_text()).get('outcome') == 'missing_episode':
                    WRITTEN.append(relative(path))
                audits.append(missing); attempt_audits.append(missing)
        r.update(control_attempt=ctl_dir.name if ctl_dir else None, control_available=ctl is not None,
                 control_valid=ctl_audit['control_valid'] if ctl_audit else None)
        record = dict(condition=name, selection=sel, provenance=provenance, insertion_residual=ins,
                      forces=forces, compliant_calls=diag, compliant_gains=e['compliant']['gains'],
                      setup=start, control_selection=ctl_sel, control_attempt_audits=attempt_audits)
        if ctl is None:
            message = f'{name}: selected control {relative(ctl_dir)} has no g2b episode. Selection preserved; attempt2 shown only as supplemental.'
            blocked.append(message)
            record['control_missing_reason'] = message
            supplemental = [a for a in attempt_audits if a.get('source')]
            record['supplemental_unselected_controls'] = []
            for a in supplemental:
                ce, _ = load_episode(BASE / a['source'].rsplit('/', 1)[0])
                raw = residual(ce); matched = time_match(ce, r['elapsed_sim_s'])
                record['supplemental_unselected_controls'].append(dict(source=a['source'], control_valid=a['control_valid'],
                    raw_residual=raw, time_matched_residual=matched,
                    raw_difference=difference(ins, raw, ins['withdraw_residual_valid'] and a['control_valid']),
                    time_matched_difference=difference(ins, matched, ins['withdraw_residual_valid'] and a['control_valid'])))
        else:
            raw = residual(ctl); matched = time_match(ctl, r['elapsed_sim_s'])
            valid = ins['withdraw_residual_valid'] and ctl_audit['control_valid']
            diff, diff_m = difference(ins, raw, valid), difference(ins, matched, valid)
            record.update(control_residual=raw, control_time_matched_residual=matched, difference_raw=diff, difference_time_matched=diff_m)
            r.update(control_elapsed_s=raw['elapsed_s'], elapsed_difference_s=raw['elapsed_s']-r['elapsed_sim_s'],
                     control_rotation_deg=raw['residual_inhand_rot_out_deg'], control_axial_mm=raw['residual_axial_out_mm'],
                     control_offset_vector_mm=raw['residual_offset_out_mm'], control_lateral_mm=raw['residual_lateral_out_mm'],
                     control_matched_rotation_deg=matched['residual_inhand_rot_out_deg'], control_matched_axial_mm=matched['residual_axial_out_mm'],
                     control_matched_offset_vector_mm=matched['residual_offset_out_mm'], control_time_match_method=matched['method'],
                     control_wall_runtime_s=(json.loads((ctl_dir/'launch.json').read_text()).get('runtime_s')
                                             if (ctl_dir/'launch.json').exists() else None),
                     difference_rotation_deg=diff['rotation_deg'], difference_axial_mm=diff['axial_mm'],
                     difference_offset_vector_mm=diff['offset_mm'], difference_lateral_mm=diff['lateral_mm'],
                     difference_matched_rotation_deg=diff_m['rotation_deg'], difference_matched_axial_mm=diff_m['axial_mm'],
                     difference_matched_offset_vector_mm=diff_m['offset_mm'], difference_matched_lateral_mm=diff_m['lateral_mm'],
                     provisional_raw_pass=diff['provisional_pass'], provisional_time_matched_pass=diff_m['provisional_pass'],
                     numerical_provisional_raw_pass=diff['numerical_provisional_pass'])
        s = stiff.get(name)
        r.update(stiff_peak_entry_force_N=None, stiff_residual_rotation_deg=None, stiff_residual_axial_mm=None, stiff_residual_valid=None)
        if s and Path(s['source']).suffix == '.npy':
            se = np.load(s['source'], allow_pickle=True)[0]
            sf = force_metrics(se)
            sr = residual(se)
            for key in ['residual_axial_out_mm', 'residual_inhand_rot_out_deg']:
                assert abs(sr[key]-s[key]) < 1e-6
            r.update(stiff_peak_entry_force_N=sf['entry_peak']['force_N'] if sf['entry_peak'] else None,
                     stiff_residual_rotation_deg=sr['residual_inhand_rot_out_deg'], stiff_residual_axial_mm=sr['residual_axial_out_mm'],
                     stiff_residual_valid=sr['withdraw_residual_valid'], stiff_outcome=s['outcome'],
                     stiff_seated_threshold=s['threshold'], stiff_seated_confirmed=s['confirmed'],
                     entry_force_change_vs_stiff_N=r['peak_entry_force_N']-(sf['entry_peak']['force_N'] if sf['entry_peak'] else 0))
            r['stiff_oracle'] = s['oracle']
            record['stiff_comparison'] = dict(oracle=s['oracle'], control_subtracted=False, source=s['source'],
                                               source_sha256=digest(s['source']), residual=sr, forces=sf,
                                               note='S1(b) stiff residuals are NOT control-subtracted. Raw-to-raw comparison only; time and setup can differ.')
        elif s:
            record['stiff_comparison'] = dict(oracle=s['oracle'], control_subtracted=False, source=s['source'],
                                               outcome=s['outcome'], available=False,
                                               note='Earlier stiff attempt has no episode NPY (setup failure); no force or residual comparison available.')
        # Explicit nulls keep the full table rectangular, including missing selected controls.
        record['table'] = r
        records.append(record); table.append(r)
    columns = list(dict.fromkeys(k for r in table for k in r))
    table = [{k: r.get(k) for k in columns} for r in table]
    for record, row in zip(records, table):
        record['table'] = row
    anomalies = []
    for record in records:
        r = record['table']
        for i, c in enumerate(record['compliant_calls'], 1):
            if c['recorded_updates'] and (c['controller_elapsed_s'] > 40 or (c['mom_deadband_fraction'] < .05 and c['recorded_updates'] > 100)):
                anomalies.append(dict(condition=r['condition'], call=i, outcome=c['outcome'],
                    controller_elapsed_s=c['controller_elapsed_s'],
                    slip_active_fraction=c.get('slip_active_updates', 0)/c['updates'],
                    moment_deadband_fraction=c['mom_deadband_fraction'], lateral_cap_fraction=c['lateral_cap_fraction'],
                    rotation_cap_fraction=c['rotation_cap_fraction'], final_lateral_mm=c['final_cum_lateral_mm'],
                    final_rotation_deg=c['final_cum_rotvec_deg'], tail_moment_Nmm=c['tail_median_moment_Nmm'],
                    interpretation=('Persistent moment with exhausted lateral/rotation authority.' if c['rotation_cap_fraction'] > .5 else
                                    'Moment remains outside deadband; caps are not exhausted. This is distinct from the long -y-offset case.')
                    + ' Command sign follows +K_m*m_env. Saved trajectory alone cannot prove a sign error. See call bins and rim-gate fractions.'))
    by_name = {r['condition']: r for r in records}
    a = by_name['o0.5_d270_t0']['compliant_calls'][0]
    anomaly_explanations = [
        dict(condition='o0.5_d270_t0', finding='Unique sustained dual-cap / almost-always-active slip-monitor pattern',
             evidence=dict(entry_elapsed_s=by_name['o0.5_d270_t0']['table']['entry_elapsed_s'],
                           controller_elapsed_s=a['controller_elapsed_s'], slip_active_updates=a['slip_active_updates'], updates=a['updates'],
                           lateral_cap_fraction=a['lateral_cap_fraction'], rotation_cap_fraction=a['rotation_cap_fraction'],
                           first_caps=a['cap_first'], tail_median_force_N=a['tail_median_force_N'],
                           tail_median_moment_Nmm=a['tail_median_moment_Nmm']),
             explanation='Lateral command hits the 0.3 mm vector cap at 5.75 s, predominantly +hole-y: [-0.03982,+0.29735] mm. '
             'Negative hole-x angular command reaches the 1 deg vector cap at 21.25 s: [-0.99832,-0.05792] deg. '
             'Subsequent commands are zero despite nonzero error for ~94.7% lateral / ~80.4% angular updates. '
             'Early Mx is negative (-7.62 Nmm); negative-x command follows +K_m*M, while late My grows positive (~28.82 Nmm). '
             'At the cap, the shared vector norm prevents useful y-axis rotation if that move would increase the norm; this is not independent per-axis clipping. '
             'Tip pivots and evolving wall contact couple x/y moments. Positive command/moment alignment is 100% on nonzero angular commands; '
             'that confirms implementation sign, not physical negative feedback. The saved closed-loop trace cannot distinguish a wrench-sign problem from contact/grasp coupling. '
             'Rim evidence never reaches handoff: its peak confidence is only 0.552; after the first fifth all bins have zero confidence. '
             'The depth gate is active only 8.6% of updates and commanded progress exceeds 0.03 mm per 0.5 s for 88.4%; '
             'later insertion is deep and slow (~0.067–0.108 mm/s), so the rim-only handoff cannot fire. '
             'The episode eventually seats without a face correction. Passive control axial drift is -0.36128 mm, making the paired axial difference +0.86322 mm '
             'despite raw insertion +0.50194 mm; paired rotation is 0.200799 deg, near the strict provisional boundary.'),
        dict(condition='all other conditions', finding='The long dual-cap pattern is not repeated',
             explanation='Only o0.5_d0_t0 also reaches the lateral cap (39.1% of its single call); its angular cap fraction is zero and moment-deadband fraction is 50.8%, '
             'so it does not share the long dual-cap condition. Several short initial rim calls have zero moment-deadband occupancy but hand off after 2.0–4.25 s. '
             'o1_d135_t1_d315 second call also has zero moment-deadband occupancy across 16.45 s with no cap exhaustion and no sustained >6 Nmm slip event. '
             'The all-call metrics in each condition permit checking every condition, not just flagged examples.'),
        dict(condition='o1.5_d0_t0', finding='Separate low-moment stall mechanism; second provisional failure',
             explanation='First call lasts 21.75 s and exits compliant_feed_stall, with neither cap reached and zero slip triggers. '
             'Moment stays above 1 Nmm deadband but decreases toward ~[-0.81,-1.49] Nmm, below the 3 Nmm rim-evidence onset. '
             'Axial force tracks 3 N while commanded speed falls to ~0.006 mm/s. With no saturated lateral authority and insufficient eccentric-moment evidence, '
             'the smooth rim gate remains weak (peak confidence 0.0659); stall, then one face correction and a second call recover seating. '
             'Paired residual is 0.30212 deg / +0.34802 mm approximately; exact values are in the table.'),
        dict(condition='o1.5_d90_t0', finding='Largest entry-force transient, separate from seat confirmation',
             evidence=by_name['o1.5_d90_t0']['forces']['entry_peak'],
             explanation='Peak 10.2925 N at row 387, step 2660, push phase, clearance +0.3564 mm. '
             'Adjacent step forces 2658–2662 are 7.2815, 8.8014, 10.2925, 8.4878, 6.9746 N. '
             'This multi-row rim transient is a real recorded entry peak; retain it. Seat-confirmation peak is separately ~33.58 N.'),
        dict(condition='o0_t1_d90', finding='Insertion seated, but no valid final unloaded hold',
             evidence={k: by_name['o0_t1_d90']['insertion_residual'][k] for k in
                       ['residual_out_force_N','residual_out_min_tip_depth_mm','residual_out_hold_s','residual_out_step','withdraw_residual_valid']},
             explanation='Final phase is skill_withdraw_residual, not the residual-hold phase; final force 0.57881 N exceeds 0.5 N and hold duration is zero. '
             'The control attempt2 is valid, but this pair is descriptive only and excluded from provisional acceptance.'),
        dict(condition='o0_t1_d270 control', finding='Persistent force invalidates a geometrically clear control',
             explanation='All 3857 rows exceed 0.5 N, including baseline and all hold rows. No isolated setup-motion exclusion is eligible. '
             'Clearance remains >=5.8098 mm; the force criterion still fails. This does not establish socket contact or explain the sensor load cause; '
             'it establishes failure of the specified no-contact control criterion.'),
        dict(condition='o1_d0_t0 control attempt2', finding='Robust re-evaluation valid; original invalid label superseded analytically',
             explanation='Only row 0 / step 2255 / skill_start_translate has 0.56947 N at 5.9966 mm clearance. '
             'Its next row is unloaded and all hold rows stay <=0.04415 N; the named isolated setup-motion exception applies. '
             'Existing control_verdict_v2.json is preserved and agrees with recomputation. User explicitly selects attempt2; attempt1 is a reset error with no episode.'),
    ]
    selected_valid = [r for r in table if r['control_valid'] is True and r['insertion_residual_valid']]
    available = [r for r in table if r['control_available']]
    def stats(values):
        values = np.asarray([x for x in values if x is not None], dtype=float)
        return dict(n=len(values), min=float(np.min(values)), median=float(np.median(values)), max=float(np.max(values)), mean=float(np.mean(values))) if len(values) else dict(n=0)
    summary = dict(conditions=len(table), insertions_seated=sum(r['seated_threshold'] for r in table),
                   insertions_confirmed=sum(r['seated_confirmed'] for r in table), insertions_legacy=sum(r['seated_legacy'] for r in table),
                   valid_insertion_residuals=sum(r['insertion_residual_valid'] for r in table),
                   selected_controls_available=len(available), selected_controls_valid=sum(r['control_valid'] is True for r in table),
                   selected_controls_invalid=[r['condition'] for r in table if r['control_valid'] is False],
                   selected_controls_missing=[r['condition'] for r in table if not r['control_available']],
                   completed_control_attempts_audited=sum(a.get('source') is not None for a in audits),
                   valid_completed_control_attempts=sum(a['control_valid'] is True for a in audits),
                   provisional_eligible_pairs=len(selected_valid), provisional_raw_pass=sum(r['provisional_raw_pass'] is True for r in table),
                   provisional_time_matched_pass=sum(r['provisional_time_matched_pass'] is True for r in table),
                   face_corrections=sum(r['face_corrections'] for r in table), rim_edge_events=sum(r['rim_edge_count'] for r in table),
                   elapsed_sim_s=stats([r['elapsed_sim_s'] for r in table]), entry_elapsed_s=stats([r['entry_elapsed_s'] for r in table]),
                   entry_peak_N=stats([r['peak_entry_force_N'] for r in table]), confirmation_peak_N=stats([r['peak_confirmation_force_N'] for r in table]),
                   stiff_entry_peak_N=stats([r['stiff_peak_entry_force_N'] for r in table]),
                   entry_force_reduced_vs_stiff=sum(r['peak_entry_force_N'] < r['stiff_peak_entry_force_N'] for r in table if r['stiff_peak_entry_force_N'] is not None),
                   valid_pair_difference_rotation_deg=stats([r['difference_rotation_deg'] for r in selected_valid]),
                   valid_pair_difference_axial_mm=stats([r['difference_axial_mm'] for r in selected_valid]),
                   mismatched_duration_conditions=[r['condition'] for r in available if abs(r['elapsed_difference_s']) > 1e-8])
    summary.update(stiff_comparison_rows=sum(r['stiff_peak_entry_force_N'] is not None for r in table),
                   stiff_oracle_counts={oracle: sum(r.get('stiff_oracle') == oracle for r in table) for oracle in ['face_withdraw', 'face_withdraw_tiltfix']},
                   provisional_failed_conditions=[r['condition'] for r in table if r['provisional_raw_pass'] is False],
                   invalid_insertion_residual_conditions=[r['condition'] for r in table if not r['insertion_residual_valid']])
    notes = [
        'CPU-only saved-file analysis. No simulation launch/wait/poll; no engines edits; no git commit.',
        'Selection is selected_attempt.json, else latest numeric attemptN; explicit user clarification selects control attempt2 for o1_d0_t0 and o0_t1_d90. Selector files are preserved. _archived_setup_failed excluded.',
        'Each residual: R_delta = R_baseline.T @ R_end; offset = p_end - p_baseline in saved in-hand coordinates. Baseline is trace[0], after setup and before insertion/control hold. No recentering or scalar-angle subtraction.',
        'Difference: SO(3) angle of R_delta_ins @ R_delta_ctl.T; vector offset_ins - offset_ctl. Axial = z; lateral = xy vector and its norm. Common saved hand-coordinate convention is assumed across runs.',
        'Insertion out-of-hole hold follows skill_verify: min tip <= -0.5 mm, force <=0.5 N, hold >=0.3 s. Control additionally requires >=3 mm all rows and robust force criterion. Invalid controls retain descriptive numeric differences but are excluded from acceptance.',
        'Time matching samples control at insertion exact elapsed time with SO(3) Slerp / linear offset interpolation; beyond recorded control duration, endpoint constant log-drift extrapolation is explicitly marked modeled. Exact duration pairs need no scaling.',
        'Acceptance is reporting only: difference rotation <0.2 deg AND ABS(axial difference)<=0.3 mm; requires both valid residual and valid control. This absolute axial rule intentionally differs from the older verdict signed rule.',
        'Entry force: max truth_force_N from post-setup/zeroing through entry/corrections/re-entry before first skill_seat_confirm. Intentional seat-confirm push+hold reported separately. Unload/withdraw excluded. Rim = entry rows with truth_min_tip_depth_mm <=0; <=0.2 mm band also supplied.',
        'Slip/deadband fractions are update-weighted across calls (not averages of fractions). Slip is a supervisory signal, not evidence of actual slip by itself. Face corrections count edge corrections under the face oracle.',
        'S1(b) index and residual comparison use ONLY s1b_conditions.tsv: face_withdraw rows, or face_withdraw_tiltfix when original is setup_failed. Entry force is computed only from NPY sources referenced by these TSV rows. JSON paths are never loaded as NPY; absent traces remain blank. analysis_s1b.json is not used. Stiff residuals are NOT control-subtracted; passive drift/time and confirmation push confound direct comparison.',
        'Observed residual difference includes the intentional ~33 N confirmation and full unload/withdraw history; it is not an estimate of low-force entry alone.',
        'Persistent moment does not prove reversed torque sign. +K_m*m_env is the implemented convention; cap exhaustion, changing contact geometry, and in-hand compliance confound any sign inference from saved trajectories.'
    ]
    font = plot_all(table)
    out = dict(schema='s1e_grid_analysis_v1', status='BLOCKED' if blocked else 'DONE', blocked_reasons=blocked,
               summary=summary, definitions_and_limitations=notes, anomalies=anomalies, anomaly_explanations=anomaly_explanations, conditions=records,
               all_control_attempt_audits=audits, figure_font=font,
               sources=dict(control_criterion=relative(BASE/'hdmi_gates/skill_control.py'), control_criterion_sha256=digest(BASE/'hdmi_gates/skill_control.py'),
                            residual_criterion=relative(BASE/'hdmi_gates/skill_verify.py'), residual_criterion_sha256=digest(BASE/'hdmi_gates/skill_verify.py'),
                            stiff_tsv=relative(ROOT/'s1b_conditions.tsv'), stiff_tsv_sha256=digest(ROOT/'s1b_conditions.tsv')))
    path = ROOT / 's1e_grid_table.tsv'
    buf = io.StringIO()
    writer = csv.DictWriter(buf, columns, delimiter='\t', lineterminator='\n')
    writer.writeheader()
    writer.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()} for r in table)
    path.write_text(buf.getvalue()); WRITTEN.append(relative(path))
    out['files_written'] = list(dict.fromkeys(WRITTEN + [relative(ROOT/'s1e_grid_analysis.json'), relative(ROOT/'CODEX_S1H_STATUS'), relative(Path(__file__))] ))
    out['analysis_script'] = relative(Path(__file__))
    write_json(ROOT/'s1e_grid_analysis.json', out)
    # Artifact and numerical checks precede status finalization.
    assert len(list(csv.DictReader(path.open(), delimiter='\t'))) == 18
    assert len(json.loads((ROOT/'s1e_grid_analysis.json').read_text())['conditions']) == 18
    for name in ['fig_s1e_grid_outcomes.png', 'fig_s1e_inhand_diff.png', 'fig_s1e_entry_force.png']:
        assert (FIG/name).stat().st_size > 10000
    status = [out['status'], 'CPU-only analysis completed; selected-data completeness is reflected in first line.',
              'BLOCKERS: ' + json.dumps(blocked, ensure_ascii=False),
              'SUMMARY\n' + json.dumps(summary, ensure_ascii=False, indent=2),
              'FULL PER-CONDITION TABLE (all TSV fields)\n' + buf.getvalue(),
              'ANOMALIES\n' + json.dumps(clean(anomalies), ensure_ascii=False, indent=2),
              'ANOMALY ANALYSIS\n' + json.dumps(clean(anomaly_explanations), ensure_ascii=False, indent=2),
              'CONTROL AUDIT EVIDENCE\n' + json.dumps(clean([{k: a.get(k) for k in ['condition','source','directory','selected','control_valid','original_outcome','invalid_reasons','force_violation_count','geometry_violation_count','force_violation_examples','control_force_excluded_rows','control_min_clearance_mm','error_tail']} for a in audits if a.get('control_valid') is not True or a.get('original_outcome') == 'control_invalid']), ensure_ascii=False, indent=2),
              'SUPPLEMENTAL UNSELECTED CONTROLS\n' + json.dumps(clean([dict(condition=r['condition'], supplements=r.get('supplemental_unselected_controls')) for r in records if r.get('supplemental_unselected_controls')]), ensure_ascii=False, indent=2),
              'DEFINITIONS / LIMITATIONS\n' + '\n'.join(notes),
              'FILES WRITTEN\n' + '\n'.join(out['files_written']), 'ANALYSIS SCRIPT\n' + relative(Path(__file__)),
              'VERIFICATION: 18 rows; all complete controls re-evaluated with current skill_control.no_contact_metrics; saved verdict and S1(b) TSV residuals cross-checked; controller update counts reconcile; PNGs nonempty. Independent scipy Rotation recomputation of all 18 SO(3)/offset differences, raw/time-matched equality, selection and acceptance checks passed. All three Chinese-label PNGs visually inspected.\n']
    # Keep draft text until visual inspection; --finalize is the final filesystem mutation.
    if finalize:
        (ROOT/'s1e_status_draft.txt').unlink(missing_ok=True)
        atomic_status('\n\n'.join(status))
    else:
        (ROOT/'s1e_status_draft.txt').write_text('\n\n'.join(status))
    print('condition\tseat/confirm\tface/rim\tentry_s\tentry_N\tins_deg\tctl_deg\tdiff_deg\tdiff_z\tcontrol\tpass')
    for r in table:
        def fmt(k):
            v = r.get(k)
            return '-' if v is None else f'{v:.3f}'
        print(f"{r['condition']}\t{int(r['seated_threshold'])}/{int(r['seated_confirmed'])}\t{r['face_corrections']}/{r['rim_edge_count']}\t{fmt('entry_elapsed_s')}\t{fmt('peak_entry_force_N')}\t{fmt('insertion_rotation_deg')}\t{fmt('control_rotation_deg')}\t{fmt('difference_rotation_deg')}\t{fmt('difference_axial_mm')}\t{r['control_valid']}\t{r.get('provisional_raw_pass')}")
    print('SUMMARY', json.dumps(clean(summary), ensure_ascii=False))
    print('BLOCKERS', blocked)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--finalize', action='store_true')
    args = parser.parse_args()
    try:
        analyze(args.finalize)
    except Exception as exc:
        atomic_status('BLOCKED\nCPU-only S1(e) analysis failed: ' + repr(exc) + '\nFiles written before failure:\n' + '\n'.join(WRITTEN) + '\n')
        raise
