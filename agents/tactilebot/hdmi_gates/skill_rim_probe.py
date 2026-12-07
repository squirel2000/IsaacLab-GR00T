"""Sensor-only low-force rim probing (mm, deg, N, N mm, seconds).

Continuous axial PI and tangential force-scaled feed; no truth geometry. Moment
changes are recorded evidence, never a leg stop. Safety aborts retain all evidence.
"""
from dataclasses import dataclass
import numpy as np


def trajectory_clearance(envelope_mm, tilt_axis, trajectory):
    """Exact minimum vertex height over piecewise linear height/angle commands.

    Envelope vertices are relative to the commanded tip pivot, in the face
    frame. Each waypoint has angle_deg, height_mm (pivot above the face),
    phase, and free_air (the segment ENDING there is a free-air rotation).
    XY translation/dither cannot change height over a planar face. Interior
    angular extrema are included, so endpoints alone need not be safe.
    Contact phases are deliberately included in min_height_mm.
    """
    v=np.asarray(envelope_mm,dtype=float);axis=np.asarray(tilt_axis,dtype=float)
    if v.ndim!=2 or v.shape[1]!=3 or not len(v) or not np.isfinite(v).all():
        raise ValueError('finite nonempty Nx3 envelope required')
    if axis.shape!=(3,) or not np.isfinite(axis).all() or np.linalg.norm(axis)==0:
        raise ValueError('finite nonzero tilt axis required')
    if len(trajectory)<2:raise ValueError('at least two trajectory waypoints required')
    axis=axis/np.linalg.norm(axis)
    c=(v@axis)*axis[2];a=v[:,2]-c;b=np.cross(axis,v)[:,2]
    segments=[]
    for start,end in zip(trajectory,trajectory[1:]):
        t0,t1=np.deg2rad([start['angle_deg'],end['angle_deg']])
        h0,h1=float(start['height_mm']),float(end['height_mm'])
        if not np.isfinite([t0,t1,h0,h1]).all():raise ValueError('finite trajectory required')
        minimum=min(float(np.min(a*np.cos(t0)+b*np.sin(t0)+c+h0)),
                    float(np.min(a*np.cos(t1)+b*np.sin(t1)+c+h1)))
        if abs(t1-t0)>1e-12:
            slope=(h1-h0)/(t1-t0);lo,hi=sorted([t0,t1])
            # derivative = b*cos(t)-a*sin(t)+slope
            for ai,bi,ci in zip(a,b,c):
                radius=float(np.hypot(ai,bi))
                if radius==0 or abs(slope)>radius:continue
                phi=np.arctan2(ai,bi);root=np.arccos(np.clip(-slope/radius,-1,1))
                for base in (root-phi,-root-phi):
                    for k in range(int(np.ceil((lo-base)/(2*np.pi))),int(np.floor((hi-base)/(2*np.pi)))+1):
                        t=base+2*np.pi*k
                        minimum=min(minimum,float(ai*np.cos(t)+bi*np.sin(t)+ci+h0+slope*(t-t0)))
        segments.append(dict(phase=end['phase'],free_air=bool(end.get('free_air',False)),min_height_mm=minimum))
    free=[s['min_height_mm'] for s in segments if s['free_air']]
    return dict(min_height_mm=min(s['min_height_mm'] for s in segments),
                free_air_min_height_mm=min(free) if free else None,segments=segments)


def tilt_clearance_height(envelope_mm, tilt_axis, angle_deg=10., d_hat_mm=.5, margin_mm=.5):
    """Required pivot height for the entire forward AND reverse angular sweep."""
    sweep=[dict(angle_deg=0.,height_mm=0.,phase='start'),
           dict(angle_deg=angle_deg,height_mm=0.,phase='tilt',free_air=True)]
    return float(d_hat_mm+margin_mm-trajectory_clearance(envelope_mm,tilt_axis,sweep)['min_height_mm'])


@dataclass
class Gains:
    period_s: float=.05
    target_n: float=1.
    limit_n: float=2.
    kp: float=.12
    ki: float=.03
    axial_max_mm_s: float=.25
    speed_mm_s: float=.45
    length_mm: float=1.5
    tangential_power: float=5.
    release_mm: float=.3
    tangential_limit_n: float=.6
    tangential_abort_n: float=1.
    blocked_hold_s: float=.15
    blocked_speed_mm_s: float=.05
    blocked_lag_mm: float=.03
    angle_deg: float=.4
    rock_speed_deg_s: float=.15
    settle_s: float=.3
    settle_timeout_s: float=4.
    drop_mm: float=.08
    drop_force_n: float=.25
    moment_change_nmm: float=2.5
    moment_baseline_mm: float=.2
    moment_min_travel_mm: float=.3
    evidence_hold_s: float=.15
    max_into_mm: float=.4
    max_total_s: float=65.
    return_timeout_s: float=8.

    def validate(self):
        if not all(np.isfinite(v)and v>0 for v in vars(self).values()):raise ValueError('positive finite probe gains required')
        if self.target_n>=self.limit_n or self.limit_n>3 or self.speed_mm_s>.5 or self.length_mm>1.5 or self.angle_deg>.4:
            raise ValueError('probe physical envelope exceeded')
        if not self.tangential_limit_n<self.tangential_abort_n<=1.:raise ValueError('tangential limit < abort <=1 N required')
        return self


def tangential_scale(force_n,limit_n=.6,power=5):
    """Monotone C1 rolloff, including zero derivative at both saturation ends.

    S(x)=x^5(6-5x), v/v0=1-S; modest free-face friction barely slows the feed.
    """
    x=float(np.clip(force_n/limit_n,0.,1.))
    return 1.-x**power*((power+1)-power*x)


class Controller:
    def __init__(self,mode='cross',diagonals=False,gains=None):
        if mode not in ('cross','rock','tilt'):raise ValueError('cross, rock or tilt required')
        if mode=='tilt'and diagonals:raise ValueError('tilt uses four 0.5 mm dither legs')
        if mode=='tilt'and gains is None:gains=Gains(period_s=1./120.,target_n=1.5,kp=.5,axial_max_mm_s=.5,settle_timeout_s=8.,length_mm=.5,limit_n=3.,release_mm=.12,tangential_power=15.)
        self.g=(gains or Gains()).validate();self.mode=mode
        if mode!='tilt'and self.g.limit_n>2:raise ValueError('cross/rock axial cap remains 2 N')
        directions=[[1,0],[-1,0],[0,1],[0,-1]]
        if diagonals and mode=='cross':directions+=(np.array([[1,1],[1,-1],[-1,1],[-1,-1]])/np.sqrt(2)).tolist()
        self.directions=np.asarray(directions,float);self.leg=0;self.phase='settle';self.time=0.;self.phase_time=0.
        self.integral=0.;self.stable=0.;self.drop_hold=0.;self.moment_hold=0.;self.blocked_hold=0.
        self.records=[];self.current=None;self.moment_xx=0.;self.moment_xy=np.zeros(2)
        self.initial_moment=None;self.initial_force=None;self.initial_z=0.;self.drop_z=None
        self.done=False;self.status='running';self.leg_start_time=None
        self.last_shear=None;self.marker_elapsed=0.;self.slip_held=0.;self.peak_force=0.;self.peak_tangential=0.
        self.nominal_progress=0.;self.last_achieved=None

    def axial(self,f,reference=None):
        g=self.g;error=(g.target_n if reference is None else reference)-f
        self.integral=float(np.clip(self.integral+error*g.period_s,-1.,1.))
        return float(g.axial_max_mm_s*np.tanh((g.kp*error+g.ki*self.integral)/g.axial_max_mm_s))

    def observe_tangential(self,force_n):
        """Called also every physics substep, so peaks/abort do not miss samples."""
        self.peak_tangential=max(self.peak_tangential,float(force_n))
        if self.current is not None:self.current['peak_tangential_force_N']=max(self.current['peak_tangential_force_N'],float(force_n))
        if force_n>self.g.tangential_abort_n:self.abort('tangential_force_limit')

    def abort(self,reason,after_complete=False):
        if self.done and not (after_complete and self.status=='complete'):return
        self.done=True;self.status=reason
        if self.current is None:
            self.current=self._new_record()
        old=self.current.get('event')
        if old and old!='aborted':self.current['outward_event']=old
        self.current.update(event='aborted',abort_reason=reason,time_s=self.time,return_complete=False)
        if not any(r is self.current for r in self.records):self.records.append(self.current)

    def _new_record(self):
        return dict(leg=self.leg,direction=self.directions[min(self.leg,len(self.directions)-1)].tolist(),
            max_travel_mm=0.,peak_tangential_force_N=0.,axial_advance_mm=0.,moment_residual_nmm=[0.,0.],
            peak_moment_residual_Nmm=0.,moment_change_seen=False,moment_evidence=[],return_complete=False)

    def _begin_leg(self,f,m,p,achieved):
        self.phase='out';self.phase_time=0.;self.initial_force=f;self.initial_moment=np.asarray(m).copy()
        self.moment_xx=0.;self.moment_xy[:]=0.;self.drop_hold=0.;self.moment_hold=0.;self.blocked_hold=0.
        self.leg_start_time=self.time;self.nominal_progress=0.;self.last_achieved=float(achieved[:2]@self.directions[self.leg])
        self.current=self._new_record();self.current['start_time_s']=self.time;self.initial_z=float(p[2])

    def command(self,force,moment,position_mm,angles_deg,shear=None,raw_force_z=None,
                tangential_force=None,achieved_position_mm=None):
        g=self.g;f=float(force);m=np.asarray(moment,float);p=np.asarray(position_mm,float);a=np.asarray(angles_deg,float)
        achieved=p if achieved_position_mm is None else np.asarray(achieved_position_mm,float)
        ft=float(np.linalg.norm(np.zeros(2)if tangential_force is None else tangential_force))
        if not all(np.isfinite(v).all()for v in (f,m,p,a,achieved,ft)):raise ValueError('invalid probe sensors')
        self.time+=g.period_s;self.phase_time+=g.period_s
        self.peak_force=max(self.peak_force,abs(f),abs(f if raw_force_z is None else raw_force_z))
        if self.peak_force>g.limit_n:self.abort('force_limit')
        self.observe_tangential(ft)
        if self.time>g.max_total_s:self.abort('timeout')
        if abs(p[2])>2.:self.abort('axial_envelope')
        # Preserve the original 20 Hz marker guard even when tilt force control
        # runs each physics step. Threshold/time are unchanged, not disabled.
        if self.phase!='settle'and shear is not None:
            self.marker_elapsed+=g.period_s
            if self.marker_elapsed>=.05-1e-9:
                shear=np.asarray(shear,float)
                rate=0. if self.last_shear is None else np.linalg.norm(shear-self.last_shear)/self.marker_elapsed
                self.slip_held=self.slip_held+self.marker_elapsed if rate>.15 else 0.
                if self.slip_held>1.:self.abort('marker_slip')
                self.last_shear=shear.copy();self.marker_elapsed=0.
        xy=np.zeros(2);w=np.zeros(2);vz=self.axial(f)
        if not self.done:
            if self.phase=='settle':
                self.stable=self.stable+g.period_s if abs(f-g.target_n)<=.25 else 0.
                if self.stable>=g.settle_s:self._begin_leg(f,m,p,achieved)
                elif self.phase_time>g.settle_timeout_s:self.abort('settle_failed')
            else:
                direction=self.directions[self.leg];coordinate=p[:2]if self.mode!='rock'else a
                progress=float(coordinate@direction);length=g.length_mm if self.mode!='rock'else g.angle_deg
                speed=g.speed_mm_s if self.mode!='rock'else g.rock_speed_deg_s
                if self.mode!='rock':self.current['max_travel_mm']=max(self.current['max_travel_mm'],progress)
                self.current['peak_tangential_force_N']=max(self.current['peak_tangential_force_N'],ft)
                self.current['axial_advance_mm']=max(self.current['axial_advance_mm'],float(p[2]-self.initial_z))
                if self.phase=='out':
                    self.nominal_progress=min(length,self.nominal_progress+speed*g.period_s)
                    actual=float(achieved[:2]@direction)if self.mode!='rock'else progress
                    velocity=0. if self.last_achieved is None else (actual-self.last_achieved)/g.period_s
                    self.last_achieved=actual
                    stalled=(ft>=.9*g.tangential_limit_n and velocity<=g.blocked_speed_mm_s and
                             self.nominal_progress-actual>=g.blocked_lag_mm)
                    self.blocked_hold=self.blocked_hold+g.period_s if stalled else 0.
                    drop=p[2]-self.initial_z>=g.drop_mm and self.initial_force-f>=g.drop_force_n
                    self.drop_hold=self.drop_hold+g.period_s if drop else 0.
                    baseline=g.moment_baseline_mm if self.mode!='rock'else .1
                    minimum=g.moment_min_travel_mm if self.mode!='rock'else .2
                    if .01<progress<=baseline:self.moment_xx+=progress**2;self.moment_xy+=progress*(m-self.initial_moment)
                    residual=m-self.initial_moment-self.moment_xy/max(self.moment_xx,1e-9)*progress
                    self.current['moment_residual_nmm']=residual.tolist()
                    self.current['peak_moment_residual_Nmm']=max(self.current['peak_moment_residual_Nmm'],float(np.linalg.norm(residual)))
                    evidence=progress>=minimum and self.moment_xx>1e-6 and np.linalg.norm(residual)>=g.moment_change_nmm
                    self.moment_hold=self.moment_hold+g.period_s if evidence else 0.
                    if self.moment_hold>=g.evidence_hold_s and not self.current['moment_change_seen']:
                        self.current['moment_change_seen']=True
                        self.current['moment_evidence'].append(dict(time_s=self.time,distance_mm=progress,residual_Nmm=residual.tolist()))
                    self.current.update(nominal_progress_mm=self.nominal_progress,achieved_progress_mm=actual,commanded_progress_mm=progress)
                    event=('drop'if self.drop_hold>=g.evidence_hold_s else 'blocked'if self.blocked_hold>=g.blocked_hold_s else 'free'if progress>=length-.01 else None)
                    if p[2]-self.initial_z>=g.max_into_mm:self.abort('axial_extent')
                    if event and not self.done:
                        self.current.update(event=event,time_s=self.time,distance_mm=progress if self.mode!='rock'else 0.,
                            angle_deg=progress if self.mode=='rock'else 0.,position_mm=p.tolist(),force_n=f,
                            moment_change_nmm=(m-self.initial_moment).tolist(),
                            blocked_distance_mm=progress if event=='blocked'else None,drop_distance_mm=progress if event=='drop'else None)
                        self.records.append(self.current)
                        # Release a caught tip before returning. Axial control stays
                        # independent of tangential scaling, including at zero feed.
                        self.phase='recover'if event in ('drop','blocked')or self.mode=='tilt'else'return';self.phase_time=0.;self.drop_z=float(p[2])
                    elif not self.done:
                        feed=direction*min(speed,4*max(0.,length-progress))*tangential_scale(ft,g.tangential_limit_n,g.tangential_power)
                        if self.mode!='rock':xy=feed
                        else:w=feed
                elif self.phase=='recover':
                    vz=-g.axial_max_mm_s
                    if self.drop_z-p[2]>=g.release_mm and (self.mode!='tilt'or ft<.25):self.phase='return';self.phase_time=0.
                    elif self.drop_z-p[2]>=.6:self.abort('return_release_failed')
                elif self.phase=='return':
                    if self.mode=='tilt':vz=0.  # hold the released height until home, then re-touch
                    if self.phase_time>g.return_timeout_s:self.abort('return_blocked')
                    norm=float(np.linalg.norm(coordinate));feed=-coordinate*min(4.,speed/max(norm,1e-9))*tangential_scale(ft,g.tangential_limit_n,g.tangential_power)
                    if self.mode!='rock':xy=feed
                    else:w=feed
                    if norm<.015:
                        self.current['return_complete']=True;self.leg+=1
                        if self.leg==len(self.directions):self.done=True;self.status='complete'
                        else:self.phase='settle';self.phase_time=0.;self.stable=0.;self.last_shear=None;self.current=None
        if self.done:xy[:]=0;w[:]=0;vz=0.
        return dict(v_xy_mm_s=xy,v_into_mm_s=vz,w_xy_deg_s=w,phase=self.phase,
                    leg=min(self.leg,len(self.directions)-1),done=self.done,status=self.status,tangential_scale=tangential_scale(ft,g.tangential_limit_n,g.tangential_power))


def physics_evidence(legs):
    """Drop attracts, early blocking repels. Direction can be informative even
    without a uniquely identifiable centre distance; magnitude is a heuristic.
    """
    vector=np.zeros(2);weight_sum=0.;distances=[];weights=[];drop_distances=[];drop_weights=[]
    for leg in legs:
        event=leg.get('event')
        if event not in ('drop','blocked'):continue
        d=max(.02,float(leg.get('distance_mm',leg.get('max_travel_mm',0.))))
        weight=1./d;sign=1. if event=='drop'else-1.
        vector+=sign*weight*np.asarray(leg['direction'],float);weight_sum+=weight
        distances.append(d);weights.append(weight)
        if event=='drop':drop_distances.append(d);drop_weights.append(weight)
    contrast=float(np.linalg.norm(vector)/weight_sum)if weight_sum else 0.
    if not weight_sum or contrast<.1:return dict(estimate=None,opening_direction=None,contrast=contrast,reason='no directional evidence or cancelling evidence')
    direction=vector/np.linalg.norm(vector)
    distance=float(np.average(drop_distances,weights=drop_weights))if drop_distances else float(np.average(distances,weights=weights))
    return dict(estimate=np.r_[-direction*distance,0.,0.].tolist(),opening_direction=direction.tolist(),contrast=contrast,
                magnitude_source='drop_distance'if drop_distances else'blocked_distance_heuristic',
                magnitude_note='drop travel preferred; blocked-only distance is a heuristic, not an identified opening centre')


def physics_estimate(legs):
    result=physics_evidence(legs)['estimate']
    return None if result is None else np.asarray(result)
