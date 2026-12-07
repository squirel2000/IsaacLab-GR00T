"""Build inspectable summaries and contact sheets from opt-in diagnosis artifacts."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

from openarm_agent.diag.diagnostics import project, serial

FONT = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 14)


def load_rows(path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def tile(rgb, label):
    out = Image.new('RGB', (480, 396), '#fafafa')
    out.paste(Image.fromarray(rgb).resize((480, 360)), (0, 36))
    ImageDraw.Draw(out).text((5, 4), label, fill='black', font=FONT)
    return out


def sheet(tiles, path, cols=4):
    if not tiles:
        return
    out = Image.new('RGB', (480*cols, 396*((len(tiles)+cols-1)//cols)), 'white')
    for i, t in enumerate(tiles):
        out.paste(t, (i % cols*480, i//cols*396))
    out.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', type=Path)
    ap.add_argument("--debug_gt", action="store_true", help="Explicit opt-in to offline diagnosis using saved GT.")
    args = ap.parse_args()
    if not args.debug_gt:
        ap.error("--debug_gt is required for this GT-based offline diagnostic")
    root = args.root
    a_rows, prompt_rows, blind_tiles, all_tiles, sweep_tiles = [], [], [], [], []
    review_path = root/"mask_review.json"
    review = json.loads(review_path.read_text()) if review_path.exists() else {}
    for sd in sorted((root/'A_r2_measure/debug_perception').glob('*')):
        calls = sorted(sd.glob('call_*'))
        for ci, call in enumerate(calls[3:]):
            d = json.loads((call/'details.json').read_text())
            o = d['objects'][0]
            cap = dict(np.load(call/'capture.npz'))
            center = np.asarray(cap['gt_mug_pos_w']) + Rotation.from_quat(cap['gt_mug_quat_w'][[1, 2, 3, 0]]).apply([0, 0, .04])
            proj = project(center, cap)
            uv = proj['uv']
            observed = float(cap['left_depth'][int(uv[1]), int(uv[0])]) if proj['inside'] else None
            row = {'seed': int(sd.name), 'call': call.name, 'postplace_index': ci,
                   'found': o['sam3']['found'], 'score': o['sam3'].get('score'),
                   'points_before': o.get('points_before'), 'points_after': o.get('points_after'),
                   'estimate_ok': o.get('estimate', {}).get('ok'),
                   'has_handle': 'handle_yaw_deg' in o.get('estimate', {}),
                   'gt_origin_inside': d['gt_mug_pixel']['inside'], 'gt_body_center_pixel': uv,
                   'gt_body_center_inside': proj['inside'], 'center_depth_m': proj['depth_m'],
                   'observed_depth_m': observed, 'center_foreground_margin_mm': (proj['depth_m'] - observed)*1000 if observed else None,
                   'path': str(call.relative_to(root))}
            a_rows.append(row)
            rgb = cap['left_rgb'].copy()
            baseline = rgb.copy()
            mask_path = call/'mug_mask.png'
            if mask_path.exists():
                mask = np.asarray(Image.open(mask_path)) > 0
                baseline[mask] = .5*baseline[mask] + .5*np.array([255, 20, 50])
            im = Image.fromarray(baseline)
            draw = ImageDraw.Draw(im)
            if proj['inside']:
                u, v = uv
                draw.line((u-6, v, u+6, v), fill='cyan', width=2)
                draw.line((u, v-6, u, v+6), fill='cyan', width=2)
            for p in d['left_link_pixels']:
                if p['inside']:
                    u, v = p['uv'];draw.ellipse((u-2, v-2, u+2, v+2), fill='lime')
            label = f'{sd.name} {call.name} black mug .2: {row["score"]:.3f}'
            first = tile(np.asarray(im), label)
            all_tiles.append(first)
            results_path = call/'prompt_sweep/results.json'
            if results_path.exists():
                rs = json.loads(results_path.read_text())
                call_tiles = []
                for r in rs:
                    prompt_rows.append({'seed': int(sd.name), 'call': call.name, 'prompt': r['prompt'],
                        'min_score': r['min_score'], 'found': r['found'], 'score': r['info'].get('score'),
                        'points_before': r.get('points_before'), 'points_after': r.get('points_after'),
                        'estimate_ok': r.get('estimate', {}).get('ok'),
                        'raw_center_gt_error_mm': r.get('raw_center_gt_error_mm'),
                        'mask_pixels': r.get('mask_pixels'),
                        'mask_correctness_review': review.get(f'{sd.name}/{call.name}/{r["prompt"]}/{r["min_score"]}', 'no mask' if not r['found'] else 'unreviewed'), 'path': str((call/'prompt_sweep').relative_to(root))})
                    if r['min_score'] == .1:
                        overlay = call/'prompt_sweep'/(r['prompt'].replace(' ', '_')+'_0.1_overlay.png')
                        prompt_tile = tile(np.asarray(Image.open(overlay)) if overlay.exists() else rgb,
                            f'{sd.name} {r["prompt"]} .1: {r["info"].get("score",0):.3f} {r["found"]}')
                        sweep_tiles.append(prompt_tile)
                        call_tiles.append(prompt_tile)
                sheet(call_tiles,call/'prompt_sweep/review.png',cols=5)
                if not row['found']:
                    blind_tiles.append(first)
                    available = [r for r in rs if r['found']]
                    best = min(available, key=lambda r:r.get('raw_center_gt_error_mm',9999), default=None)
                    if best:
                        n=best['prompt'].replace(' ','_')+'_'+str(best['min_score'])+'_overlay.png'
                        alt=np.asarray(Image.open(call/'prompt_sweep'/n))
                        lab=f'{sd.name} {best["prompt"]} {best["min_score"]}: {best["info"]["score"]:.3f}'
                    else:
                        alt=rgb;lab=f'{sd.name}: all 10 prompt conditions missed'
                    blind_tiles.append(tile(alt,lab))
    b_rows=[]
    tracking_rows=[]
    for arm in ('B_base_open','B_r2_open','D_base_3445_tracking'):
        episodes={r['seed']:r for r in load_rows(root/arm/'episodes.jsonl')}
        api_calls=load_rows(root/arm/'calls.jsonl')
        for sd in sorted((root/arm/'debug_pick_trace').glob('*')):
            rows=load_rows(sd/'trace.jsonl')
            pick=[r for r in rows if r['stage'] in ('skill_pick','skill_pick:end')]
            if not pick:continue
            pos=np.asarray([r['poses']['mug_pos'] for r in pick]);eef=np.asarray([r['poses']['left_eef_pos'] for r in pick])
            rel=np.asarray([r['relative_pos'] for r in pick])
            # Largest index MCP target indicates the end of closing. Mimic DIP targets are not commanded.
            targets=np.asarray([r['joint_targets'] for r in pick]);j=pick[0]['joint_names'].index('L_index_mcp_pitch')
            max_target=targets[:,j].max();closed=np.flatnonzero(targets[:,j]>=max_target-.01)
            close=int(closed[0]) if len(closed) else 0
            seed=int(sd.name);ep=episodes.get(seed,{});rep=ep.get('checks',{}).get('repair',{})
            perception=rep.get('perception_err',[])
            pe=perception[1].get('mug',{}) if len(perception)>1 else {}
            po=pick[0].get('dr',{}).get('pose_offsets',{}).get('pick',{})
            target_z, closure_z_error, leave_z, endpoint_z_error = None, None, None, None
            base_call=next((c for c in api_calls if c.get('seed')==seed and c.get('fn')=='run_skills'
                           and 'left_mug_pick' in c.get('args',{}).get('flow',[])),None)
            if base_call:
                pose=base_call['args']['object_poses']['mug']
                rotation=Rotation.from_quat(np.asarray(pose['quat'])[[1,2,3,0]])
                # Exact constants from the pinned snapshot saved in provenance/snapshot_o6.py.
                target=np.asarray(pose['pos'])+rotation.apply([-.10527,.04290,.156])
                leave=target+rotation.apply(np.asarray(base_call['args']['pose_offsets']['pick']['leave_xyz'])+[0,0,.03])
                near_close=pick[max(0,close-1)]
                target_z=float(target[2]);leave_z=float(leave[2])
                closure_z_error=1000*(near_close['poses']['left_eef_pos'][2]-target_z)
                dt=pick[-1]['sim_elapsed_s']/pick[-1]['tick']
                duration=base_call['result']['steps']*dt
                endpoint=min(pick,key=lambda r:abs(r['sim_elapsed_s']-pick[0]['sim_elapsed_s']-duration))
                endpoint_z_error=1000*(endpoint['poses']['left_eef_pos'][2]-leave_z)
            b_rows.append({'reconstructed_target_z_m':target_z,'near_closure_z_error_mm':closure_z_error,
                'base_leave_command_z_m':leave_z,'base_endpoint_z_error_mm':endpoint_z_error,'seed':seed,'arm':arm,'samples':len(pick),'success':ep.get('success'),
                'error':rep.get('error'),'xy_error_mm':pe.get('xy_mm'),'yaw_error_deg':pe.get('yaw_deg'),
                'injected_mug_xy':pos[0,:2], 'initial_mug_mat_mm':pick[0]['mug_mat_mm'],
                'mug_yaw_deg':pick[0]['mug_yaw_deg'],'handle_yaw_robot_deg':pick[0].get('handle_yaw_robot_deg'),
                'leave_offset_mm':np.asarray(po.get('leave_xyz',[0,0,0]))*1000,
                'nominal_plus_leave_z_mm':30+1000*po.get('leave_xyz',[0,0,0])[2],
                'max_xy_displacement_mm':1000*np.linalg.norm(pos[:,:2]-pos[0,:2],axis=1).max(),
                'xy_displacement_at_close_mm':1000*np.linalg.norm(pos[close,:2]-pos[0,:2]),
                'peak_rise_mm':1000*(pos[:,2].max()-pos[0,2]),'end_rise_mm':1000*(pos[-1,2]-pos[0,2]),
                'eef_rise_after_close_mm':1000*(eef[-1,2]-eef[close,2]),
                'relative_drift_after_close_mm':1000*np.linalg.norm(rel[-1]-rel[close]),
                'close_time_s':pick[close]['sim_elapsed_s']-pick[0]['sim_elapsed_s'],
                'end_tilt_deg':pick[-1]['status']['mug_tilt_deg'],
                'end_joint_pos':pick[-1]['joint_pos'],'end_joint_targets':pick[-1]['joint_targets'],
                'joint_names':pick[-1]['joint_names'],'trace_path':str((sd/'trace.jsonl').relative_to(root))})
            commanded=[r for r in pick if r.get('applied_action') is not None]
            if commanded:
                late=[r for r in commanded if r['sim_elapsed_s']-pick[0]['sim_elapsed_s'] >= 4.0]
                near_close=[r for r in late if r['sim_elapsed_s']-pick[0]['sim_elapsed_s'] <= 4.6]
                z_errors=[1000*(r['poses']['left_eef_pos'][2]-r['applied_action'][2]) for r in near_close]
                limit_rows=[]
                for r in late:
                    limit_key='all_joint_hard_limits' if 'all_joint_hard_limits' in r else 'all_joint_limits'
                    limits=np.asarray(r[limit_key]);joints=np.asarray(r['all_joint_pos'])
                    for i,n in enumerate(r['all_joint_names']):
                        if 'left' not in n.lower():continue
                        margin=min(joints[i]-limits[i,0],limits[i,1]-joints[i])
                        limit_rows.append({'joint':n,'margin_rad':float(margin),
                            'pos_rad':float(joints[i]),'target_rad':r['all_joint_targets'][i],
                            'limits_rad':limits[i].tolist(),'limit_basis':limit_key,
                            'tick':r['tick']})
                final=commanded[-1]
                tracking_rows.append({'arm':arm,'seed':seed,
                    'near_closure_z_error_mm_range':[min(z_errors),max(z_errors)] if z_errors else None,
                    'final_command_xyz':final['applied_action'][:3],
                    'final_measured_xyz':final['poses']['left_eef_pos'],
                    'final_z_error_mm':1000*(final['poses']['left_eef_pos'][2]-final['applied_action'][2]),
                    'closest_arm_joint_limit_after_4s':min(limit_rows,key=lambda r:r['margin_rad']) if limit_rows else None})
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            t=np.asarray([r['sim_elapsed_s'] for r in pick]);t-=t[0]
            fig,ax=plt.subplots(3,1,figsize=(9,8),sharex=True)
            ax[0].plot(t,1000*(pos[:,2]-pos[0,2]),label='mug rise')
            ax[0].plot(t,1000*(eef[:,2]-eef[close,2]),label='EEF z from closure',alpha=.7)
            ax[0].set_ylabel('mm');ax[0].legend()
            ax[1].plot(t,1000*(pos[:,:2]-pos[0,:2]),label=['mug dx','mug dy']);ax[1].legend();ax[1].set_ylabel('mm')
            joints=np.asarray([r['joint_pos'] for r in pick])
            for n in ['L_index_mcp_pitch','L_thumb_cmc_pitch']:
                i=pick[0]['joint_names'].index(n);ax[2].plot(t,joints[:,i],label=n);ax[2].plot(t,targets[:,i],ls='--',label=n+' target')
            ax[2].legend(fontsize=7);ax[2].set_xlabel('active tool simulation time (s)');ax[2].set_ylabel('rad')
            for a in ax:a.axvline(t[close],ls=':',color='black');a.grid(alpha=.3)
            fig.suptitle(f'{arm} seed {seed}; dotted: closing target reaches maximum')
            fig.tight_layout();fig.savefig(sd/'pick_trace.png',dpi=130);plt.close(fig)
            if commanded:
                tt=np.asarray([r['sim_elapsed_s'] for r in commanded]);tt-=pick[0]['sim_elapsed_s']
                fig,axes=plt.subplots(2,1,figsize=(9,6),sharex=True)
                axes[0].plot(tt,[r['applied_action'][2] for r in commanded],label='command EEF z')
                axes[0].plot(tt,[r['poses']['left_eef_pos'][2] for r in commanded],label='measured EEF z')
                axes[0].set_ylabel('z (m)');axes[0].legend()
                j=commanded[0]['all_joint_names'].index('openarm_left_joint1')
                axes[1].plot(tt,np.rad2deg([r['all_joint_pos'][j] for r in commanded]),label='left joint1 measured')
                axes[1].plot(tt,np.rad2deg([r['all_joint_targets'][j] for r in commanded]),ls='--',label='left joint1 target')
                key='all_joint_hard_limits' if 'all_joint_hard_limits' in commanded[0] else 'all_joint_limits'
                axes[1].axhline(np.rad2deg(commanded[0][key][j][1]),color='red',ls=':',label=key+' upper')
                axes[1].set_ylabel('degrees');axes[1].legend(fontsize=8);axes[1].set_xlabel('active pick time (s)')
                for ax in axes:ax.grid(alpha=.3)
                fig.suptitle(f'{arm} {seed}: EEF tracking and shoulder limit')
                fig.tight_layout();fig.savefig(sd/'tracking_trace.png',dpi=140);plt.close(fig)
            frames=sorted(sd.glob('*_head.png'))
            # Save head + wrist temporal context using nearest recorded frames at pick fractions.
            selected=[]
            for frac in [0,.25,.5,.75,1]:
                tick=pick[round(frac*(len(pick)-1))]['tick']
                if frames:
                    f=min(frames,key=lambda p:abs(int(p.stem.split('_')[0])-tick))
                    selected.append(tile(np.asarray(Image.open(f)),f'{seed} {arm} tick {f.stem}'))
                    wrist=f.with_name(f.name.replace('_head','_wrist'))
                    if wrist.exists():selected.append(tile(np.asarray(Image.open(wrist)),f'{seed} wrist tick {f.stem}'))
            sheet(selected,sd/'pick_frames.png',cols=2)
    (root/'tracking_metrics.json').write_text(json.dumps(tracking_rows,default=serial,indent=2))
    for name,rows in [('A_calls',a_rows),('B_metrics',b_rows),('prompt_matrix',prompt_rows)]:
        (root/(name+'.json')).write_text(json.dumps(rows,default=serial,indent=2))
        if rows:
            with (root/(name+'.csv')).open('w') as f:
                writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader()
                writer.writerows([{k:serial(v) if isinstance(v,np.ndarray) else v for k,v in row.items()} for row in rows])
    sheet(blind_tiles,root/'A_blind_contact_sheet.png')
    sheet(all_tiles,root/'A_all_postplace.png')
    sheet(sweep_tiles,root/'A_prompt_masks.png',cols=5)
    print(f'A: {len(a_rows)} calls; B: {len(b_rows)} traces; prompt conditions: {len(prompt_rows)}')


if __name__=='__main__':
    main()
