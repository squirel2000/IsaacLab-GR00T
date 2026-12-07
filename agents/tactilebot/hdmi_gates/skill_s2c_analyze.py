"""Saved probe smoke evidence; truth only evaluates sensor events/slip, never controls."""
import argparse,json
from pathlib import Path
import numpy as np
from skill_s1b_run import episode
from skill_policy import rotation
from skill_rim_probe import physics_estimate


def analyze(path):
    e=episode(Path(path))
    if e is None:raise ValueError('missing saved episode')
    results=[]
    from skill_s2_barrier_analysis import sensor_wrenches
    shifted,frame_check=sensor_wrenches(e)
    bias=np.asarray(e['compliant']['bias_f_N'])
    for probe in e.get('rim_probes',[]):
        rows=e['trace'][probe['start_row']:probe['end_row']];base=probe['label_start']
        R0=rotation(base['truth_inhand_rotvec_deg']);p0=np.asarray(base['truth_inhand_offset_mm'])
        opening=-np.asarray(base['truth_tip_offset_xy_mm']);norm=np.linalg.norm(opening)
        initial=e['trace'][0];final=e['trace'][-1]
        unloaded_mm=float(np.linalg.norm(np.asarray(final['truth_inhand_offset_mm'])-initial['truth_inhand_offset_mm']))
        Rfree=rotation(initial['truth_inhand_rotvec_deg']).T@rotation(final['truth_inhand_rotvec_deg'])
        unloaded_deg=float(np.rad2deg(np.arccos(np.clip((np.trace(Rfree)-1)/2,-1,1))))
        changes=[np.asarray(r['truth_inhand_offset_mm'])-p0 for r in rows]
        angles=[float(np.rad2deg(np.arccos(np.clip((np.trace(R0.T@rotation(r['truth_inhand_rotvec_deg']))-1)/2,-1,1))))for r in rows]
        block=shifted[probe['start_row']:probe['end_row'],:3]
        raw=block+bias
        peak_ft=max(float(np.max(np.linalg.norm(block[:,:2],axis=1))),float(np.max(np.linalg.norm(raw[:,:2],axis=1))))if len(block)else 0.
        peak_fz=max(float(np.max(abs(block[:,2]))),float(np.max(abs(raw[:,2]))))if len(block)else 0.
        legs=[]
        for event in probe['legs']:
            direction=np.asarray(event['direction']);angle=float(np.rad2deg(np.arccos(np.clip(direction@opening/norm,-1,1))))if norm>1e-8 else None
            samples=[r for r in rows if r.get('rim_probe',{}).get('leg')==event['leg']]
            legs.append(dict(**event,angle_to_true_opening_deg=angle,samples=len(samples)))
        estimate=physics_estimate(probe['legs'])
        end=changes[-1]if changes else np.zeros(3);end_angle=angles[-1]if angles else 0.
        results.append(dict(mode=probe['mode'],status=probe['status'],quality_valid=probe['quality_valid'],
            duration_sim_s=probe['duration_sim_s'],conditioning_sim_s=probe.get('conditioning_sim_s',0.),
            duration_total_sim_s=probe.get('duration_total_sim_s',probe['duration_sim_s']),wall_s=probe['wall_s'],
            peak_axial_force_N=max(peak_fz,probe['peak_axial_force_N']),
            controller_reported_peak_axial_N=probe['peak_axial_force_N'],force_frame_check=frame_check,
            peak_tangential_force_N=max(peak_ft,probe.get('peak_tangential_force_N',max((float(np.linalg.norm(r.get('rim_probe',{}).get('raw_force_tip_N',[0,0,0])[:2]))for r in rows),default=0.))),
            conditioning_peak_axial_N=probe.get('conditioning_peak_axial_N'),
            label_offset_xy_mm=base['truth_tip_offset_xy_mm'],label_tilt_deg=base['truth_rel_tilt_deg'],legs=legs,
            post_unload_change_from_episode_baseline_mm=unloaded_mm,post_unload_change_from_episode_baseline_deg=unloaded_deg,
            post_unload_force_N=final['truth_force_N'],post_unload_min_tip_depth_mm=final['truth_min_tip_depth_mm'],
            raw_peak_inhand_translation_mm=max((float(np.linalg.norm(x))for x in changes),default=0.),
            raw_peak_inhand_rotation_deg=max(angles,default=0.),end_inhand_translation_mm=float(np.linalg.norm(end)),
            end_inhand_rotation_deg=end_angle,provisional_no_slip=bool(np.linalg.norm(end)<=.3 and end_angle<=.2 and probe['status']!='marker_slip'),
            no_slip_note='end vs probe-start low-force in-hand pose, <=0.3 mm / 0.2 deg; raw loaded peaks separately reported; not an irreversible-slip measurement',
            physics_estimate=None if estimate is None else estimate.tolist()))
    return dict(path=str(path),seed=e['seed'],outcome=e['outcome'],probe_count=len(results),probes=results)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--episodes',nargs='+',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    with a.output.open('x')as f:json.dump(dict(episodes=[analyze(path)for path in a.episodes]),f,indent=2,allow_nan=False)
