"""Bounded, serial cardinal smokes on one card; no retries and no bulk collection."""
import argparse,json
from pathlib import Path
import skill_s2_collect as C
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--direction',required=True)
    p.add_argument('--probe',choices=['cross','tilt'],required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--headless',action='store_true');a=p.parse_args()
    directions=[int(d)for d in a.direction.split(',')]
    if len(directions)>4 or not set(directions)<={0,90,180,270}:p.error('at most four cardinal directions')
    for d in directions:
        e=dict(episode_id=f'o1.3_d{d}_t0',seed=1,split='smoke',offset_mm=1.3,offset_dir_deg=d,tilt_deg=0.,tilt_dir_deg=0.,squeeze_n=40,grasp_rot_deg=0.)
        try:result=C.run(e,a.root,.5,headless=a.headless,timeout=900,rim_probe=a.probe,probe_only=True)
        except Exception as error:result=dict(error=repr(error))
        print(json.dumps(dict(direction=d,result=result),default=str),flush=True)
    (a.root/f'batch_{a.direction}.done').write_text('done\n')
