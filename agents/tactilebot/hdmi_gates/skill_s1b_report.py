"""Rebuild S1(b) tables from selected-condition reports; no simulation imports.

OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_s1b_report.py
"""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
import skill_analyze as A
import skill_verify as V
from skill_s1b_run import conditions
BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'var/hdmi_gates/skill'


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def write_table(path,rows):
    if not rows:return
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w') as f:
        w=csv.DictWriter(f,fields,delimiter='\t');w.writeheader();w.writerows(rows)


def build(root):
    summaries={};table=[];corrections=[];runs=[]
    stages=[('s1b','face'),('s1b_s0','none')]
    if (root/'grid_s1b_withdraw').exists():stages.append(('s1b_withdraw','face_withdraw'))
    if (root/'grid_s1b_withdraw_tiltfix').exists():stages.append(('s1b_withdraw_tiltfix','face_withdraw_tiltfix'))
    for stage,oracle in stages:
        directory=root/f'grid_{stage}'
        if not directory.exists():continue
        report=A.analyze(directory)
        by_name={Path(e['file']).parent.name:e for e in report['episodes']}
        planned=5 if stage=='s1b_withdraw_tiltfix' else 18
        summaries[oracle]=dict(planned=planned,recorded=len(by_name),complete=len(by_name)==planned,
            threshold_rate=report['success_rate_new'] if len(by_name)==planned else None,
            confirmed_rate=report['success_rate_confirmed'] if len(by_name)==planned else None,
            legacy_rate=report['success_rate_legacy'] if len(by_name)==planned else None)
        for number,condition in enumerate(conditions(),1):
            name,offset,od,tilt,td=condition
            x=by_name.get(name)
            if x is None:continue
            r=dict(oracle=oracle,condition_number=number,condition=name,offset_mm=offset,offset_dir_deg=od,
                tilt_deg=tilt,tilt_dir_deg=td,setup_valid=(x.get('start') or {}).get('valid'),
                setup_offset_error_mm=(x.get('start') or {}).get('offset_error_mm'),
                setup_tilt_error_deg=(x.get('start') or {}).get('tilt_error_deg'),outcome=x['outcome'],threshold=x.get('truth_seated'),
                confirmed=x.get('seated_confirmed'),legacy=x.get('seated_legacy'),
                edge_corrections=x.get('edge_corrections'),in_hole_corrections=x.get('in_hole_corrections'),
                max_lowload_inhand_deg=x.get('max_inhand_rotation_per_correction_deg'),
                lowload_all_accepted=x.get('inhand_lowload_all_accepted'),
                whole_loaded_to_unloaded_deg=x.get('max_whole_loaded_to_unloaded_deg'),
                loaded_peak_axial_mm=x.get('peak_axial_offset_mm'),
                residual_axial_before_withdraw_mm=x.get('residual_axial_mm'),residual_force_N=x.get('unload_force_N'),
                residual_note=x.get('residual_axial_note'),residual_plug_still_in_hole=x.get('residual_plug_still_in_hole'),
                edge_after_errors=json.dumps([dict(offset_mm=c.get('offset_after_mm'),tilt_deg=c.get('tilt_after_deg'),accepted=c.get('edge_accepted')) for c in x.get('edge_correction_errors',[])]),
                final_min_tip_mm=x.get('final_min_tip_depth_mm'),
                confirmation_force_N=x.get('confirmation_force_N'),source=x['file'])
            source=directory/name/'source.json'
            if source.exists():
                raw=Path(json.loads(source.read_text())['directory'])
                for p in sorted(raw.parent.glob('attempt*/launch.json')):
                    runs.append(dict(**json.loads(p.read_text()),stage=oracle,condition_id=name))
            raw_file=Path(x['file'])
            if raw_file.suffix=='.npy':
                e=np.load(raw_file,allow_pickle=True)[x.get('episode',0)]
                r['baseline_step']=e['trace'][0]['step'];r['baseline_force_N']=e['trace'][0]['truth_force_N']
                policy=e['trace'][:e.get('terminal_trace_rows',len(e['trace']))]
                metrics=V.correction_lowload_metrics(policy,e['corrections'])
                if policy:
                    R0=V.rotation(policy[0]['truth_inhand_rotvec_deg'])
                    r['loaded_peak_inhand_deg']=max(float(np.rad2deg(np.arccos(np.clip((np.trace(R0.T@V.rotation(t['truth_inhand_rotvec_deg']))-1)/2,-1,1)))) for t in policy)
                for i,(c,m) in enumerate(zip(e['corrections'],metrics),1):
                    cr=dict(oracle=oracle,condition=name,index=i,kind=c['kind'],
                        whole_loaded_to_unloaded_deg=m['whole_loaded_to_unloaded_deg'],
                        inhand_lowload_change_deg=m['inhand_lowload_change_deg'],
                        accepted=m['inhand_lowload_accepted'],axial_change_mm=m['inhand_lowload_axial_change_mm'],
                        lateral_change_mm=m['inhand_lowload_lateral_change_mm'],
                        before_step=(m['inhand_lowload_before'] or {}).get('step'),
                        before_force_N=(m['inhand_lowload_before'] or {}).get('force_N'),
                        after_step=(m['inhand_lowload_after'] or {}).get('step'),
                        after_force_N=(m['inhand_lowload_after'] or {}).get('force_N'),
                        minimum_force_fallback=(m['inhand_lowload_after'] or {}).get('minimum_force_fallback'),
                        offset_after_mm=float(np.linalg.norm(c['after']['truth_tip_offset_xy_mm'])),
                        tilt_after_deg=float(np.linalg.norm(c['after']['truth_rel_tilt_deg'])),
                        edge_accepted=c.get('edge_accepted'),rotation_only_deg=A.correction_change(c))
                    corrections.append(cr)
                for key in ['residual_axial_out_mm','residual_inhand_rot_out_deg','residual_out_force_N',
                            'residual_out_min_tip_depth_mm','residual_out_hold_s','residual_out_step','withdraw_clear_hold_cycles',
                            'withdraw_residual_outcome','withdraw_residual_valid','withdraw_provisional_accepted']:
                    r[key]=e.get(key)
            table.append(r)
    original={r['condition']:r for r in table if r['oracle']=='face'}
    paired=[]
    for r in table:
        if r['oracle']!='face_withdraw':continue
        old=original.get(r['condition'])
        if old is None:continue
        keys=['outcome','threshold','confirmed','legacy']
        match=all(old[k]==r[k] for k in keys)
        measured=old['outcome']!='setup_failed' and r['outcome']!='setup_failed'
        paired.append(dict(condition=r['condition'],outcome_records_match=match,
            seating_measurement_pair_available=measured,seating_outcomes_match=match if measured else None,
            original={k:old[k] for k in keys},withdraw={k:r[k] for k in keys},
            original_depth_mm=old['final_min_tip_mm'],withdraw_depth_mm=r['final_min_tip_mm']))
    video_selection=root/'video_s1b_face/selected_attempt.json'
    video_meta=root.parent/'report/skill_fig/video_s1b_face.json'
    video={}
    if video_selection.exists():
        selected=json.loads(video_selection.read_text())
        video['selection']=selected
        for p in sorted(Path(selected['directory']).parent.glob('attempt*/launch.json')):
            runs.append(dict(**json.loads(p.read_text()),stage='video',condition_id='o1_d0_t0'))
    if video_meta.exists():video['metadata']=json.loads(video_meta.read_text())
    out_rows=[r for r in table if r['oracle']=='face_withdraw']
    provisional=dict(reporting_only=True,planned=18,recorded=len(out_rows),pending=18-len(out_rows),criteria='Signed residual_axial_out_mm <=0.3 and residual_inhand_rot_out_deg <0.2; valid out-of-hole hold required.',
        measured=sum(r.get('withdraw_residual_valid') is True for r in out_rows),
        passed=sum(r.get('withdraw_provisional_accepted') is True for r in out_rows),
        not_measured=sum(r.get('withdraw_residual_valid') is not True for r in out_rows))
    tilt_rows=[r for r in table if r['oracle']=='face_withdraw_tiltfix']
    provisional_tiltfix=dict(reporting_only=True,planned=5,recorded=len(tilt_rows),pending=5-len(tilt_rows),
        criteria=provisional['criteria'],measured=sum(r.get('withdraw_residual_valid') is True for r in tilt_rows),
        passed=sum(r.get('withdraw_provisional_accepted') is True for r in tilt_rows),
        not_measured=sum(r.get('withdraw_residual_valid') is not True for r in tilt_rows))
    smoke_path=root/'s1b_smoke/try1/smoke_report.json'
    smoke={}
    if smoke_path.exists():
        raw_smoke=json.loads(smoke_path.read_text());sc=raw_smoke['corrections'][0]
        smoke=dict(passed=raw_smoke['passed'],inhand_lowload_change_deg=sc['inhand_lowload_change_deg'],
            whole_loaded_to_unloaded_deg=sc['whole_loaded_to_unloaded_deg'],
            residual_axial_inhole_mm=raw_smoke['seating']['residual_axial_mm'],
            force_N=raw_smoke['seating']['unload_force_N'],note='Confounded by hole/wall friction; not out-of-hole residual.')
    result=dict(smoke_review=smoke,oracles=summaries,conditions=table,corrections=corrections,comparison=paired,
        seating_mismatches=[r['condition'] for r in paired if not r['outcome_records_match']],
        provisional=provisional,provisional_tiltfix=provisional_tiltfix,video=video,runs=sorted(runs,key=lambda r:r['start_epoch']),
        measurement_notes=[
            'Axial acceptance uses unloaded residual, never the loaded peak. Loaded peak columns are reference only.',
            'Original residual measured while the plug is still in the hole is confounded by hole/wall friction.',
            'Whole loaded-to-unloaded SO(3) change is informational; correction acceptance uses successive low-load poses.',
            'Out-of-hole acceptance is provisional reporting only: signed axial residual <=0.3 mm and SO(3) residual <0.2 deg.'])
    write_json(root/'analysis_s1b.json',result)
    write_table(root/'s1b_conditions.tsv',table)
    write_table(root/'s1b_corrections.tsv',corrections)
    write_table(root/'s1b_withdraw_comparison.tsv',[dict(condition=r['condition'],match=r['outcome_records_match'],measured_pair=r['seating_measurement_pair_available'],
        original=json.dumps(r['original']),withdraw=json.dumps(r['withdraw']),original_depth_mm=r['original_depth_mm'],withdraw_depth_mm=r['withdraw_depth_mm']) for r in paired])
    write_table(root/'s1b_launches.tsv',[dict(stage=r['stage'],condition=r['condition_id'],attempt=r['attempt'],
        returncode=r['returncode'],runtime_s=r['runtime_s'],start_utc=r['start_utc'],command=json.dumps(r['command'])) for r in result['runs']])
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);a=p.parse_args()
    result=build(a.root);print(json.dumps(result['oracles'],indent=2))

if __name__=='__main__':main()
