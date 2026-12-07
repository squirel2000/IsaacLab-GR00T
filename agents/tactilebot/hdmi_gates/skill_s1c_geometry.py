"""CPU CAD clearance and setup-centroid boundary evidence; never changes actions."""
import json
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import differential_evolution
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]/'var/hdmi_gates/skill'

def distance(points,polygon):
    a=polygon;b=np.roll(a,-1,axis=0);u=b-a
    t=np.clip(np.einsum('nki,ki->nk',points[:,None]-a,u)/(u*u).sum(1),0,1)
    d=np.linalg.norm(points[:,None]-a-t[:,:,None]*u,axis=2).min(1)
    x,y=points.T
    inside=np.zeros(len(points),dtype=bool)
    for p,q in zip(a,b):
        if q[1]!=p[1]:inside^=((p[1]>y)!=(q[1]>y))&(x<(q[0]-p[0])*(y-p[1])/(q[1]-p[1])+p[0])
    return np.where(inside,d,-d)

def main():
    data=json.loads((ROOT/'s1c_asset_geometry.json').read_text())
    v=np.array(data['HDMI'][0]['surface_points'])*1000
    tip=v[v[:,2]<v[:,2].min()+1].mean(0)
    mesh=np.array(data['HDMI'][0]['points'])*1000
    p=np.unique(mesh[mesh[:,2]<.001,:2],axis=0)
    plug=p[ConvexHull(p).vertices]
    h=np.array(data['HDMISlot'][0]['points'])*1000
    h=np.unique(np.round(h[(h[:,2]>12.49)&(abs(h[:,0])<4)&(abs(h[:,1])<9),:2],5),axis=0)
    upper=h[h[:,1]>0];upper=upper[np.argsort(upper[:,0])]
    lower=h[h[:,1]<0];lower=lower[np.argsort(-lower[:,0])]
    hole=np.r_[upper,lower]
    samples=np.concatenate([a+(b-a)*np.linspace(0,1,201)[:,None] for a,b in zip(plug,np.roll(plug,-1,axis=0))])
    gap=lambda xy:float(distance(samples+xy,hole).min())
    opt=differential_evolution(lambda xy:-gap(xy),[(-.7,.7),(-.7,.7)],seed=1,tol=1e-9,polish=True)
    def yaw_gap(x):
        a=np.deg2rad(x[2]);d=np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
        return float(distance(samples@d.T+x[:2],hole).min())
    yaw_opt=differential_evolution(lambda x:-yaw_gap(x),[(-.7,.7),(-.7,.7),(-2,2)],seed=1,tol=1e-8,polish=True)
    constrained=[]
    for budget in [.2,.18]:
        def constrained_gap(x):
            target=x[0]*np.array([np.cos(x[1]),np.sin(x[1])])
            return gap(target-tip[:2])
        sol=differential_evolution(lambda x:-constrained_gap(x),[(0,budget),(-np.pi,np.pi)],seed=1,tol=1e-9,polish=True)
        target=sol.x[0]*np.array([np.cos(sol.x[1]),np.sin(sol.x[1])])
        constrained.append(dict(tip_target_budget_mm=budget,tip_target_xy_mm=target.tolist(),
            plug_origin_xy_mm=(target-tip[:2]).tolist(),min_clearance_mm=constrained_gap(sol.x)))
    evidence=dict(units='mm',tip_centroid_local_mm=tip.tolist(),
      reference='Undeformed CAD cross-sections; not a contact-force prediction. 201 samples per plug edge.',
      tip_centered_plug_origin_xy_mm=(-tip[:2]).tolist(),tip_centered_min_clearance_mm=gap(-tip[:2]),
      tip_centered_left_wall_clearance_mm=float(3+plug[:,0].min()-tip[0]),
      body_origin_centered_min_clearance_mm=gap([0,0]),
      max_clearance_plug_origin_xy_mm=opt.x.tolist(),max_clearance_mm=gap(opt.x),
      max_clearance_truth_tip_target_mm=(tip[:2]+opt.x).tolist(),
      yaw_search_bounds_deg=[-2,2],max_clearance_with_yaw_mm=yaw_gap(yaw_opt.x),
      max_clearance_with_yaw_origin_xy_mm=yaw_opt.x[:2].tolist(),max_clearance_yaw_deg=float(yaw_opt.x[2]),
      centroid_gate_constrained=constrained,
      plug_polygon_mm=plug.tolist(),hole_polygon_mm=hole.tolist(),setup_boundaries=[],setup_rigid_rotation=[])
    for direction in [90,180,270,225,315]:
        a=np.deg2rad(direction)
        R=Rotation.from_rotvec(np.deg2rad([-np.sin(a),np.cos(a),0])).as_matrix()
        pts=(v-tip)@R.T+tip;mask=pts[:,2]<pts[:,2].min()+1
        evidence['setup_rigid_rotation'].append(dict(direction_deg=direction,vertices=int(sum(mask)),
            centroid_motion_mm=(pts[mask].mean(0)-tip).tolist()))
    for y in [-1.028,-1.030,-1.031,-1.032,-1.034,-1.037]:
        R=Rotation.from_rotvec(np.deg2rad([.00324,y,0])).as_matrix()
        pts=v@R.T;mask=pts[:,2]<pts[:,2].min()+1
        evidence['setup_boundaries'].append(dict(tilt_y_deg=y,vertices=int(sum(mask)),centroid_body_mm=v[mask].mean(0).tolist()))
    fig,ax=plt.subplots(figsize=(6.2,6),layout='constrained')
    for poly,label,color in [(hole,'Hole opening','#222222'),(plug-tip[:2],'Tip-centroid aligned (current)','#c35c4b'),(plug+constrained[-1]['plug_origin_xy_mm'],'Within unchanged gate (0.18 mm target)','#267eaa')]:
        line=np.r_[poly,poly[:1]];ax.plot(*line.T,label=label,color=color)
    ax.scatter(0,0,c='black',s=12);ax.set_aspect('equal');ax.set_xlabel('Hole x (mm)');ax.set_ylabel('Hole y (mm)');ax.legend(fontsize=8);ax.grid(alpha=.2)
    ax.set_title('CAD cross-section: centroid alignment biases wall clearance')
    out=ROOT.parent/'report/skill_fig';out.mkdir(parents=True,exist_ok=True)
    fig.savefig(out/'fig_s1c_entry_clearance.png',dpi=180)
    (ROOT/'s1c_geometry_evidence.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps({k:v for k,v in evidence.items() if k not in ['plug_polygon_mm','hole_polygon_mm','setup_boundaries']},indent=2))
if __name__=='__main__':main()
