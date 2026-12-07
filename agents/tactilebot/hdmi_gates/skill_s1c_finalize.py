"""Validate S1(c) artifacts and atomically write CODEX_S1C_STATUS LAST.

--preview writes a review copy only; the final invocation requires all five runs.
"""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import numpy as np

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'var/hdmi_gates/skill'
NAMES=['o0_t1_d90','o0_t1_d180','o0_t1_d270','o1_d45_t1_d225','o1_d135_t1_d315']

def fmt(x):
    if x is None:return 'NA'
    if isinstance(x,(bool,np.bool_)):return 'T' if x else 'F'
    if isinstance(x,(float,np.floating)):return f'{x:.4f}'
    return str(x)

def table(headers,rows):
    return ['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+['| '+' | '.join(fmt(x) for x in row)+' |' for row in rows]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--preview',action='store_true');args=ap.parse_args()
    evidence=json.loads((ROOT/'s1c_entry_evidence.json').read_text())
    geom=json.loads((ROOT/'s1c_geometry_evidence.json').read_text())
    report=json.loads((ROOT/'analysis_s1b.json').read_text())
    tests=(ROOT/'s1c_tests.log').read_text()
    new=[x for x in report['conditions'] if x['oracle']=='face_withdraw_tiltfix']
    launches=[];all_launches=[];setups=[]
    events=[json.loads(line) for line in (ROOT/'s1c_tiltfix_queue.log').read_text().splitlines() if line.startswith('{')]
    parents={(x['launch'],x['attempt']):x['launcher_pid'] for x in events if 'launch' in x}
    for name in NAMES:
        selection=ROOT/'s1b_runs/s1b_withdraw_tiltfix'/name/'selected_attempt.json'
        if not selection.exists():continue
        launch=json.loads(selection.read_text())
        launch['launcher_pid']=parents.get((name,launch['attempt']))
        launches.append(launch)
        for path in sorted(Path(launch['directory']).parent.glob('attempt*/launch.json')):
            attempt=json.loads(path.read_text())
            attempt['launcher_pid']=parents.get((name,attempt['attempt']))
            all_launches.append(attempt)
        setup_files=list(Path(launch['directory']).glob('skill_setup_*.json'))
        if setup_files:setups.append((name,json.loads(setup_files[0].read_text())))
    checks=dict(five_recorded=len(new)==5,five_selected=len(launches)==5,
        all_report_rows=len(report['conditions'])==59,
        exact_conditions={x['condition'] for x in new}==set(NAMES),
        setup_all_valid=len(new)==5 and all(x['setup_valid'] for x in new),
        tests_pass='74 passed' in tests,
        launches_verified=len(launches)==5 and all(x['returncode']==0 and x['verified'] and all(p['display']==':0' for p in x['verified']) for x in launches))
    environment=json.loads((ROOT/'s1c_environment_checks.json').read_text())
    observed={x['pid']:x for x in environment['processes']}
    expected={p['pid'] for x in launches for p in x['verified']}
    checks['environment_verified']=environment['complete'] and len(expected)==5 and expected<=observed.keys() and environment['maximum_concurrent_observed']==1 and all(observed[p]['display']==':0' and observed[p]['omp']=='4' for p in expected)
    if not args.preview:
        assert checks['five_selected'], 'Wait for all five requested conditions before finalizing'
    preflights=[]
    for launch in all_launches:
        out=ROOT/'s1b_runs/s1b_withdraw_tiltfix'/launch['condition'][0]/f"attempt{launch['attempt']}"
        pre=json.loads((out/'preflight.json').read_text());preflights.append(dict(condition=launch['condition'][0],checks=pre))
        assert not pre[-1]['checks'][0]['stdout'].strip() and not pre[-1]['checks'][1]['stdout'].strip()
        assert launch['command'][0]=='hdmi_gates/run_lab.sh'
        assert '--skill-withdraw-residual' in launch['command']
    bytime=sorted(all_launches,key=lambda x:x['start_epoch'])
    checks['serialized']=all(a['end_epoch']<=b['start_epoch'] for a,b in zip(bytime,bytime[1:]))
    checks['capture_sources_match']=all(
        (Path(x['directory'])/'source'/name).read_bytes()==(BASE/'hdmi_gates'/name).read_bytes()
        for x in launches for name in ['hdmi_lab.py','skill_policy.py','skill_verify.py'])
    engine=json.loads((ROOT/'s1c_engine_readonly_hashes.json').read_text())
    checks['engine_hashes_unchanged']=all(hashlib.sha256(Path(x['path']).read_bytes()).hexdigest()==x['sha256'] for x in engine)
    old=ROOT/'s1b_pre_withdraw_source/hdmi_lab.py'
    # The pre-withdraw snapshot has a larger unrelated historical diff. Use the
    # actual preceding withdraw capture as the exact setup-change baseline.
    old=ROOT/'s1b_runs/s1b_withdraw/o0.5_d90_t0/attempt1/source/hdmi_lab.py'
    patch=''.join(difflib.unified_diff(old.read_text().splitlines(True),(BASE/'hdmi_gates/hdmi_lab.py').read_text().splitlines(True),fromfile=str(old),tofile='hdmi_gates/hdmi_lab.py'))
    (ROOT/'s1c_setup_change.patch').write_text(patch)
    ps=subprocess.run('ps -ef | grep "[h]dmi_lab"',shell=True,text=True,capture_output=True).stdout
    if not args.preview:checks['no_hdmi_process_at_completion']=not ps.strip()
    figures=['fig_s1c_entry_trace.png','fig_s1c_entry_only.png','fig_s1c_entry_clearance.png','fig_s1b_withdraw_tiltfix_residual.png']
    checks['figures_exist']=all((ROOT.parent/'report/skill_fig'/p).exists() for p in figures)
    figure_meta=json.loads((ROOT/'s1b_figures.json').read_text()).get('withdraw_tiltfix') or {}
    checks['five_figure_records']={x['name'] for x in figure_meta.get('conditions',[])}==set(NAMES)
    data_validation=json.loads((ROOT/'s1c_data_validation.json').read_text())
    checks['raw_report_values_verified']=data_validation['raw_report_values_identical'] and data_validation['report_conditions']==59
    status='DONE' if all(checks.values()) else 'BLOCKED'
    text=[status,'',
      'HDMI S1(c): setup-reference correction, saved-trace entry diagnosis, five tilt-start withdraw reruns.',
      'No commit. No engines edits, friction/grip/eps changes, seating threshold changes or pass-criterion changes. Fixtures remain kinematic. No action-level entry fix implemented. No extra diagnostic simulations used (0 of the allowed 2).',
      '', 'Task A — setup geometry and validation',
      '',
      'hdmi_gates/hdmi_lab.py::skill_start_setup now measures the SAME truth_tip_offset_xy_mm after applying the requested tilt and adds one command-referenced straight XY translation (skill_start_recenter). skill_policy.py::setup_tip_translation computes hole_R @ [requested_xy - measured_xy, 0] / 1000. It leaves tilt and grasp targets intact. Existing final setup limits remain offset error <=0.15 mm and tilt error <=0.15 deg. Zero-tilt start actions are unchanged.',
      '',
      'The old rotate_about_tip uses tip() itself; there is no evidence of a wrong coordinate-frame pivot. The apparent lever effect is predominantly a reference-selection effect: tip() recomputes the UNWEIGHTED centroid of vertices within 1 mm of the world-z minimum. This is not a fixed body point. A perfect rigid 1 deg rotation about the old centroid can move the new centroid by 0.2224 mm (d90) or about 0.3566 mm (d270/225/315), without any physical slip.',
      '',
      'Why o0_t1_d180 changed validity: old face error 0.012187 mm / tilt error 0.032095 deg; withdraw 0.167323 mm / 0.036916 deg; none 0.167468 mm / 0.031626 deg. The actual surface centroid changes from 34 selected vertices at body centroid (0.418858,0.403039,0.096105) mm to 33 at (0.406005,0.234079,0.070405) mm near y tilt -1.031..-1.032 deg (small x/yaw terms shift the boundary). That is a 0.16945 mm XY reference jump, enough to cross the unchanged 0.15 mm gate. The saved VALID face quaternion selects 34 vertices with one vertex only 0.0131 micrometres inside the cutoff. Small dynamics/orientation differences explain the different measured classification; the exact numerical source of those pre-recording differences cannot be isolated from these files. A shared seed is not proof of bitwise-identical physics.',
      '',
      'Translation preserves the vertex-selection inequalities in pure rigid geometry. The correction is deterministic for each measured pose and removes the centroid jump from the final offset error, rather than relaxing the gate. Tests cover all five directions, changing selected vertices, preservation of tilt, and the actual setup closure/command/hole-frame behavior. All five new setup results below test tolerance robustness; repeated identical simulation executions of the same condition were not added, so bitwise simulation determinism is not claimed.',
      '', 'Tests: OMP_NUM_THREADS=4 conda run -n env_gr00t python -m pytest tests/test_skill_policy.py tests/test_skill_verify.py tests/test_skill_analyze.py -q',
      tests.strip().splitlines()[-1], '', 'Post-tilt (before recenter) vs final setup errors:', '']
    text+=table(['condition','pre-recenter offset error mm','final offset error mm','final tilt error deg','valid'],[(n,np.linalg.norm(np.array(s['post_tilt_before_recenter']['truth_tip_offset_xy_mm'])-s['requested_offset_xy_mm']),s['offset_error_mm'],s['tilt_error_deg'],s['valid']) for n,s in setups])
    text+=['','Task B — mechanism and evidence','',
      'Strongest supported mechanism: a biased tip-centroid alignment places the actual plug envelope close to one wall/corner; the unchanged IPC contact distance then produces an asymmetric entry/lip reaction and continued side-wall loading. The plug/gel grasp deforms and the plug changes pose within the fingers while the EE follows an almost perfectly vertical command. The out-of-hole residual proves that the observed change is not only instantaneous hole confinement. It does NOT uniquely separate permanent surface sliding, elastic/frictional gel deformation state, affine-body deformation, or attachment compliance.',
      '',
      'Undeformed CAD: the upright lowest-1-mm centroid is (0.418858,0.403039,0.096105) mm in the plug frame. A truth tip XY target (0,0) therefore places the shaft origin near (-0.419,-0.403) mm relative to the hole. The left wall clearance is 0.356142 mm and the minimum full-profile clearance is 0.214327 mm, both below the recorded d_hat=0.5 mm. The full hole contour is used, including its rounded XY corners; simple bounding-box centering is insufficient. These are geometric clearances, not measured penetrations or force predictions.',
      '',
      'Reconstruction uses boundary vertices computed from the USD tetrahedra (not volume vertices or duplicated display vertices), saved prism quaternions and the seed-specific kinematic slot pose. On original face/withdraw snapshots, reconstructed tip XY agrees with directly logged truth within 0.000136 mm; for the zero-correction representative the maximum is 0.000118 mm. IMPORTANT EXCEPTION: tiltfix o1_d45_t1_d225 confirm_end, step 4713, has a 0.169259 mm discrepancy (logged tilt +0.10656/-0.60894 deg). A body quaternion and undeformed vertices do not reproduce the actual world-z vertex-selection cutoff reliably at every boundary; a tiny pose/affine/mesh discrepancy can change the selected set. The exact source of this frame mismatch cannot be isolated without saved full vertex positions. Recorded tip truth remains authoritative for face/withdraw results, and all setup/seating/residual measurements use the recorded values. S0/S1a did not log truth_tip_offset_xy_mm: their XY/clearances are explicitly reconstructed under the seed/asset assumptions and are uncertain near selection boundaries. Their in-hand rotation, force and commanded/actual EE data are directly logged and do not depend on that reconstruction.',
      '',
      'Per-run rotation definition: initial end = first uninterrupted push end relative to the first saved episode row; peak = largest SO(3) in-hand change over ALL push rows, relative to that same row; end = last push row relative to the episode baseline. This avoids hiding the accumulated rotation by resetting the reference after a correction. Last-segment entry changes, full commanded/actual pose metrics and phase snapshots are also retained in s1c_entry_per_run.tsv and s1c_entry_evidence.json.',
      '', 'All 13 valid original withdraw face runs (signed axial residual; NA means no measurement):','']
    face=[x for x in evidence if x['stage']=='grid_s1b_withdraw']
    text+=table(['condition','corr','initial end deg','push peak deg','push peak N','push end deg','out rot deg','out axial mm','out force N','cmd axis err deg','max EE pos err mm'],[(x['condition'],x['corrections'],x['initial_push_end_drot_deg'],x['whole_push_peak_drot_deg'],x['push_peak_force_N'],x['whole_to_entry_end_deg'],x['residual_inhand_rot_out_deg'],x['residual_axial_out_mm'],x['residual_force_N'],x['cmd_axis_error_deg'],x['max_ee_position_error_mm']) for x in face])
    text+=['','S0/S1a grid comparison (q = squeeze N; r = commanded grasp angle deg; no free-space residual pose was saved in these older runs):','']
    grid=[x for x in evidence if x['stage'] in ['grid_s0','grid_s1a']]
    text+=table(['stage / condition','corr','initial end deg','2–7N pre40 deg','push peak deg','push peak N','push end deg','end tilt deg','cmd axis err deg','max EE pos err mm'],[(x['stage']+'/'+x['condition'],x['corrections'],x['initial_push_end_drot_deg'],x['pre40_inhole_2_to_7N_peak_drot_deg'],x['whole_push_peak_drot_deg'],x['push_peak_force_N'],x['whole_to_entry_end_deg'],x['entry_end_tilt_deg'],x['cmd_axis_error_deg'],x['max_ee_position_error_mm']) for x in grid])
    text+=['','Yes: S0 and S1a already show comparable entry rotation. S0 push peaks span 0.316–0.515 deg and S1a 0.364–0.517 deg, across squeeze 40/60/100 N and grasp angles -5/0/+5 deg; these older grids also record eps_velocity=1e-3 and seed=1. Even BEFORE their first 40 N sample, their in-hole 2–7 N segments reach 0.294–0.431 deg (S0) and 0.293–0.428 deg (S1a), reported in the pre40 column. These are pose changes under load, not verified S0/S1a out-of-hole permanent slip. Fourteen valid original non-withdraw face episodes and the existing video run are included as supplemental rows in the evidence files; setup_failed conditions do not supply invented entry data.',
      '', 'Zero-correction o0.5_d90_t0 phase evidence (hole-frame mm; moment is attachment-derived contact moment on the pads about plug origin, not a direct wall-contact measurement):','']
    rep=next(x for x in face if x['condition']=='o0.5_d90_t0')
    keys=['reference','first_2N','first_7N','first_20N','first_depth_0mm','first_depth_1mm','first_depth_3mm','first_depth_5mm','first_depth_7mm','entry_end','confirm_end']
    text+=table(['sample','step','force N','depth mm','tip x/y mm','dRot deg','inhand dx/dz mm','pad moment y Nmm'],[(k,s['step'],s['force_N'],s['depth_mm'],'/'.join(fmt(v) for v in s['tip_xy_mm']),s['whole_drot_deg'],'/'.join(fmt(s['entry_doffset_mm'][j]) for j in [0,2]),s['attachment_moment_about_plug_origin_Nmm'][1]) for k in keys for s in [rep['snapshots'][k]]])
    text+=['',
      'The representative command axis differs from the hole axis by 0.000724 deg, commanded lateral drift is 0.000138 mm over entry, actual drift 0.004290 mm, and maximum EE position error 0.004041 mm. Commanded orientation changes only about 0.00002 deg. Yet in-hand x shifts +0.2083 mm, axial +0.2158 mm and rotation reaches 0.5082 deg before confirmation. Tip x goes +0.0051→+0.2125 mm and tilt 0.0136→0.5198 deg. This scale separation rules against wrist tracking drift as the main source.',
      '',
      'Important chronology: the FIRST 7 N crossing is above the rim at depth -0.259 mm with only 0.0622 deg change. The run later has ~0.30–0.51 deg during the 2–7 N in-hole descent. Before that low-load descent it had a lip load of 20.0 N at depth -0.145 mm and 24.6 N around first geometric entry. Thus the whole initial interaction was not restricted to 2–7 N. Seat confirmation starts with 0.5084 deg at 4.84 N; the later 34.97 N hold-end has 0.4396 deg. The residual is not created exclusively by the confirmation step. Withdrawal itself changes in-hand orientation by 0.050–0.129 deg across the 13 runs, mostly reducing the whole residual; the representative changes by 0.057 deg during withdrawal (whole norm 0.541 before withdrawal to 0.551 after). Thus the free-space endpoint contains insertion, confirmation, unload and withdrawal history; it is not a unique causal partition of entry slip.',
      '',
      'At 3 mm depth, net pad force is (+0.421,+0.082,+2.490) N and the pad contact moment about plug origin has y=+3.901 Nmm; at 7 mm it is (+0.505,-0.033,+3.716) N and y=+8.101 Nmm. Left-wall projected gaps progress from 0.3583 mm before entry to 0.4579 mm at 3 mm and 0.4813 mm at 7 mm, consistent with the plug moving/rotating until it approaches the contact activation distance. Pad moments are reactions on the gels; their opposite acts on the plug. They are tared, quasi-static attachment estimates (engine source tactile.py::get_attachment_wrench), not independently logged socket wrench.',
      '',
      'Sorted-reference tactile marker means also change: at 3 mm depth the left/right shifts are (-0.759,-0.056)/(+0.611,-0.118) px; at entry end (-1.416,-0.029)/(+1.158,-0.263) px. This corroborates evolving pad deformation/shear. Pixel shifts are not converted into millimetres or labelled as proven sliding. Older grid runs lack numerical tactile marker observations. No wall contact identities, point locations, contact impulses or pressure distributions were logged, so the exact wall-versus-rounded-corner split remains uncertain.',
      '',
      'Low-load creep evidence: over 610 push rows at depth 3–8 mm and force 2–7 N (5.075 s), least-squares in-hand dx/dz rates are +0.009218/+0.012191 mm/s and rotation grows at 0.025041 deg/s; median force is 2.959 N and squeeze 42.044 N per pad. The frozen eps_velocity is 1 mm/s. In-tree codim_ipc_contact_function.h:30–64 implements C1-smoothed friction: below eps_v*dt, |G|/(mu*lambda)=2*r/(eps_v*dt)−[r/(eps_v*dt)]², so the tangential gradient approaches zero with relative motion rather than ideal static locking. This permits low-load creep despite a large configured friction capacity. It is a source-backed contributor, not proof that the observed pose rate equals contact slip velocity: per-contact relative velocity and compiled-binary/source identity were not recorded. See s1c_creep_evidence.json, including source hash. This finding does not authorize changing friction, grip or eps.',
      '', 'Ranked candidate causes:', '',
      '1. Biased XY alignment of the actual plug envelope (strong evidence). The measured centroid is not the contour clearance centre. Its small XY error can coexist with 0.214/0.356 mm contour/left-wall gaps. Nonzero +x pad force, negative-y plug tilt, increasing +x in-hand displacement and S0/S1a replication support asymmetric wall loading. Merely centering the wrist axis is also insufficient: in the representative baseline the gripper axis intersects the face at (-0.553,-0.124) mm, the plug origin is (-0.414,+0.099) mm, and the reported tip centroid is (+0.005,+0.502) mm. Those are different physical references.',
      '2. Entry rim / profile-corner contact and finite contact distance (strong evidence for onset; exact contact location uncertain). Force begins above the geometric rim and rises before the low-force in-hole phase. The nominal shaft is an extrusion from z=0 to 10 mm with an XY bevel/rounded mating contour; an axial lead-in chamfer is not established by these assets. Continued growth from ~0.30 deg at 1 mm to ~0.51 deg near seating supports sustained wall loading, not only a one-frame corner impulse.',
      '3. Pre-existing grasp rotation / eccentric load transfer (secondary possible contribution; crooked local-axis push hypothesis contradicted). Baseline in-hand y is -0.3653 deg in the representative (and about +/-5 deg for other grid grasps), but insertion shift is WORLD [0,0,-distance], not gripper-local z. Aligning the plug leaves the wrist tilted, but does not tilt the commanded push direction. Grasp eccentricity/compliance may influence the moment response; the available runs do not isolate it as an independent causal variable.',
      '4. Hole-axis / insertion-direction mismatch (disfavoured). The kinematic hole axis is world z. S0 commanded path error is 0.00035–0.00093 deg, S1a last-segment 0.00061–0.01264 deg and withdraw face 0.00018–0.02551 deg; short post-correction segments amplify endpoint angle noise. Absolute EE tracking and orientation data remain in the TSV. Some older S0 transient orientation errors reach 0.1495 deg; they cannot explain the zero-correction representative, whose max is 0.00172 deg. No evidence supports a degree-scale off-axis command.',
      '', 'Proposed action-level fix — NOT implemented as default:', '',
      'Above the rim, use the fresh measured in-hand rigid transform and mating contours to choose a lower-moment ARM pose SUBJECT TO the existing edge acceptance norm <=0.2 mm and tilt <=0.15 deg. Use an internal target radius <=0.18 mm to leave 0.02 mm tracking margin; this is a controller target, not a relaxed acceptance gate. The upright CAD optimum within that 0.18 mm target budget is truth tip XY approximately (+0.000035,+0.180000) mm, equivalent to plug-origin XY=(-0.418823,-0.223039) mm. Recompute the target from the fresh held pose rather than hardcoding it for every grasp. Keep the original requested setup perturbations and truth definition intact.',
      '',
      'The unconstrained CAD optimum plug-origin XY=(-0.29298,+0.03489) mm / truth centroid (+0.12588,+0.43792) mm is DIAGNOSTIC ONLY: its centroid norm is about 0.4557 mm, so it fails the unchanged 0.2 mm edge gate and must not be presented as an accepted correction. The +/-2 deg yaw search gives essentially the same unconstrained optimum at zero yaw. Even using the full 0.2 mm allowed centroid radius, the best upright XY clearance found is only 0.365834 mm (target +0.009693,+0.199765 mm). No acceptance criterion is changed to accommodate the contour-centre target.',
      '',
      'Then command incremental insertion parallel to the measured hole axis in world/base coordinates while preserving the original low-load in-hand transform; compensate wrist/EE offsets through rigid-body geometry. Any necessary orientation change inside the hole must rotate the ARM about the current tip after unloading, with the corresponding EE translation, rather than pivoting about the wrist or allowing the plug to rotate inside the fingers. Do not use a correction that merely restores plug tilt after accumulating in-hand rotation as evidence of a successful no-slip insertion. A prototype should stop/withdraw if in-hand pose begins to change; it must not chase the slipping plug and declare it fixed.',
      '',
      'Expected effect for a nominal truth-centroid-zero start: increase static minimum profile clearance from 0.2143 to 0.3562 mm using the 0.18 mm target, reducing the worst corner loading while preserving the existing edge gate. The already offset zero-correction o0.5_d90_t0 example need not improve from this bounded retarget alone: its left-wall gap is already about 0.358 mm. Add low-load force/moment balancing through ARM pose within the unchanged gates, with the original in-hand transform held invariant; stop/withdraw if that cannot be maintained, rather than accept accumulated slip. Exact residual improvement is UNKNOWN without a controlled prototype. The gate-constrained upright clearances remain well below d_hat=0.5 mm, and even the inadmissible unconstrained maximum is only 0.4820 mm. Thus the computed XY/yaw centering alone cannot certify zero contact or zero in-hand rotation. A successful action-only zero-slip fix under ALL present constraints has not been demonstrated; do not loosen the gates, friction, squeeze, eps or contact distance to label it successful.',
      '', 'Task C — exactly five tilt-start face conditions, with --skill-withdraw-residual', '',
      'Raw attempts: var/hdmi_gates/skill/s1b_runs/s1b_withdraw_tiltfix/. Published analysis copies: grid_s1b_withdraw_tiltfix/. Original batches and original video remain separate. T/C/L = threshold / confirmed / legacy, using the existing definitions.', '']
    text+=table(['condition','outcome','T/C/L','setup offset mm','setup tilt deg','out axial mm','out rot deg','out force N','confirm force N','out hold valid'],[(x['condition'],x['outcome'],'/'.join(fmt(x[k]) for k in ['threshold','confirmed','legacy']),x['setup_offset_error_mm'],x['setup_tilt_error_deg'],x.get('residual_axial_out_mm'),x.get('residual_inhand_rot_out_deg'),x.get('residual_out_force_N'),x.get('confirmation_force_N'),x.get('withdraw_residual_valid')) for x in new])
    for name in NAMES:
        if name not in {x['condition'] for x in new}:
            text.append(f'UNMEASURED {name}: no complete episode/setup result available; inspect selected_attempt.json and raw run.log. No seating or residual value is inferred.')
    provisional=report.get('provisional_tiltfix',{})
    text.append(f"Provisional residual evaluation (reporting only, unchanged limits): {provisional.get('passed','NA')} passes among {provisional.get('measured','NA')} valid measurements; {provisional.get('not_measured','NA')} recorded invalid; {provisional.get('pending','NA')} pending. Out-hold validity is measurement validity, not residual acceptance. All five measured min tips are 0.507–0.518 mm above the hole top, held for 0.3 sim-s at 0.0267–0.0357 N.")
    text+=['','Process checks','',
      'The existing serialized skill_s1b_run.py launcher was extended with withdraw-tiltfix, selecting only the five named conditions. Every launch uses hdmi_gates/run_lab.sh, OMP_NUM_THREADS=4, windowed DISPLAY=:0; /proc/<actual hdmi_lab PID>/environ is checked by the launcher. Each attempt preserves the required ps -ef | grep "[h]dmi_lab" snapshot and the broader hdmi_lab/run_lab snapshot in preflight.json; it waits for empty snapshots before launching. No unrelated process was signalled or killed. One owned o1_d45_t1_d225 startup attempt was sent SIGTERM after about eight minutes with an unchanged log, no first control step, no seed line and no setup/episode; it then aborted during shutdown with rc134 and a Kit mutex recursion assertion. The rc143-only loop therefore did not retry it. After the fifth condition exited, one explicitly documented infrastructure retry used the same launcher routine with start_attempt=2 and unchanged simulation arguments, preserving the unmeasured attempt1. The original startup-stall cause remains unknown; the shutdown assertion is not treated as its cause. Its PID/argv/parent-chain check and unmeasured startup evidence are in s1c_startup_recovery.json; the startup cause remains uncertain (debugger attach was denied). Separately, one CPU-only observer that I started was terminated with SIGTERM and restarted after its long shell command caused a false-positive preflight match; s1c_observer_restart.json records that distinct PID/argv. Those waiting snapshots remain in the third-condition preflight. No launch overlaps another captured simulation. The conda launcher and its Python child are one simulator, not two Isaac instances.', '']
    text+=table(['condition / attempt','launcher PID','actual hdmi PID / DISPLAY','return code','runtime s'],[(x['condition'][0]+'/'+str(x['attempt']),x.get('launcher_pid','see queue log'),'; '.join(f"{p['pid']} / {p['display']}" for p in x['verified']),x['returncode'],x['runtime_s']) for x in bytime])
    text+=['','Validation checks: '+json.dumps(checks,sort_keys=True),
      '', 'Artifacts:', '',
      '- analysis_s1b.json / s1b_conditions.tsv / s1b_corrections.tsv / s1b_launches.tsv include the five tiltfix records as a separate oracle/stage, planned=5. Original 18-condition rates retain their original denominators.',
      '- s1c_entry_per_run.tsv / s1c_entry_evidence.json / s1c_creep_evidence.json: per-run trajectory metrics and force/torque/pose/marker snapshots, including 13 original withdraw, 14 original face, 9 S0, 9 S1a, existing video and available five tiltfix episodes.',
      '- s1c_asset_geometry.json / s1c_geometry_evidence.json / s1c_extract_assets.py: CPU USD/tetrahedral boundary reconstruction and contour calculation; no SimulationApp launched for extraction.',
      '- ../report/skill_fig/fig_s1c_entry_trace.png / fig_s1c_entry_only.png / fig_s1c_entry_clearance.png / fig_s1b_withdraw_tiltfix_residual.png; original S1(b) figures regenerated separately.',
      '- s1c_tests.log / s1c_data_validation.json / s1c_diagnose.log / s1c_geometry.log / s1c_tiltfix_queue.log / s1c_process_checks.json / s1c_environment_checks.json / s1c_observer_restart.json / s1c_startup_recovery.json / s1c_startup_backtrace.log / s1c_setup_change.patch.',
      '- Source changes: hdmi_lab.py (setup recenter only); skill_policy.py (pure translation helper); skill_s1b_run.py (five-condition launcher and preserved attempt2 startup resumption); skill_s1b_report.py and skill_figures.py (separate five-condition report/figure); skill_s1c_diagnose.py, skill_s1c_geometry.py, skill_s1c_figures.py and skill_s1c_finalize.py (CPU evidence/report); tests/test_skill_policy.py (geometry/closure regression).',
      '', 'Uncertainty: exact contact pairs and separation of elastic gel/attachment response from irreversible sliding were not recorded. Repeated bitwise simulator determinism and the proposed action-level fix are unverified. Neither is inferred from CPU geometry tests.', '']
    result='\n'.join(text)
    if args.preview:
        (ROOT/'s1c_status_preview.md').write_text(result)
        print('Preview written; final status not touched.',checks)
        return
    (ROOT/'s1c_process_checks.json').write_text(json.dumps(dict(checks=checks,launches=launches,all_attempts=bytime,preflights=preflights,environment=environment,final_ps=ps,engine_readonly_hashes=engine),indent=2)+'\n')
    (ROOT/'s1c_report.md').write_text(result)
    (ROOT/'s1c_status_preview.md').unlink(missing_ok=True)
    # LAST filesystem mutation in this finalizer: the requested sentinel is
    # replaced atomically only after every report, test and process check above.
    fd,tmp=tempfile.mkstemp(prefix='.CODEX_S1C_STATUS.',dir=ROOT)
    with os.fdopen(fd,'w') as f:
        f.write(result);f.flush();os.fsync(f.fileno())
    os.replace(tmp,ROOT/'CODEX_S1C_STATUS')
    print(status,checks)
if __name__=='__main__':main()
