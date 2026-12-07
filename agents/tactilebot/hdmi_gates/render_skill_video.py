"""Render a skill-v1 recording and its saved trace; legacy render_video.py is unchanged.

OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/render_skill_video.py \
  var/hdmi_gates/skill/video_s0 var/hdmi_gates/report/skill_fig/video_s0_jam.mp4
The actual recorded episode, rather than a different grid trace, drives all
curves and values. A constant 0.5x simulated-time playback is explicitly labelled.
"""
import argparse
import json
import subprocess
import time
from pathlib import Path
import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import fontManager
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
fontManager.addfont(FONT)
plt.rcParams.update({'font.family':'Noto Sans CJK JP','font.size':9,'axes.spines.top':False,'axes.spines.right':False})
W,H=960,900


def decode(buf,size,crop=None):
    im=cv2.imdecode(np.asarray(buf,np.uint8),cv2.IMREAD_COLOR)
    if im is None: raise ValueError('invalid JPEG')
    if crop is not None:
        h,w=im.shape[:2];x0,y0,x1,y1=crop
        im=im[int(y0*h):int(y1*h),int(x0*w):int(x1*w)]
    return cv2.resize(im,size,interpolation=cv2.INTER_AREA)



def skill_phase_zh(phase, angle=0.):
    return {"skill_face_lift": "抬離孔口", "skill_face_translate": "依真值平移",
            "skill_face_rotate": f"繞尖端回正\n命令 {angle:.2f} deg",
            "skill_seat_confirm": "到底確認", "skill_unload": "卸力"}.get(phase)


def grid_reference(e):
    base=Path(__file__).resolve().parents[1]/'var/hdmi_gates/skill'
    if e.get('start') and e['oracle'] in ('face','none'):
        from skill_s1b_run import conditions
        st=e['start']
        requested=[st[k] for k in ['requested_offset_mm','requested_offset_dir_deg',
                                   'requested_tilt_deg','requested_tilt_dir_deg']]
        name=next((c[0] for c in conditions() if np.allclose(c[1:],requested)),None)
        if name is not None:
            return base/f"grid_{'s1b' if e['oracle']=='face' else 's1b_s0'}"/name
    return base/f"grid_{'s0' if e['oracle']=='none' else 's1a'}/q40_r0"


def main():
    start=time.monotonic()
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('recording',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--fps',type=float,default=12);ap.add_argument('--speed',type=float,default=.5);a=ap.parse_args()
    episode_paths=list(a.recording.glob('g2b_*.npy')) or list(a.recording.glob('skill_recording_*.npy'))
    e=np.load(episode_paths[0],allow_pickle=True)[0]
    video_paths=sorted(p for p in a.recording.glob('video_*.npy') if '_withdraw' not in p.stem)
    frames=list(np.load(video_paths[0],allow_pickle=True))
    rows=e['trace'];steps=np.array([r['step'] for r in rows]);ts=np.array([r['time_s'] for r in rows]);ts-=ts[0]
    dt=float(np.median(np.diff(ts)/np.diff(steps)))
    depth=np.array([r['truth_min_tip_depth_mm'] for r in rows]);force=np.array([r['truth_force_N'] for r in rows]);tilt=np.linalg.norm([r['truth_rel_tilt_deg'] for r in rows],axis=1)
    recorded_count=len(frames)
    frames=[f for f in frames if steps[0]-1 <= f['step'] <= steps[-1]]
    if not frames:raise ValueError('no video frames overlap episode')
    fsteps=np.array([f['step'] for f in frames])
    if np.any(np.diff(fsteps)<=0):raise ValueError('video steps must increase strictly')
    target=steps[0]+np.arange(0,ts[-1]+1e-9,a.speed/a.fps)/dt
    near=lambda vals,x: int(np.argmin(abs(vals-x)))
    indices=[near(fsteps,s) for s in target];indices.append(near(fsteps,steps[-1]))
    # Hold outcome for one playback second. Never show withdrawal under a seated label.
    indices += [indices[-1]]*int(a.fps)
    fig,axs=plt.subplots(3,1,figsize=(9.6,3.4),dpi=100,sharex=True)
    fig.subplots_adjust(left=.11,right=.98,bottom=.13,top=.98,hspace=.12)
    for ax,values,color,label in zip(axs,[depth,force,tilt],['#2474a8','#a34937','#684c95'],['尖端深度 (mm)','合力 (N)','傾角 (deg)']):
        ax.plot(ts,values,color=color,lw=1.5);ax.set_ylabel(label,fontsize=9);ax.grid(alpha=.2);ax.tick_params(labelsize=8);ax.set_xlim(0,ts[-1]+.05)
    threshold=e['hole_depth_mm']-e['d_hat_mm']-.15
    axs[0].axhline(e['hole_depth_mm'],color='#555555',ls=':',lw=1,label=f"孔底 {e['hole_depth_mm']:.2f}")
    axs[0].axhline(threshold,color='#39815c',ls='--',lw=1,label=f'門檻 {threshold:.2f}')
    if 'seated_confirmed' in e:axs[0].axhline(e['hole_depth_mm']-e['d_hat_mm']-.05,color='#39815c',lw=1,label=f"到底 {e['hole_depth_mm']-e['d_hat_mm']-.05:.2f}")
    axs[0].legend(loc='lower right',ncol=3,fontsize=8)
    axs[1].axhline(40,color='#888888',ls='--',lw=1);axs[1].axhline(45,color='#888888',ls=':',lw=1)
    jams=[i for i,r in enumerate(rows) if r.get('skill_event')=='jam']
    for ax in axs:
        for i in jams: ax.axvspan(max(0,ts[i]-.5),ts[i],color='#e6ab53',alpha=.2)
        for phase,color in [('skill_relief','#87b9ce'),('skill_rotate','#d6a0d0'),
                            ('skill_face_lift','#87b9ce'),('skill_face_translate','#e5cf80'),
                            ('skill_face_rotate','#d6a0d0'),('skill_seat_confirm','#98c9a5'),('skill_unload','#cccccc')]:
            ids=[i for i,r in enumerate(rows) if r['phase']==phase]
            groups=np.split(ids,np.flatnonzero(np.diff(ids)>1)+1) if ids else []
            for group in groups:ax.axvspan(ts[group[0]],ts[group[-1]],color=color,alpha=.22)
    axs[-1].set_xlabel('時間 (s)',fontsize=9)
    fig.canvas.draw();plot=np.array(fig.canvas.buffer_rgba())[:,:,:3].copy();boxes=[ax.get_position() for ax in axs];plt.close(fig)
    fonts={sz:ImageFont.truetype(FONT,sz) for sz in [14,17,19,22]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    command=['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(a.fps),'-i','-','-an','-c:v','libx264','-pix_fmt','yuv420p','-crf','27','-preset','medium','-threads','4','-movflags','+faststart',str(a.out)]
    proc=subprocess.Popen(command,stdin=subprocess.PIPE)
    rot=[i for i,r in enumerate(rows) if r['phase'] in ('skill_rotate','skill_face_rotate')]
    still_row=min(rot[-1]+1,len(rows)-1) if rot else (jams[-1] if jams else len(rows)-1)
    still_frame=next(k for k,fi in enumerate(indices) if fsteps[fi]>=steps[still_row]) if rot else len(indices)-1
    rstart=rot[0] if rot else len(rows)
    correction_angle=np.linalg.norm(e['corrections'][0]['rotvec_hole_deg']) if e['corrections'] else 0
    alignment_errors=[]
    for k,fi in enumerate(indices):
        f=frames[fi];i=near(steps,f['step'])
        if k>=len(indices)-int(a.fps)-1:i=len(rows)-1
        alignment_errors.append(abs(int(f['step'])-int(steps[i])))
        r=rows[i];t=float(ts[i]);phase=r['phase']
        for c in e['corrections']:
            if c.get('rotate_before',{}).get('step',float('inf')) <= r['step'] <= c['after'].get('step',-1):
                correction_angle=np.linalg.norm(c['rotvec_hole_deg'])
        mapped=skill_phase_zh(phase,correction_angle)
        if mapped is not None:
            phase_zh=mapped
        elif i==len(rows)-1:
            phase_zh='插入到位' if e['outcome']=='seated' else '停滯偵測\n孔內卡住'
        elif any(0<=t-ts[j]<.12 for j in jams):phase_zh='停滯偵測\n開始卸力'
        elif phase=='skill_relief':phase_zh='卸力'
        elif phase=='skill_rotate':phase_zh=f'繞插頭尖端旋轉\n命令 {correction_angle:.2f} deg'
        elif r.get('skill_event')=='jam':phase_zh='停滯偵測'
        elif rot and 0<t-ts[rot[-1]]<=.12:phase_zh=f'旋轉完成 {correction_angle:.2f} deg\n再次推進'
        elif i>rstart:phase_zh='再次推進'
        elif any(max(0,ts[j]-.5)<=t<=ts[j] for j in jams):phase_zh='推進（停滯區間）'
        elif depth[i]<0:phase_zh='接近槽口'
        else:phase_zh='向下推進'
        canvas=np.full((H,W,3),255,np.uint8)
        canvas[40:310,:480]=decode(f['cam_head'],(480,270),(.2,.4,.8,1.));canvas[40:310,480:]=decode(f['cam_wrist'],(480,270))
        canvas[310:550,:320]=decode(f['tac_left'],(320,240));canvas[310:550,320:640]=decode(f['tac_right'],(320,240))
        pic=Image.fromarray(cv2.cvtColor(canvas,cv2.COLOR_BGR2RGB));d=ImageDraw.Draw(pic)
        heading=f"{'S0' if e['oracle']=='none' else 'S1a'}  夾持力 40 N  起始轉角 0 deg"
        if e['oracle']=='face':heading=f"S1(b)  40 N  偏移 {e['start']['requested_offset_mm']:g} mm／傾斜 {e['start']['requested_tilt_deg']:g} deg"
        d.text((12,6),heading,font=fonts[22],fill='#222222')
        d.text((565,10),f'模擬時間 {t:.2f} s　播放 {a.speed:g} 倍速',font=fonts[17],fill='#444444')
        for x,y,label in [(8,44,'頭部相機（局部放大）'),(488,44,'手腕相機'),(8,314,'左指觸覺'),(328,314,'右指觸覺')]:
            d.rectangle((x-2,y-1,x+int(d.textlength(label,font=fonts[17]))+4,y+23),fill='white');d.text((x,y),label,font=fonts[17],fill='#222222')
        d.text((654,318),'目前階段',font=fonts[17],fill='#666666');d.multiline_text((654,343),phase_zh,font=fonts[19],fill='#953c2b',spacing=3)
        labels=[f'最深尖端  {depth[i]:.3f} mm',f'合力  {force[i]:.2f} N',f'傾角範數  {tilt[i]:.3f} deg',f"傾角 x/y  {r['truth_rel_tilt_deg'][0]:+.2f} /",f"                 {r['truth_rel_tilt_deg'][1]:+.2f} deg"]
        for j,label in enumerate(labels):d.text((654,407+j*25),label,font=fonts[17],fill='#333333')
        if 'seated_confirmed' in e:
            hold_depth=e.get('final_min_tip_depth_mm')
            text=f"到底確認：{'是' if e['seated_confirmed'] else '否'}"+(f'（{hold_depth:.3f} mm）' if hold_depth is not None else '')
            d.text((654,534),text,font=fonts[14],fill='#39815c')
        chart=plot.copy()
        for bb in boxes:
            x=int((bb.x0+(bb.x1-bb.x0)*t/(ts[-1]+.05))*W)
            y0=int((1-bb.y1)*340);y1=int((1-bb.y0)*340)
            cv2.line(chart,(x,y0),(x,y1),(20,20,20),1)
        pic.paste(Image.fromarray(chart),(0,560))
        arr=np.asarray(pic);proc.stdin.write(arr.tobytes())
        if k==still_frame:pic.save(a.out.with_suffix('.png'),dpi=(150,150))
    proc.stdin.close()
    if proc.wait()!=0:raise RuntimeError('ffmpeg encoding failed')
    if a.out.stat().st_size>12_000_000:raise RuntimeError('video exceeds 12 MB')
    grid=grid_reference(e)
    g=np.load(next(grid.glob('g2b_*.npy')),allow_pickle=True)[0]
    meta=dict(outcome=e['outcome'],corrections=len(e['corrections']),final_min_tip_depth_mm=e.get('final_min_tip_depth_mm',float(depth[-1])),
        end_trace_min_tip_depth_mm=float(depth[-1]),seated_confirmed=e.get('seated_confirmed'),residual_axial_mm=e.get('residual_axial_mm'),
        grid_outcome=g['outcome'],grid_corrections=len(g['corrections']),grid_final_min_tip_depth_mm=g.get('final_min_tip_depth_mm',g['trace'][-1]['truth_min_tip_depth_mm']),
        matches_grid_outcome_and_correction_count=e['outcome']==g['outcome'] and len(e['corrections'])==len(g['corrections']),
        recorded_frames=recorded_count,episode_video_frames=len(frames),max_image_trace_alignment_error_steps=max(alignment_errors),output_frames=len(indices),fps=a.fps,playback_speed=a.speed,freeze_tail_s=1,
        simulated_episode_s=float(ts[-1]),output_duration_s=len(indices)/a.fps,size_bytes=a.out.stat().st_size,
        still_trace_step=int(steps[near(steps,fsteps[indices[still_frame]])]) if rot else int(steps[still_row]),rotation_end_trace_step=int(steps[rot[-1]]) if rot else None,still_recorded_step=int(fsteps[indices[still_frame]]),render_runtime_s=time.monotonic()-start,
        command=command,recording=str(a.recording),camera_crop=dict(head_normalized_xyxy=[.2,.4,.8,1.],wrist='full frame',note='Head crop contains plug, gels and slot across baseline to outcome; preserves camera aspect ratio'))
    a.out.with_suffix('.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n');print(json.dumps(meta,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
