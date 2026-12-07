"""Sensor-only smooth release: ramp normal load down, then lift to clearance."""
import numpy as np


class Release:
    def __init__(self,force_n,dt=1/120,target_n=.3,max_speed_mm_s=.5,ramp_s=.5,extra_clear_mm=.25):
        self.initial=float(force_n);self.dt=dt;self.target=target_n;self.speed=max_speed_mm_s
        self.ramp_s=ramp_s;self.extra=extra_clear_mm;self.time=0.;self.velocity=0.;self.lift_mm=0.
        self.phase='unload';self.clear_held=0.;self.clear_at=None;self.done=False
        if not np.isfinite(force_n)or dt<=0 or not 0<max_speed_mm_s<=.5:raise ValueError('invalid release settings')
    def command(self,force_n,clear=False):
        if not np.isfinite(force_n):raise ValueError('invalid release force')
        x=min(1.,self.time/self.ramp_s);blend=x*x*(3-2*x)
        target=self.initial+(self.target-self.initial)*blend
        if self.phase=='unload'and self.time>=self.ramp_s and force_n<=.45:self.phase='lift'
        desired=self.speed*np.tanh(.5*(target-force_n)/self.speed)if self.phase=='unload'else-self.speed
        self.velocity+=float(np.clip(desired-self.velocity,-2*self.dt,2*self.dt))
        self.lift_mm-=self.velocity*self.dt
        self.clear_held=self.clear_held+self.dt if clear and force_n<=.4 and self.phase=='lift'else 0.
        if self.clear_held>=.15 and self.clear_at is None:self.clear_at=self.lift_mm
        if self.clear_at is not None and self.lift_mm-self.clear_at>=self.extra:self.done=True
        self.time+=self.dt
        return dict(v_into_mm_s=self.velocity,target_n=target,phase=self.phase,done=self.done,
                    failed=self.time>10. or self.lift_mm>3.)
