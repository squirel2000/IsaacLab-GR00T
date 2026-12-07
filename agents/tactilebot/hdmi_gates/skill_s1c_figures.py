"""Saved-trace figures for entry diagnosis (CPU only)."""
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation as R
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]/'var/hdmi_gates/skill'
OUT=ROOT.parent/'report/skill_fig'

def main():
    path=next((ROOT/'grid_s1b_withdraw/o0.5_d90_t0').glob('*.npy'))
    e=np.load(path,allow_pickle=True)[0];rows=e['trace']
    t=np.array([r['time_s'] for r in rows]);t-=t[0]
    force=np.array([r['truth_force_N'] for r in rows])
    tilt=np.linalg.norm([r['truth_rel_tilt_deg'] for r in rows],axis=1)
    rotations=R.from_rotvec(np.deg2rad([r['truth_inhand_rotvec_deg'] for r in rows]))
    angle=np.rad2deg((rotations[0].inv()*rotations).magnitude())
    offset=np.array([r['truth_inhand_offset_mm'] for r in rows]);offset-=offset[0]
    tip=np.array([r['truth_tip_offset_xy_mm'] for r in rows])
    cmd=np.array([r['truth_ee_commanded_pos_m'] for r in rows]);actual=np.array([r['truth_ee_actual_pos_m'] for r in rows])
    depth=np.array([r['truth_min_tip_depth_mm'] for r in rows])
    fig,axs=plt.subplots(3,2,figsize=(10,9),sharex=True,layout='constrained')
    axs[0,0].plot(t,force);axs[0,0].set_ylabel('Net pad force (N)')
    axs[0,1].plot(t,angle,label='In-hand change (SO3)');axs[0,1].plot(t,tilt,label='Plug / hole tilt');axs[0,1].set_ylabel('Angle (deg)');axs[0,1].legend(fontsize=8)
    axs[1,0].plot(t,tip[:,0],label='Tip x');axs[1,0].plot(t,tip[:,1],label='Tip y');axs[1,0].set_ylabel('Tip / hole offset (mm)');axs[1,0].legend(fontsize=8)
    for j,label in enumerate(['x','y','axial']):axs[1,1].plot(t,offset[:,j],label=label)
    axs[1,1].set_ylabel('In-hand displacement (mm)');axs[1,1].legend(fontsize=8)
    axs[2,0].plot(t,np.linalg.norm(cmd-actual,axis=1)*1000,label='EE tracking error')
    axs[2,0].set_ylabel('EE position error (mm)');axs[2,0].set_xlabel('Episode time (s)')
    axs[2,1].plot(t,depth);axs[2,1].axhline(0,color='gray',ls='--',lw=.8);axs[2,1].set_ylabel('Min tip depth (mm)');axs[2,1].set_xlabel('Episode time (s)')
    for ax in axs.flat:
        for phase,color in [('skill_seat_confirm','#f0d6b5'),('skill_unload','#c8e2c5'),('skill_withdraw_residual','#dbe4ee'),('skill_withdraw_residual_hold','#c2d0e2')]:
            idx=[i for i,r in enumerate(rows) if r['phase']==phase]
            if idx:ax.axvspan(t[idx[0]],t[idx[-1]],color=color,alpha=.5,zorder=-1)
        ax.grid(alpha=.2)
    fig.suptitle('o0.5_d90_t0: zero corrections; entry, confirm (tan), unload (green), withdraw (blue)')
    OUT.mkdir(parents=True,exist_ok=True);fig.savefig(OUT/'fig_s1c_entry_trace.png',dpi=180)
    # Entry-only view shows the initial lip load before the 2-7 N in-hole phase.
    first=next(i for i,r in enumerate(rows) if r['phase']=='push');last=max(i for i,r in enumerate(rows) if r['phase']=='push')
    for ax in axs.flat:ax.set_xlim(t[first],t[last])
    fig.suptitle('Entry only: the first contact load precedes the low-force in-hole descent')
    fig.savefig(OUT/'fig_s1c_entry_only.png',dpi=180)
if __name__=='__main__':main()
