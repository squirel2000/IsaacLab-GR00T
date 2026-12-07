"""Reproduce A1/A2 and C1-C5 from saved traces, without simulation.

OMP_NUM_THREADS=4 conda run -n env_gr00t python hdmi_gates/skill_figures.py
Axial offsets are changes from each episode's pre-push baseline, in nominal
plug z. Recoverable/retained components are observational, NOT a material-slip
identification. All correction measurements exclude the preceding relief.
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import fontManager
import numpy as np
from scipy.spatial.transform import Rotation

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
fontManager.addfont(FONT)
plt.rcParams.update({'font.family': 'Noto Sans CJK JP', 'font.size': 10,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'figure.facecolor': 'white', 'savefig.facecolor': 'white'})
BASE = Path(__file__).resolve().parents[1]
ROOT = BASE / 'var/hdmi_gates/skill'
OUT = BASE / 'var/hdmi_gates/report/skill_fig'
COLORS = ['#b64c55', '#2474a8']


def load(path):
    return np.load(path, allow_pickle=True)[0]


def episode(stage, q, r, root=ROOT):
    return load(next((root / f'grid_{stage}/q{q}_r{r}').glob('g2b_*.npy')))


def depth(row):
    return float(row.get('truth_min_tip_depth_mm', (row['slot_top_z'] - row['plug_min_z']) * 1000))


def quat(p):
    return Rotation.from_quat(np.asarray(p)[..., [4, 5, 6, 3]])


def correction_angle(c):
    a = c.get('rotate_before', c['before'])
    return float((Rotation.from_rotvec(np.deg2rad(a['truth_inhand_rotvec_deg'])).inv() *
                  Rotation.from_rotvec(np.deg2rad(c['after']['truth_inhand_rotvec_deg']))).magnitude() * 180 / np.pi)


def marker_field(row, side):
    m = np.asarray(row['tactile'][side]['marker'])
    order = np.lexsort((np.round(m[0, :, 0], 1), np.round(m[0, :, 1], 1)))
    return (m[1] - m[0])[order]


def moment(rows, i, z):
    r = rows[i]
    return dict(index=int(i), step=int(r['step']), time_s=float(r['time_s']),
                time_since_baseline_s=float(r['time_s'] - rows[0]['time_s']),
                axial_offset_mm=float(z[i]), force_N=float(r['truth_force_N']), phase=r['phase'])


def slip_analysis(e):
    rows = e['trace']
    z = np.array([r['truth_inhand_offset_mm'][2] for r in rows]); z -= z[0]
    # Match gate convention: peak before first seated row. Also report inclusive peak.
    end = next((i for i, r in enumerate(rows) if r.get('truth_seated')), len(rows))
    pk = int(np.argmax(abs(z[:max(end, 1)])))
    ans = dict(baseline=moment(rows, 0, z), peak=moment(rows, pk, z),
               inclusive_peak=moment(rows, int(np.argmax(abs(z))), z),
               lowest_force_relief=None, recovery_fraction=None, reliefs=[],
               post_seat_release_recorded=False,
               post_seat_note='Episode trace stops at outcome; withdraw contains summary only, no poses/forces. Video reruns can separately inspect withdrawal.')
    # Attach frames are rigid support frames. Project plug/support motions onto
    # nominal plug z transported by GC; this checks the axial reference, not FEM deformation.
    gc = np.array([r['gc'] for r in rows]); pr = np.array([r['prism'] for r in rows])
    rg = quat(gc)
    nominal = quat(gc[0]).inv() * quat(pr[0]) * Rotation.from_rotvec(np.deg2rad(rows[0]['truth_inhand_rotvec_deg'])).inv()
    axis = nominal.apply([0, 0, 1])
    pin = rg.inv().apply(pr[:, :3] - gc[:, :3]) * 1000
    ax = (pin - pin[0]) @ axis
    ans['pose_crosscheck'] = dict(plug_gc_projected_peak_mm=float(ax[pk]),
                                  truth_peak_mm=float(z[pk]), supports={})
    for side in ['left', 'right']:
        gel = np.array([r[f'gel_{side}'] for r in rows])
        gin = rg.inv().apply(gel[:, :3] - gc[:, :3]) * 1000
        support = (gin - gin[0]) @ axis
        ans['pose_crosscheck']['supports'][side] = dict(
            max_attach_motion_relative_gc_mm=float(np.max(abs(support))),
            plug_relative_attach_at_peak_mm=float(ax[pk] - support[pk]))
    ids = [i for i, r in enumerate(rows) if r['phase'] == 'skill_relief']
    groups = np.split(ids, np.flatnonzero(np.diff(ids) > 1) + 1) if ids else []
    previous = 0
    for g in groups:
        lo = int(min(g, key=lambda i: rows[i]['truth_force_N']))
        pre = previous + int(np.argmax(abs(z[previous:int(g[0])])) )
        peak = float(z[pre]); retained = float(z[lo])
        item = dict(peak=moment(rows, pre, z), lowest_force=moment(rows, lo, z),
                    recovered_mm=peak - retained, retained_mm=retained,
                    recovered_fraction=(peak - retained) / peak if peak else None,
                    interpretation='Recoverable compliance-consistent motion; retained motion is not uniquely frictional sliding.')
        # Nearest recorded tactile sample to each moment; sorting uses reference
        # lattice coordinates because marker array order changes between frames.
        t_ids = [i for i in range(previous, int(g[-1]) + 1) if 'tactile' in rows[i]]
        item['marker_shear'] = {}
        for side in ['left', 'right']:
            b0 = next(i for i, r in enumerate(rows) if 'tactile' in r)
            ip, il = (min(t_ids, key=lambda j: abs(j-k)) for k in [pre, lo])
            f0 = marker_field(rows[b0], side)
            fp = marker_field(rows[ip], side) - f0
            fl = marker_field(rows[il], side) - f0
            rms = lambda x: float(np.sqrt(np.mean(np.sum(x*x, axis=1))))
            item['marker_shear'][side] = dict(peak_step=int(rows[ip]['step']), relief_step=int(rows[il]['step']),
                rms_change_from_baseline_px_at_peak=rms(fp), rms_change_from_baseline_px_at_relief=rms(fl),
                mean_change_px_at_peak=np.mean(fp, axis=0).tolist(), mean_change_px_at_relief=np.mean(fl, axis=0).tolist(),
                note='Image-plane marker motion; no calibrated 3D contact-surface displacement or persistent plug/gel correspondence. Cannot subtract pixels from axial mm.')
        ans['reliefs'].append(item)
        previous = int(g[-1]) + 1
    if ans['reliefs']:
        item = min(ans['reliefs'], key=lambda x: x['lowest_force']['force_N'])
        ans['lowest_force_relief'] = item['lowest_force']
        ans['recovery_fraction'] = item['recovered_fraction']
    return ans


def video_unloading(root, stage):
    """Supplemental reruns only; never substitute them for grid observations."""
    directory=root/f'video_{stage}'
    if stage=='s1a' and (root/'video_s1a_retry').exists():
        directory=root/'video_s1a_retry'
    paths=sorted(directory.glob('video_*.npy'))
    eps=list(directory.glob('g2b_*.npy')) or list(directory.glob('skill_recording_*.npy'))
    if not paths or not eps:
        return None
    e=load(eps[0]);rows=e['trace'];first=rows[0]
    frames=[f for path in paths for f in np.load(path,allow_pickle=True)]
    tail=[f for f in frames if f['step']>rows[-1]['step']]
    if not tail:
        return None
    nominal=quat(first['gc']).inv()*quat(first['prism'])*Rotation.from_rotvec(np.deg2rad(first['truth_inhand_rotvec_deg'])).inv()
    axis=nominal.apply([0,0,1])
    p0=quat(first['gc']).inv().apply(np.array(first['prism'])[:3]-np.array(first['gc'])[:3])*1000
    force=lambda f: float(np.linalg.norm(np.asarray(f['Fw_left'])+np.asarray(f['Fw_right'])))
    peak=slip_analysis(e)['peak']['axial_offset_mm']
    def value(f):
        pin=quat(f['gc']).inv().apply(np.asarray(f['prism'])[:3]-np.asarray(f['gc'])[:3])*1000
        z=float((pin-p0)@axis)
        return dict(step=int(f['step']),phase=f['phase'],force_N=force(f),axial_offset_mm=z,
                    recovered_fraction=(peak-z)/peak)
    return dict(episode_file=str(eps[0]),video_files=[str(p) for p in paths],outcome=e['outcome'],
        corrections=len(e['corrections']),peak_axial_offset_mm=peak,
        lowest_force_withdrawal=value(min(tail,key=force)),last_frame=value(tail[-1]),
        note='Separate video rerun, same q40/r0 commands; raw attachment forces. Withdrawal unloads insertion while retaining grip, not finger opening. Persistent offset is compatible with sliding/hysteresis; no deforming contact-surface correspondence is recorded.')


def divergence(a, b):
    x, y = a['trace'], b['trace']
    keys = ['prism', 'gc', 'gel_left', 'gel_right', 'q_cmd', 'truth_depth_mm',
            'truth_min_tip_depth_mm', 'truth_force_N', 'truth_inhand_offset_mm']
    differences = {}
    for k in keys:
        for i, (r, s) in enumerate(zip(x, y)):
            d = float(np.max(abs(np.asarray(r[k]) - np.asarray(s[k]))))
            if d > 1e-10:
                differences[k] = dict(index=i, s0_step=r['step'], s1a_step=s['step'], max_abs_difference=d)
                break
    jams = []
    for i, r in enumerate(y):
        if r.get('skill_event') != 'jam':
            continue
        tail = []
        for j in range(i, -1, -1):
            if y[j]['phase'] != 'push': break
            tail.append(y[j])
            if r['time_s'] - y[j]['time_s'] >= .5: break
        travel = [t['truth_proprio_travel_mm'] for t in tail]
        jams.append(dict(index=i, step=r['step'], time_s=r['time_s'],
            elapsed_s=r['time_s']-y[0]['time_s'], min_tip_depth_mm=depth(r),
            seated_threshold_mm=b['hole_depth_mm']-b['d_hat_mm']-.15,
            force_N=r['truth_force_N'], normal_force_N=r['truth_normal_force_N'],
            window_s=tail[0]['time_s']-tail[-1]['time_s'], window_samples=len(tail),
            window_min_force_N=min(t['truth_force_N'] for t in tail),
            window_proprio_range_mm=max(travel)-min(travel),
            correction_command_deg=b['corrections'][len(jams)]['rotvec_hole_deg']))
    stops = {}
    for label, rr in [('s0', x), ('s1a', y)]:
        i = next(i for i,r in enumerate(rr) if abs(r['truth_normal_force_N']) >= 40)
        stop = rr[i]
        stops[label] = dict(index=i, step=stop['step'], elapsed_s=stop['time_s']-rr[0]['time_s'],
            min_tip_depth_mm=depth(stop), normal_force_N=stop['truth_normal_force_N'],
            commanded_travel_mm=stop['truth_commanded_travel_mm'],
            end_commanded_travel_mm=rr[-1]['truth_commanded_travel_mm'],
            time_to_first_jam_or_seating_s=next(r for r in rr[i:] if r.get('skill_event')=='jam' or r.get('truth_seated'))['time_s']-stop['time_s'])
    p0,p1 = np.array(x[0]['prism']),np.array(y[0]['prism'])
    g0,g1 = np.array(x[0]['gc']),np.array(y[0]['gc'])
    return dict(alignment='episode-relative row index (control steps); absolute step counts differ already at baseline',
        tolerance=1e-10, first_divergence=differences,
        baseline=dict(s0_step=x[0]['step'], s1a_step=y[0]['step'],
            plug_position_difference_mm=float(np.linalg.norm(p1[:3]-p0[:3])*1000),
            plug_angle_difference_deg=float((quat(p0).inv()*quat(p1)).magnitude()*180/np.pi),
            gc_position_difference_mm=float(np.linalg.norm(g1[:3]-g0[:3])*1000),
            gc_angle_difference_deg=float((quat(g0).inv()*quat(g1)).magnitude()*180/np.pi),
            s0_force_N=x[0]['truth_force_N'], s1a_force_N=y[0]['truth_force_N']),
        normal_force_stops=stops, s0_final_min_tip_mm=depth(x[-1]), s1a_final_min_tip_mm=depth(y[-1]), s1a_jams=jams,
        conclusion='Not identical initial saved states: first available row already diverges before oracle action. S1a correction is triggered by the continuous 0.5 s stall detector (>20 N and <0.03 mm proprio range), not a 40 N trigger. Both first reach the 40 N normal-force stop; S0 seats during the hold, while S1a remains below threshold when stall fires. Root cause of pre-recording setup variation cannot be localized from these traces; seed does not establish identical dynamics.')


def save(fig, name, out):
    fig.savefig(out/name, dpi=150, bbox_inches='tight', pad_inches=.12)
    plt.close(fig)


def trace_figure(e, filename, out):
    rows=e['trace']; t=np.array([r['time_s'] for r in rows]); t-=t[0]
    d=np.array([depth(r) for r in rows]); f=np.array([r['truth_force_N'] for r in rows]); tilt=np.linalg.norm([r['truth_rel_tilt_deg'] for r in rows], axis=1)
    fig,axs=plt.subplots(3,1,figsize=(6,6.1),sharex=True,layout='constrained')
    for ax,v,c,lab in zip(axs,[d,f,tilt],['#2474a8','#a34937','#684c95'],['最深尖端深度 (mm)','合力 (N)','傾角範數 (deg)']):
        ax.plot(t,v,color=c,lw=1.4);ax.set_ylabel(lab);ax.grid(alpha=.18)
    axs[0].axhline(e['hole_depth_mm'],color='#555555',ls=':',label=f"孔底 {e['hole_depth_mm']:.2f} mm")
    threshold=e['hole_depth_mm']-e.get('d_hat_mm',.5)-.15
    axs[0].axhline(threshold,color='#39815c',ls='--',label=f'到位門檻 {threshold:.2f} mm');axs[0].legend(fontsize=8,loc='lower right')
    for v,label,ls in [(40,'停止 40 N','--'),(45,'上限 45 N',':')]: axs[1].axhline(v,color='#888888',ls=ls,label=label)
    axs[1].legend(fontsize=8,loc='lower right')
    for i,r in enumerate(rows):
        if r.get('skill_event')=='jam':
            for ax in axs: ax.axvspan(max(0,t[i]-.5),t[i],color='#e6ab53',alpha=.25)
            axs[2].annotate('停滯偵測', (t[i],tilt[i]),xytext=(.68,.94),textcoords='axes fraction',fontsize=8,arrowprops={'arrowstyle':'->'})
    for phase,color in [('skill_relief','#87b9ce'),('skill_rotate','#d6a0d0')]:
        ix=[i for i,r in enumerate(rows) if r['phase']==phase]
        if ix:
            for ax in axs: ax.axvspan(t[ix[0]],t[ix[-1]],color=color,alpha=.3)
            text='卸力' if phase=='skill_relief' else f"繞尖端旋轉 {np.linalg.norm(e['corrections'][0]['rotvec_hole_deg']):.2f} deg"
            axs[2].annotate(text,(t[ix[0]],tilt[ix[0]]),xytext=(.53,.55 if phase=='skill_rotate' else .76),textcoords='axes fraction',fontsize=8,arrowprops={'arrowstyle':'->'})
    if e['outcome']=='seated':
        for ax in axs: ax.axvline(t[-1],color='#39815c',ls='--')
        axs[0].annotate('到位',(t[-1],d[-1]),xytext=(-25,-32),textcoords='offset points',fontsize=9)
    axs[-1].set_xlabel('時間 (s)');axs[-1].set_xlim(0,t[-1]+.15)
    save(fig,filename,out)


def pivot_figure(root,out):
    old=load(next((root/'s1a').glob('*_s1_*.npy')))
    fixed=load(next((root/'s1a_dbg_runs/run3').glob('g2b*.npy')))
    # Historical v1 lacks rotate_before: reconstruct it from the last relief
    # row immediately preceding each contiguous rotation segment.
    starts=[i for i,r in enumerate(old['trace']) if r['phase']=='skill_rotate' and (i==0 or old['trace'][i-1]['phase']!='skill_rotate')]
    for c,i in zip(old['corrections'],starts):
        c['rotate_before']=old['trace'][i-1]
    fig,axs=plt.subplots(1,2,figsize=(6,3.3),layout='constrained',gridspec_kw={'width_ratios':[1.1,1]})
    for ei,(e,color,label) in enumerate(zip([old,fixed],COLORS,['舊版 v1','修正後 run3'])):
        for j,c in enumerate(e['corrections']):
            before=np.array(c.get('rotate_before',c['before'])['truth_rel_tilt_deg']);after=np.array(c['after']['truth_rel_tilt_deg']);cmd=np.array(c['rotvec_hole_deg'])[:2]
            axs[0].annotate('',after,before,arrowprops=dict(arrowstyle='->',color=color,lw=1.3))
            axs[0].plot(*before,'o',color=color,ms=3,label=label if j==0 else None)
            axs[0].plot(*after,'s',color=color,ms=3)
            axs[0].plot([before[0],before[0]+cmd[0]],[before[1],before[1]+cmd[1]],ls='--',color=color,lw=1,label='命令向量' if ei==0 and j==0 else None)
        vals=[correction_angle(c) for c in e['corrections']]
        axs[1].bar(np.arange(len(vals))+1+(ei-.5)*.36,vals,width=.34,color=color,label=label)
    axs[0].plot(0,0,'+',color='black',ms=10,label='目標');axs[0].set_xlabel('孔框架傾角 x (deg)');axs[0].set_ylabel('孔框架傾角 y (deg)');axs[0].set_aspect('equal',adjustable='box');axs[0].legend(fontsize=7)
    axs[1].axhline(.2,color='#555555',ls='--',label='允收 0.2 deg');axs[1].set_xlabel('修正次序');axs[1].set_ylabel('手中相對轉角 (deg)');axs[1].legend(fontsize=7);axs[1].set_xticks(range(1,9))
    for ax in axs: ax.grid(alpha=.15)
    save(fig,'fig_inhand_pivot_before_after.png',out)
    def summary(e):
        return [dict(command_hole_deg=c['rotvec_hole_deg'],
                     tilt_before_deg=c.get('rotate_before',c['before'])['truth_rel_tilt_deg'],
                     tilt_after_deg=c['after']['truth_rel_tilt_deg'],
                     inhand_rotation_deg=correction_angle(c)) for c in e['corrections']]
    return dict(old_file=str(next((root/'s1a').glob('*_s1_*.npy'))),
        fixed_file=str(next((root/'s1a_dbg_runs/run3').glob('g2b*.npy'))),
        old_angles_deg=[correction_angle(c) for c in old['corrections']],
        fixed_angles_deg=[correction_angle(c) for c in fixed['corrections']],
        old_corrections=summary(old),fixed_corrections=summary(fixed),
        note='Old v1 lacks rotate_before: use last trace row before skill_rotate. Fixed uses logged rotate_before. Both exclude force relief.')


def s1b_withdraw_figure(root,out,tiltfix=False):
    """Loaded peaks are reference bars; only out residuals have provisional lines."""
    from skill_s1b_run import conditions
    import skill_analyze as A
    directory=root/('grid_s1b_withdraw_tiltfix' if tiltfix else 'grid_s1b_withdraw')
    if not directory.exists():return
    report=A.analyze(directory)
    by_name={Path(e['file']).parent.name:e for e in report['episodes']}
    selected=[(i,c) for i,c in enumerate(conditions(),1) if not tiltfix or c[0] in by_name]
    data=[by_name.get(c[0],{}) for i,c in selected]
    x=np.arange(len(selected))
    fig,axs=plt.subplots(2,1,figsize=(6,5.1),sharex=True,layout='constrained')
    for ax,peak_key,out_key,tol,label in [
        (axs[0],'peak_axial_offset_mm','residual_axial_out_mm',.3,'軸向位移 (mm)'),
        (axs[1],'loaded_peak_inhand_deg','residual_inhand_rot_out_deg',.2,'手中轉角 (deg)')]:
        peak=[e.get(peak_key,np.nan) for e in data]
        values=[e.get(out_key,np.nan) if e.get('withdraw_residual_valid') else np.nan for e in data]
        ax.bar(x-.18,peak,width=.34,color='#c8c8c8',label='載荷峰值（僅供參考）')
        ax.bar(x+.18,values,width=.34,color='#3987ae',label='孔外殘留（暫定評估）')
        ax.axhline(tol,color='#a55c43',ls='--',lw=1.2,label=f'暫定 {tol:g}')
        ax.axhline(0,color='#777777',lw=.6);ax.set_ylabel(label);ax.grid(axis='y',alpha=.17)
        for i,v in enumerate(values):
            if np.isfinite(v):ax.annotate(f'{v:.3f}' if tiltfix else f'{v:.2f}',(x[i]+.18,v),xytext=(0,3),textcoords='offset points',ha='center',fontsize=6)
            else:ax.text(x[i],0,'缺測',rotation=90,ha='center',va='bottom',fontsize=6,color='#777777')
        ax.legend(fontsize=7,loc='upper right',ncol=1)
    axs[-1].set_xticks(x,[str(i) for i,c in selected],fontsize=8)
    axs[-1].set_xlabel('條件編號（對應結果表 1–18）')
    if tiltfix:fig.suptitle('Tilt setup XY recenter (5 reruns)')
    filename='fig_s1b_withdraw_tiltfix_residual.png' if tiltfix else 'fig_s1b_withdraw_residual.png'
    save(fig,filename,out)
    return dict(directory=str(directory),figure=filename,
                conditions=[dict(number=i,name=c[0],setup_valid=(e.get('start') or {}).get('valid'),
                    residual_axial_out_mm=e.get('residual_axial_out_mm'),
                    residual_inhand_rot_out_deg=e.get('residual_inhand_rot_out_deg'),
                    residual_out_force_N=e.get('residual_out_force_N')) for (i,c),e in zip(selected,data)])


def s1b_figures(root, out, smoke=None):
    """Two S1(b) figures; never turn missing conditions into measured failures."""
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Circle, Rectangle
    from skill_s1b_run import conditions
    import skill_analyze as A
    planned = conditions()
    reports = {}
    for stage in ['s1b', 's1b_s0']:
        directory = root / f'grid_{stage}'
        reports[stage] = A.analyze(directory) if directory.exists() else None
    overlay = A.analyze(smoke)['episodes'][0] if smoke is not None else None
    entries = []
    by_stage = {}
    for stage, report in reports.items():
        by_stage[stage] = {}
        if report:
            for e in report['episodes']:
                name = Path(e['file']).parent.name
                by_stage[stage][name] = e
    for cond in planned:
        name, offset, od, tilt, td = cond
        label = (f'偏移 {offset:g} mm / {od:g} deg' if offset else f'傾斜 {tilt:g} deg / {td:g} deg')
        if offset and tilt:
            label = f'偏移 {offset:g} mm＠{od:g} deg＋傾斜 {tilt:g} deg＠{td:g} deg'
        entries.append(dict(condition=name, label=label, face=by_stage['s1b'].get(name),
                            none=by_stage['s1b_s0'].get(name)))
    # An optional smoke overlay is visibly labelled and excluded from grid rates.
    if overlay and not entries[4]['face']:
        entries[4]['face'] = dict(overlay, smoke_only=True)
    values=np.zeros((18,2),int)
    for i,e in enumerate(entries):
        for j,oracle in enumerate(['face','none']):
            d=e[oracle]
            values[i,j]=(0 if d is None else 1 if d['outcome']=='setup_failed' else
                         4 if d.get('outcome_confirmed')=='seated' else 3 if d.get('truth_seated') else 2)
    fig,ax=plt.subplots(figsize=(6,8.6),layout='constrained')
    ax.imshow(values,cmap=ListedColormap(['#eeeeee','#e9adad','#f4cc8e','#b9d6ed','#aad6b5']),vmin=0,vmax=4,aspect='auto')
    for i,e in enumerate(entries):
        for j,oracle in enumerate(['face','none']):
            d=e[oracle]
            if d is None:text='未執行'
            elif d['outcome']=='setup_failed':text='起始設定失敗'
            else:
                mark=lambda x:'✓' if x else '×'
                text=f"門檻 {mark(d.get('truth_seated'))}／到底 {mark(d.get('seated_confirmed'))}／舊制 {mark(d.get('seated_legacy'))}\n"
                text+=f"{d['final_min_tip_depth_mm']:.2f} mm；邊 {d['edge_corrections']}／孔 {d['in_hole_corrections']}"
                if d.get('smoke_only'):text='僅預試：'+text
                if (d.get('max_inhand_rotation_per_correction_deg') or 0)>=.2:
                    text+=f"\n低載荷轉角 {d['max_inhand_rotation_per_correction_deg']:.3f} deg 超標"
                elif not d.get('inhand_lowload_all_accepted',True):text+='\n低載荷參考缺測'
            ax.text(j,i,text,ha='center',va='center',fontsize=7)
    ax.set_xticks([0,1],['孔口真值上界','無修正']);ax.set_yticks(range(18),[e['label'] for e in entries],fontsize=8)
    ax.tick_params(length=0);ax.set_yticks(np.arange(18)-.5,minor=True);ax.grid(which='minor',axis='y',color='white',lw=1.2)
    ax.set_ylabel('起始條件（孔框架）',fontsize=9)
    save(fig,'fig_s1b_grid.png',out)
    corrections=[]
    for row,e in enumerate(entries):
        for oracle in ['face','none']:
            if not e[oracle]:continue
            for k,c in enumerate(e[oracle].get('edge_correction_errors',[])):
                corrections.append(dict(condition=e['condition'],oracle=oracle,row=row+1,index=k+1,
                                        smoke_only=e[oracle].get('smoke_only',False),**c))
    fig,axs=plt.subplots(1,2,figsize=(6,3.6),layout='constrained')
    for ax,tol,unit in zip(axs,[.2,.15],['mm','deg']):
        ax.add_patch(Rectangle((-tol,-tol),2*tol,2*tol,facecolor='#e5f2e9',edgecolor='#39815c',lw=.8))
        ax.add_patch(Circle((0,0),tol,fill=False,edgecolor='#39815c',ls='--',lw=1.2,label=f'允收範數 {tol:g} {unit}'))
        ax.plot(0,0,'+',color='black',ms=8);ax.grid(alpha=.15);ax.set_aspect('equal',adjustable='datalim')
    for i,c in enumerate(corrections):
        color=plt.get_cmap('tab10')(i%10)
        for ax,b,a in [(axs[0],c['before_offset_xy_mm'],c['after_offset_xy_mm']),
                       (axs[1],c['before_tilt_deg'],c['after_tilt_deg'])]:
            if b is None or a is None:continue
            ax.plot(*b,'o',mfc='white',mec=color,ms=4);ax.plot(*a,'s',color=color,ms=3)
            ax.annotate('',a,b,arrowprops=dict(arrowstyle='->',color=color,lw=1.,alpha=.75))
            if len(corrections)<=30:ax.annotate(f"{c['row']}.{c['index']}",b,xytext=(3,3),textcoords='offset points',fontsize=6,color=color)
    if corrections:
        whole=max(c.get('whole_loaded_to_unloaded_deg',c.get('inhand_rotation_deg',0)) for c in corrections)
        low=max((c.get('inhand_lowload_change_deg') or 0) for c in corrections)
        rot=max((c.get('rotation_only_change') or {}).get('inhand_rotation_deg',0) for c in corrections)
        axs[0].text(.03,.90,f'低載荷轉角最大 {low:.3f} deg\n載荷解除轉角 {whole:.3f} deg（資訊）',transform=axs[0].transAxes,fontsize=8,va='top')
    for ax in axs:
        ax.legend(fontsize=7,loc='best')
        if not corrections:ax.text(.5,.9,'尚無孔口修正記錄',transform=ax.transAxes,ha='center',fontsize=9)
    axs[0].set_xlabel('孔框架偏移 x (mm)');axs[0].set_ylabel('孔框架偏移 y (mm)')
    axs[1].set_xlabel('孔框架傾角 x (deg)');axs[1].set_ylabel('孔框架傾角 y (deg)')
    save(fig,'fig_s1b_edge_corrections.png',out)
    rates={}
    for stage,report in reports.items():
        complete=report is not None and report['attempts']==18
        rates[stage]=dict(planned=18,recorded=report['attempts'] if report else 0,complete=complete,
            threshold=report['success_rate_new'] if complete else None,
            confirmed=report['success_rate_confirmed'] if complete else None,
            legacy=report['success_rate_legacy'] if complete else None)
    result=dict(rates=rates,conditions=entries,edge_corrections=corrections,
        acceptance='Euclidean norms <=0.2 mm and <=0.15 deg; square is component reference, dashed circle is actual norm bound.',
        note='Smoke overlay is labelled and excluded from 18-condition success rates; missing conditions remain unmeasured.')
    result['withdraw']=s1b_withdraw_figure(root,out)
    result['withdraw_tiltfix']=s1b_withdraw_figure(root,out,tiltfix=True)
    (root/'s1b_figures.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print(json.dumps(rates,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--out',type=Path,default=OUT);p.add_argument('--s1b',action='store_true');p.add_argument('--smoke',type=Path);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    if a.s1b:
        s1b_figures(a.root,a.out,a.smoke)
        return
    data={}; episodes={}
    for stage in ['s0','s1a']:
        for q in [40,60,100]:
            for r in [-5,0,5]:
                e=episode(stage,q,r,a.root);key=f'{stage}_q{q}_r{r}';episodes[key]=e
                data[key]=dict(source_file=str(next((a.root/f'grid_{stage}/q{q}_r{r}').glob('g2b_*.npy'))),
                    stage=stage,seed=e['seed'],squeeze_N=q,grasp_rot_deg=r,hole_depth_mm=e['hole_depth_mm'],
                    d_hat_mm=e['d_hat_mm'],outcome=e['outcome'],corrections=len(e['corrections']),**slip_analysis(e))
    result=dict(method=dict(axial='nominal plug z translation change from pre-push trace row 0; peak excludes first seated row to match gates',
        relief='minimum truth_force_N within each skill_relief segment including its 0.2 s hold; compare to peak since previous relief',
        identification='Rigid plug/attach/GC poses do not observe deforming contact surface. Recovery supports a reversible component; remaining offset at nonzero force may include residual elasticity, hysteresis, pose rotation and/or sliding. No unique elastic/sliding split.',
        missing='S0 and +5 deg S1a have no relief in saved episode trace. No recovery fraction or sliding decomposition is inferred for them. No post-seat release pose trace is saved.'), episodes=data,
        q100_r0_divergence=divergence(episodes['s0_q100_r0'],episodes['s1a_q100_r0']))
    result['recorded_video_unloading']={s:video_unloading(a.root,s) for s in ['s0','s1a']}
    result['pivot']=pivot_figure(a.root,a.out)
    for s in ['s0','s1a']: trace_figure(episodes[f'{s}_q40_r0'],f'fig_{s}_trace.png',a.out)
    fig,axs=plt.subplots(1,2,figsize=(6,3.5),layout='constrained')
    from matplotlib.colors import ListedColormap
    for s,ax in zip(['s0','s1a'],axs):
        es=[[episodes[f'{s}_q{q}_r{r}'] for r in [-5,0,5]] for q in [40,60,100]]
        ax.imshow([[int(e['outcome']=='seated') for e in row] for row in es],cmap=ListedColormap(['#f4cc8e','#aad6b5']),vmin=0,vmax=1)
        for i,row in enumerate(es):
            for j,e in enumerate(row):
                rr=next((r for r in reversed(e['trace']) if r.get('skill_event')=='jam'),e['trace'][-1]) if e['outcome']!='seated' else e['trace'][-1]
                ax.text(j,i,f"{'到位' if e['outcome']=='seated' else '孔內卡住'}\n{depth(rr):.2f} mm\n{len(e['corrections'])} 次修正",ha='center',va='center',fontsize=8)
        ax.set_xticks(range(3),['−5','0','+5']);ax.set_yticks(range(3),['40','60','100']);ax.set_xlabel(f"{'S0' if s=='s0' else 'S1a'} 起始抓握轉角 (deg)");ax.set_ylabel('夾持力 (N)')
    save(fig,'fig_grid_outcomes.png',a.out)
    fig,axs=plt.subplots(2,1,figsize=(6,5.6),sharex=True,layout='constrained')
    labels=[f'{q}/{r:+d}' for q in [40,60,100] for r in [-5,0,5]]
    for stage,ax in zip(['s0','s1a'],axs):
        for i,(q,r) in enumerate((q,r) for q in [40,60,100] for r in [-5,0,5]):
            d=data[f'{stage}_q{q}_r{r}'];pk=d['peak']['axial_offset_mm']
            if d['reliefs']:
                rr=d['reliefs'][0];ret=rr['retained_mm'];rec=rr['recovered_mm']
                ax.bar(i,ret,color='#c39257',label='卸力後保留（非純滑動）' if i==0 else None)
                ax.bar(i,rec,bottom=ret,color='#6aabc0',label='卸力回復（順應性證據）' if i==0 else None)
            else:
                ax.bar(i,abs(pk),color='#b9b9b9',hatch='//',label='無卸力資料，無法拆分' if i==0 or (stage=='s1a' and i==2) else None)
            ax.text(i,abs(pk)+.025,f'{abs(pk):.2f}',ha='center',fontsize=7)
        ax.axhline(.3,color='#555555',ls='--',label='手中位移容許 0.3 mm');ax.set_ylabel(f'{stage.upper()} 軸向位移 (mm)');ax.set_ylim(0,1.55);ax.legend(fontsize=7,loc='upper right',ncol=2)
    axs[-1].set_xticks(range(9),labels,rotation=35);axs[-1].set_xlabel('夾持力 (N) / 起始抓握轉角 (deg)')
    save(fig,'fig_slip_vs_squeeze.png',a.out)
    (a.root/'analysis_slip.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'episodes':len(data),'pivot':result['pivot'],'divergence':result['q100_r0_divergence']},ensure_ascii=False,indent=2))

if __name__=='__main__': main()
