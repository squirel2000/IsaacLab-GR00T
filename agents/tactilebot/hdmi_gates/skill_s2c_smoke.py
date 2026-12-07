"""One bounded probe-only smoke; no retry and no collection loop."""
import argparse
from pathlib import Path
import skill_s2_collect as C
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--direction',type=int,choices=[0,90,180,270],required=True)
    p.add_argument('--probe',choices=['cross','tilt'],default='cross');p.add_argument('--root',type=Path,required=True);p.add_argument('--headless',action='store_true');a=p.parse_args()
    e=dict(episode_id=f'o1.3_d{a.direction}_t0',seed=1,split='smoke',offset_mm=1.3,offset_dir_deg=a.direction,
           tilt_deg=0.,tilt_dir_deg=0.,squeeze_n=40,grasp_rot_deg=0.)
    C.run(e,a.root,.5,headless=a.headless,timeout=900,rim_probe=a.probe,probe_only=True)
