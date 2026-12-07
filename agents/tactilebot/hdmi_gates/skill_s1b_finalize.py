"""Validate final S1(b) artifacts and atomically replace the status LAST.

Run the report, figures and requested pytest suite before invoking this script.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
from PIL import Image
BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'var/hdmi_gates/skill'
OUT=BASE/'var/hdmi_gates/report/skill_fig'


def read(path):return json.loads(path.read_text())


def functions(path,scope=None):
    t=ast.parse(path.read_text())
    body=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==scope).body if scope else t.body
    return {n.name:n for n in body if isinstance(n,ast.FunctionDef)}


def validate():
    report=read(ROOT/'analysis_s1b.json')
    assert len(report['conditions'])==54 and all(x['complete'] for x in report['oracles'].values())
    assert len(report['comparison'])==18
    tests=(ROOT/'s1b_withdraw_tests_final.log').read_text()
    test_summary=next(x for x in reversed(tests.splitlines()) if ' passed' in x)
    assert 'failed' not in test_summary
    original_done=read(ROOT/'s1b_original_video_done.json')
    original_freeze=read(ROOT/'s1b_original_grid_frozen_source.first.json')['sha256']
    assert original_done['source_hashes']==original_freeze
    stages={s:[r for r in report['runs'] if r['stage']==s] for s in ['face','none','video','face_withdraw']}
    assert all(stages.values())
    assert max(r['end_epoch'] for r in stages['face'])<=min(r['start_epoch'] for r in stages['none'])
    assert max(r['end_epoch'] for r in stages['none'])<=min(r['start_epoch'] for r in stages['video'])
    assert original_done['epoch']<=min(r['start_epoch'] for r in stages['face_withdraw'])
    runs=report['runs']
    for a,b in zip(runs,runs[1:]):assert a['end_epoch']<=b['start_epoch']
    for r in runs:
        assert r['verified'] and all(p['display']==':0' for p in r['verified'])
        assert '--eps-velocity' in r['command'] and r['command'][r['command'].index('--eps-velocity')+1]=='1e-3'
        assert ('--skill-withdraw-residual' in r['command'])==(r['stage']=='face_withdraw')
        directory=Path(r['command'][r['command'].index('--out')+1])
        preflight=read(directory/'preflight.json')
        assert not any(c['stdout'].strip() for c in preflight[-1]['checks'])
        for name in ['hdmi_lab.py','skill_policy.py','skill_verify.py']:
            h=hashlib.sha256((directory/'source'/name).read_bytes()).hexdigest()
            expected=(hashlib.sha256((BASE/'hdmi_gates'/name).read_bytes()).hexdigest()
                      if r['stage']=='face_withdraw' else original_freeze[name])
            assert h==expected
    protected={}
    for name,scope,names in [
        ('skill_policy.py',None,['rotation','relative_tilt','tilt_correction','rotate_pose_about_point','start_vectors','face_correction']),
        ('skill_verify.py',None,['seated','seated_min_tip','jam_kind','inhand_ok','episode_verdict','stalled','correction_lowload_metrics']),
        ('hdmi_lab.py','run_g2b',['force','squeeze','loosen','settle','travel','straight_qs','jacobian','shift','rotate_about_tip','skill_start_setup'])]:
        old=functions(ROOT/'s1b_pre_withdraw_source'/name,scope);new=functions(BASE/'hdmi_gates'/name,scope)
        for fn in names:protected[f'{name}:{fn}']=ast.dump(old[fn])==ast.dump(new[fn])
    assert all(protected.values())
    pngs={}
    for name in ['fig_s1b_grid.png','fig_s1b_edge_corrections.png','fig_s1b_withdraw_residual.png','video_s1b_face.png']:
        p=OUT/name;im=Image.open(p)
        assert 850<=im.width<=1000 and all(abs(d-150)<.1 for d in im.info['dpi'])
        pngs[name]=dict(width=im.width,height=im.height,dpi=im.info['dpi'],bytes=p.stat().st_size)
    video=OUT/'video_s1b_face.mp4'
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=codec_name,pix_fmt,width,height,r_frame_rate','-show_entries','format=duration,size','-of','json',str(video)]))
    st=probe['streams'][0]
    assert st['codec_name']=='h264' and st['pix_fmt']=='yuv420p' and st['width']==960 and st['r_frame_rate']=='12/1'
    assert int(probe['format']['size'])<=12_000_000
    data=video.read_bytes();offset=0;atoms=[]
    while offset+8<=len(data):
        size,tag=struct.unpack('>I4s',data[offset:offset+8]);tag=tag.decode('ascii')
        if size==1:size=struct.unpack('>Q',data[offset+8:offset+16])[0]
        if size==0:size=len(data)-offset
        assert size>=8;atoms.append((tag,offset));offset+=size
    assert next(p for t,p in atoms if t=='moov')<next(p for t,p in atoms if t=='mdat')
    subprocess.run(['ffmpeg','-v','error','-threads','4','-i',str(video),'-f','null','-'],check=True)
    result=dict(tests=test_summary,original_before_video_source_frozen=True,flag_added_after_video=True,
                serialized_run_count=len(runs),rc143_attempts=sum(r['returncode']==143 for r in runs),
                protected_functions=protected,pngs=pngs,video=probe,faststart=True,video_fully_decoded=True)
    (ROOT/'s1b_final_validation.json').write_text(json.dumps(result,indent=2)+'\n')
    return report,result


def fmt(x):
    if x is None:return 'N/A'
    if isinstance(x,bool):return 'T' if x else 'F'
    if isinstance(x,float):return f'{x:.6f}'
    return str(x)


def status_text(report,validation,process_checks):
    rows=report['conditions'];s=report['smoke_review'];p=report['provisional'];v=report['video']['metadata']
    mismatches=report['seating_mismatches']
    text=['DONE','','Executed the original 18 face conditions, then the original 18 none conditions, then the original-code S1(b) video. Only AFTER that video completed was the default-off withdraw-residual flag added and the 18 face conditions rerun. No none or video reruns were done for the new end step. All requested conditions are retained, including setup_failed records.',
        '', 'Measurement decisions:',
        '- Per-correction acceptance uses inhand_lowload_change_deg <0.2 deg: first reference is the pre-push baseline; later references are the previous post-correction low-load row. Post-motion windows end before re-push; select the last <=2 N row. In-hole windows without such a row use the lowest-force row and report its force. Low-load axial/lateral changes and both reference steps/forces are in s1b_corrections.tsv.',
        '- whole_loaded_to_unloaded_deg remains logged and reported for information only; it includes elastic recovery from releasing preload and is not a correction rejection criterion.',
        '- Axial assessment uses unloaded residual, never the loaded peak. Loaded axial/rotation peaks are reference columns over insertion and seat confirmation, before unloading.',
        '- Original residual_axial_mm while the plug remains inside the hole is confounded by hole friction. It is retained separately from residual_axial_out_mm.',
        '- New end step: command-referenced straight withdrawal along the hole normal, unchanged gripper, clearance >=0.5 mm above the top and |F| <=0.5 N, then a 0.3 sim-s hold. If settling loses that fixed clearance/force target it is reached again and the hold is repeated (bounded to four cycles); residual values never control this loop.',
        '- Provisional REPORTING ONLY: signed residual_axial_out_mm <=0.3 mm and residual_inhand_rot_out_deg <0.2 deg, with a valid out-of-hole hold. This is not a policy/user gate and does not block or trigger reruns.',
        f"- Accepted prior smoke was reevaluated without a simulator rerun: low-load {s['inhand_lowload_change_deg']:.6f} deg, whole-loaded-to-unloaded {s['whole_loaded_to_unloaded_deg']:.6f} deg (informational). Its {s['residual_axial_inhole_mm']:.6f} mm at {s['force_N']:.6f} N is explicitly confounded by hole friction.",
        '', 'Observed seating fractions on the requested seed-1 conditions (setup_failed included):',
        '| Dataset | Attempts | Threshold | Confirmed | Legacy | Setup failed |', '|---|---:|---:|---:|---:|---:|']
    for stage in ['face','none','face_withdraw']:
        d=report['oracles'][stage];subset=[r for r in rows if r['oracle']==stage]
        rates=[f"{round(d[k]*18)}/18 ({100*d[k]:.2f}%)" for k in ['threshold_rate','confirmed_rate','legacy_rate']]
        text.append(f"| {stage} | 18 | {' | '.join(rates)} | {sum(r['outcome']=='setup_failed' for r in subset)} |")
    measured=[r for r in report['comparison'] if r['seating_measurement_pair_available']]
    text += ['',f"Withdraw/original comparison: {len(measured)} conditions have paired seating measurements; {sum(r['seating_outcomes_match'] for r in measured)} of those match all threshold/confirmed/legacy/outcome records. {18-len(measured)} lack a paired measurement (setup failure remains explicit). Outcome-record mismatches among all 18: {', '.join(mismatches) if mismatches else 'NONE'}. No mismatching result was selectively retried.",
        f"Provisional out-of-hole assessment: {p['measured']} valid measurements, {p['passed']} provisional passes, {p['measured']-p['passed']} provisional non-passes, {p['not_measured']} not measured/invalid. These counts do not stop the workflow.",
        '', 'Original per-condition results:',
        'T/C/L = threshold / confirmed / legacy. Whole is informational; Low is the maximum per-correction low-load SO(3) change. Edge errors list each correction after offset mm / tilt deg. Inside/unload residual is NOT a free-space slip measurement.',
        '| Oracle | Condition | Outcome | T/C/L | Edge/in-hole | Edge after mm/deg | Low deg | Whole info deg | Loaded axial/rot mm/deg | Original residual mm @ N | Hold-end tip mm |',
        '|---|---|---|---|---|---|---:|---:|---|---|---:|']
    for r in rows:
        if r['oracle']=='face_withdraw':continue
        errors=json.loads(r['edge_after_errors'])
        errors='; '.join(f"{fmt(c['offset_mm'])}/{fmt(c['tilt_deg'])}" for c in errors) or '-'
        text.append('| '+' | '.join(map(str,[r['oracle'],r['condition'],r['outcome'],
            '/'.join(fmt(r[k]) for k in ['threshold','confirmed','legacy']),
            f"{fmt(r['edge_corrections'])}/{fmt(r['in_hole_corrections'])}",errors,
            fmt(r['max_lowload_inhand_deg']),fmt(r['whole_loaded_to_unloaded_deg']),
            f"{fmt(r['loaded_peak_axial_mm'])}/{fmt(r.get('loaded_peak_inhand_deg'))}",
            f"{fmt(r['residual_axial_before_withdraw_mm'])} @ {fmt(r['residual_force_N'])}"+(' (hole friction)' if r['residual_plug_still_in_hole'] else ''),
            fmt(r['final_min_tip_mm'])]))+' |')
    text += ['', 'Withdraw-residual face rerun (all criteria in the Provisional column are reporting only):',
        '| Condition | T/C/L | Axial out mm | Rot out deg | Force N | Gap above top mm | Hold s | Provisional | Loaded peaks mm/deg (reference) | Original record match |',
        '|---|---|---:|---:|---:|---:|---:|---|---|---|']
    paired={r['condition']:r for r in report['comparison']}
    for r in rows:
        if r['oracle']!='face_withdraw':continue
        d=r.get('residual_out_min_tip_depth_mm');grade=r.get('withdraw_provisional_accepted')
        grade='N/A' if grade is None else 'PROVISIONAL PASS' if grade else 'PROVISIONAL NON-PASS'
        match=paired[r['condition']]
        match_text='MATCH' if match['outcome_records_match'] else 'MISMATCH'
        if not match['seating_measurement_pair_available']:match_text+=' (setup/no pair)'
        text.append('| '+' | '.join(map(str,[r['condition'],'/'.join(fmt(r[k]) for k in ['threshold','confirmed','legacy']),
            fmt(r.get('residual_axial_out_mm')),fmt(r.get('residual_inhand_rot_out_deg')),fmt(r.get('residual_out_force_N')),
            fmt(-d if d is not None else None),fmt(r.get('residual_out_hold_s')),grade,
            f"{fmt(r['loaded_peak_axial_mm'])}/{fmt(r.get('loaded_peak_inhand_deg'))}",match_text]))+' |')
    text += ['', 'Artifacts and captions:',
        '- analysis_s1b.json; s1b_conditions.tsv: all 54 original/withdraw condition records, including setup accuracy, original inside-hole residual note, loaded reference peaks and provisional out residuals.',
        '- s1b_corrections.tsv: every correction, geometry errors, low-load SO(3)/axial/lateral change, before/after steps and forces, minimum-force fallback, informational whole change and rotation-only change.',
        '- s1b_withdraw_comparison.tsv: per-condition original versus withdraw threshold/confirmed/legacy/outcome records and mismatch flag.',
        '- s1b_launches.tsv: every original, video and withdraw launch, exact argv, UTC start, return code and wall runtime; failed rc143 attempts, if any, are retained separately and never selected by result quality.',
        '- fig_s1b_grid.png：原始 18 條件的孔口真值上界與無修正結果；同時列出門檻、到底、舊制、深度與修正次數，設定失敗不隱藏。',
        '- fig_s1b_edge_corrections.png：每次孔口修正前後偏移／傾角；0.2 mm／0.15 deg 方框與範數圓，低載荷變化為判據，載荷解除變化僅供資訊。',
        '- fig_s1b_withdraw_residual.png：載荷峰值為灰色參考柱，孔外殘留為藍柱；0.3 mm／0.2 deg 虛線僅是暫定報告標準，缺測明確標示。條件編號對應 TSV 的 1–18。',
        f"- video_s1b_face.mp4 / video_s1b_face.png：offset 1.0 mm、dir 0 的孔口修正、推進、到底確認與原始卸力；{v['outcome']}、{v['corrections']} 次修正，hold-end min-tip {v['final_min_tip_depth_mm']:.6f} mm，與原 grid outcome/correction count 相符={v['matches_grid_outcome_and_correction_count']}。{v['size_bytes']} bytes、{v['output_duration_s']:.3f} s、960×900、12 fps、H.264/yuv420p/faststart，標示 0.5 倍速。影片在新增 flag 之前完成，未用 withdraw rerun 取代。",
        'All PNGs use Traditional Chinese, Noto Sans CJK JP, white background and 150 dpi; dimensions/bytes are in s1b_final_validation.json. Representative images were inspected visually.',
        '', 'Files changed in this work:',
        '- hdmi_gates/skill_verify.py: tested successive-low-load correction metric, fixed clearance/force readiness, out-of-hole SO(3)/axial metrics and provisional reporting fields; existing gates are unchanged.',
        '- hdmi_gates/hdmi_lab.py: logging of low-load and informational whole metrics; default-off --skill-withdraw-residual end measurement only after insertion/confirmation/unload. It does not command the gripper or alter insertion actions.',
        '- hdmi_gates/skill_s1b_run.py: same serialized launcher, rc143 retry once; withdraw stage adds only --skill-withdraw-residual and publishes selected attempts under grid_s1b_withdraw while preserving raw s1b_runs/s1b_withdraw/.',
        '- hdmi_gates/skill_analyze.py, skill_figures.py: low-load/reference reporting, out-residual fields and figure. Existing C1-C5 outputs were preserved.',
        '- hdmi_gates/skill_s1b_report.py, skill_s1b_finalize.py (new): reproducible consolidated tables, paired comparison, validation and final atomic status replacement.',
        '- tests/test_skill_verify.py, test_skill_policy.py, test_skill_analyze.py: low-load window selection, default-off parser and motion behavior, fixed straight withdrawal/hold, no motion retry on provisional failure, cap handling and unload-aware reporting.',
        '- var/hdmi_gates/skill/s1b_finish_original.py (new): waited for the untouched original queue, verified frozen source, then recorded/rendered the planned video before enabling any new measurement.',
        '- Generated data/reports/logs under var/hdmi_gates/skill/ and var/hdmi_gates/report/skill_fig/. Original source snapshots, accepted smoke and previous BLOCKED status are retained as historical evidence; current smoke_report.json uses the corrected method.',
        '', 'Execution notes:',
        '- The original 36 runs and video retained identical capture-code hashes through video completion. The withdraw flag was added/tested only afterward. Source snapshots and the frozen-source/video-done JSON establish this ordering.',
        '- The original queue was never killed, signalled, reset or modified. One CPU-only supervisory shell had raw source text in its argv containing run_lab, causing a false-positive safety wait. Only that CPU monitor (started by this task) was interrupted and restarted with a clean exec argv; the original queue resumed itself. The wait snapshots and archived monitor log preserve this event.',
        '- Before every actual launch both requested ps commands were recorded. Any matching process was waited for, and every actual child PID had DISPLAY=:0 verified in /proc. No process belonging to anyone else was touched.',
        '- No simulation was selectively retried for a failed setup, a provisional non-pass or a seating mismatch. Only rc143 triggers the required once-only retry.',
        '- No friction, squeeze algorithm, force limits, gate thresholds, Isaac engine source or pre-insertion skill policy tuning was performed. No git commit/stash/reset/switch operation was used.',
        '', 'Exact top-level commands (cwd=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot):',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_run.py inspect --directory var/hdmi_gates/skill/s1b_smoke/try1/attempt1',
        'OMP_NUM_THREADS=4 conda run --no-capture-output -n env_gr00t python hdmi_gates/skill_s1b_run.py grid > var/hdmi_gates/skill/s1b_grid_queue.log 2>&1',
        'exec env OMP_NUM_THREADS=4 conda run --no-capture-output -n env_gr00t python var/hdmi_gates/skill/s1b_finish_original.py > var/hdmi_gates/skill/s1b_finish_original.log 2>&1',
        'Video subcommand: conda run --no-capture-output -n env_gr00t python hdmi_gates/skill_s1b_run.py video',
        'Video render: OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/render_skill_video.py var/hdmi_gates/skill/video_s1b_face/attempt1 var/hdmi_gates/report/skill_fig/video_s1b_face.mp4',
        'exec env OMP_NUM_THREADS=4 conda run --no-capture-output -n env_gr00t python hdmi_gates/skill_s1b_run.py withdraw > var/hdmi_gates/skill/s1b_withdraw_queue.log 2>&1',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_report.py',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_figures.py --s1b',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python -m pytest tests/test_g3.py tests/test_g2b_analyze.py tests/test_g2c_analyze.py tests/test_skill_verify.py tests/test_skill_policy.py tests/test_skill_analyze.py -q',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_finalize.py',
        'OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_finalize.py --write-status',
        '', 'Per-attempt Isaac runtimes (exact argv and UTC times in s1b_launches.tsv):',
        '| Dataset | Condition | Attempt | rc | Wall s |', '|---|---|---:|---:|---:|']
    for r in report['runs']:
        text.append(f"| {r['stage']} | {r['condition_id']} | {r['attempt']} | {r['returncode']} | {r['runtime_s']:.3f} |")
    text += ['', f"Total actual Isaac attempts in these batches: {len(report['runs'])}; summed run wall time {sum(r['runtime_s'] for r in report['runs']):.3f} s; rc143 attempts {validation['rc143_attempts']}. Accepted prior smoke was reused without a new run. CPU video encoding: {v['render_runtime_s']:.3f} s.",
        '', 'Validation and limits:',validation['tests'],
        'The tests cover the low-load selector (last <=2 N, previous post-correction reference, minimum-force in-hole fallback, exclusion of push/unload), SO(3) wraparound, clearance sign, 0.3 s hold, default-off behavior, cap stop and provisional failure not affecting actions.',
        'Protected function/action helpers, source chronology and serialization passed validation. Video codec/size/dimensions/fps/faststart and full decode passed. No simulator result is inferred for setup_failed or an invalid withdrawal measurement.',
        'These are single seed-1 episodes per requested condition, not an estimated stochastic success rate or a claim of bitwise simulator determinism. Paired seating mismatches are explicitly retained. Hole friction confounds the original in-hole residual; out-of-hole measurements reduce that confound but remain provisional grasp-pose measurements, not direct gel-surface sliding measurements.',
        'Final ps snapshots are saved in s1b_final_process_checks.json. No hdmi_lab process of this task remains running. Status was written to a same-directory temp file, flushed/fsynced, and renamed into CODEX_S1B_STATUS as the final artifact write.']
    return '\n'.join(text)+'\n'


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--write-status',action='store_true');a=parser.parse_args()
    if not a.write_status:
        report,validation=validate()
        paths=[ROOT/'analysis_s1b.json',ROOT/'s1b_withdraw_tests_final.log']+[OUT/n for n in validation['pngs']]+[OUT/'video_s1b_face.mp4']
        validation['artifact_sha256']={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        (ROOT/'s1b_final_validation.json').write_text(json.dumps(validation,indent=2)+'\n')
        print(json.dumps(dict(oracles=report['oracles'],provisional=report['provisional'],mismatches=report['seating_mismatches'],tests=validation['tests']),indent=2))
        return
    report=read(ROOT/'analysis_s1b.json');validation=read(ROOT/'s1b_final_validation.json')
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in validation['artifact_sha256'].items()),'Validation is stale'
    ours={p['pid'] for r in report['runs'] for p in r['verified']}
    for pid in ours:
        try:tokens=Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError,ProcessLookupError):continue
        assert not any(t.endswith(b'/hdmi_lab.py') for t in tokens),f'Own HDMI process still alive: {pid}'
    checks=[]
    for command in ['ps -ef | grep "[h]dmi_lab"','ps -ef | grep -E "[h]dmi_lab|[r]un_lab"']:
        r=subprocess.run(command,shell=True,text=True,capture_output=True)
        checks.append(dict(command=command,stdout=r.stdout,returncode=r.returncode))
    (ROOT/'s1b_final_process_checks.json').write_text(json.dumps(checks,indent=2)+'\n')
    body=status_text(report,validation,checks)
    temporary=ROOT/'CODEX_S1B_STATUS.tmp'
    with temporary.open('w') as f:f.write(body);f.flush();os.fsync(f.fileno())
    os.replace(temporary,ROOT/'CODEX_S1B_STATUS')
    print('Atomically replaced CODEX_S1B_STATUS last; first line DONE.')

if __name__=='__main__':main()
