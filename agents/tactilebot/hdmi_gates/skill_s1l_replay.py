"""CPU-only grip-axis verification and OPEN-LOOP first-push shadow replay.

Saved filtered wrenches are held for six observations and filtered again (S1K
convention). Shadow commands continue past terminal events to audit the saved
window; neither contact response, slip prevention, nor insertion success can be
predicted. Truth poses are used ONLY for this offline audit, never for feedback.
"""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

try:
    from . import compliant_insert as CI
    from .skill_s1i_replay import first_push
except ImportError:
    import compliant_insert as CI
    from skill_s1i_replay import first_push

ROOT = Path(__file__).resolve().parents[1] / 'var/hdmi_gates/skill'


def rot(degrees):
    return Rotation.from_rotvec(np.deg2rad(degrees)).as_matrix()


def nominal_geometry(row):
    """Reconstruct nominal plug-in-EE using saved actual EE, plug and in-hand delta.

    R_world_plug = R_world_nominal * R_inhand_delta. The slot/hole axes in
    these saved conditions are world aligned (slot pose has identity rotation).
    """
    plug = Rotation.from_quat(np.asarray(row['prism'])[[4, 5, 6, 3]]).as_matrix()
    nominal = plug @ rot(row['truth_inhand_rotvec_deg']).T
    ee = rot(row['truth_ee_actual_rotvec_deg'])
    return ee.T @ nominal, nominal[:, 1]


def verify(rows, geometry, upper):
    segment = [r for r in rows if (0. if upper == 3 else 2.) <= r['compliant']['t_s'] <= upper+1e-8]
    if len(segment) < 4:
        segment = rows
    m = np.array([r['compliant']['m_filt_Nmm'][:2] for r in segment])
    y = np.array([r['truth_inhand_rotvec_deg'][1] for r in segment])
    weak = np.array([rot(r['truth_ee_actual_rotvec_deg']) @ geometry[:, 1] for r in segment])
    B = np.array([CI.grip_basis(w) for w in weak])
    mw = np.einsum('ni,ni->n', B[:, :, 1], m)
    dy = y[-1]-y[0]
    return dict(samples=len(segment), window_s=[segment[0]['compliant']['t_s'], segment[-1]['compliant']['t_s']],
                pivot_y_deg=[float(y[0]), float(y[-1])],
                moment_xy_Nmm=[m[0].tolist(), m[-1].tolist()],
                correlation_mxy_pivot=[float(np.corrcoef(m[:, i], y)[0, 1]) for i in range(2)],
                correlation_weak_pivot=float(np.corrcoef(mw, y)[0, 1]),
                endpoint_effective_stiffness_nmm_deg=float((mw[-1]-mw[0])/dy) if abs(dy) > .01 else None)


def replay(rows, gains, geometry):
    c = CI.Controller(gains, initial_depth_mm=rows[0]['compliant']['tip_depth_est_mm'])
    # The shadow commanded orientation evolves from the saved initial command;
    # subsequent saved EE/plug truth does not feed the shadow law.
    R_cmd = rot(rows[0]['truth_ee_commanded_rotvec_deg'])
    weak_total = 0.
    torque_work = 0.
    path = 0.
    first_terminal = None
    for row in rows:
        old = row['compliant']
        if old['t_s'] > 8.+1e-8:
            break
        for _ in range(gains.substeps):
            c.observe(old['f_filt_N'], old['m_filt_Nmm'])
        weak = R_cmd @ geometry[:, 1]
        cmd = c.command(grip_weak_hole=weak)
        B = np.array(cmd['grip_basis_hole_xy'])
        delta = np.array(cmd['d_rotvec_deg'])
        dw = float((B.T @ delta)[1])
        weak_total += dw
        torque_work += dw*cmd['grip_m_stiff_weak_Nmm'][1]
        path += np.linalg.norm(delta)
        R_cmd = rot(np.r_[delta, 0.]) @ R_cmd
        if first_terminal is None and cmd['terminal']:
            first_terminal = dict(t_s=cmd['t_s'], event=cmd['event'])
        last = row
    pivot = last['truth_inhand_rotvec_deg'][1]-rows[0]['truth_inhand_rotvec_deg'][1]
    return dict(window_end_s=cmd['t_s'], weak_commanded_rotation_deg=weak_total,
                observed_pivot_change_deg=float(pivot),
                follows_observed_pivot=bool(weak_total*pivot > 0) if abs(pivot) > .01 and abs(weak_total) > 1e-6 else None,
                weak_torque_work_Nmm_deg=torque_work,
                follows_filtered_torque=bool(torque_work >= -1e-12),
                angular_path_deg=float(path), final_cum_rotvec_deg=cmd['cum_rotvec_deg'],
                first_shadow_terminal=first_terminal)


def analyze(path):
    e = np.load(path, allow_pickle=True)[0]
    rows = first_push(e)
    geometry, weak = nominal_geometry(rows[0])
    # Mapping acceptance: plug-y must align with hole-y and EE -y in these runs.
    if np.dot(weak/np.linalg.norm(weak), [0., 1., 0.]) < .99 or np.dot(geometry[:, 1], [0., -1., 0.]) < .99:
        raise ValueError(f'axis mapping contradicts S1L diagnosis: {path}')
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                nominal_plug_in_ee=geometry.tolist(), weak_in_hole=weak.tolist(),
                residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
                loading_0_3s=verify(rows, geometry, 3), later_2_8s=verify(rows, geometry, 8),
                s1j=replay(rows, replace(CI.Gains(force_schedule="constant"), angular_mode='isotropic', w_hi_deg_s=.05), geometry),
                s1k=replay(rows, replace(CI.Gains(force_schedule="constant"), angular_mode='isotropic', w_hi_deg_s=.30), geometry),
                s1l=replay(rows, CI.Gains(angular_mode='grip', force_schedule='constant'), geometry))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=ROOT/'s1l_replay.json')
    a = ap.parse_args()
    result = dict(note=__doc__, hole_frame='world-aligned slot: envs/insert_HDMI.py reset uses identity quaternion; root rotation identity in this fixture', runs={})
    for stage in ['s1e', 's1i', 's1j', 's1k']:
        for selected in sorted((ROOT/f's1b_runs/{stage}_compliant/dhat_default').glob('*/selected_attempt.json')):
            attempt = json.loads(selected.read_text())['attempt']
            path = selected.parent/f'attempt{attempt}/skill_recording_1.npy'
            name = stage+'/'+selected.parent.name
            result['runs'][name] = analyze(path)
            r = result['runs'][name]['s1l']
            print(f"{name}: weak command {r['weak_commanded_rotation_deg']:.4f} deg, "
                  f"saved pivot {r['observed_pivot_change_deg']:.4f} deg, follows={r['follows_observed_pivot']}")
    if not result['runs']:
        raise ValueError('no saved selected attempts')
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')


if __name__ == '__main__':
    main()
