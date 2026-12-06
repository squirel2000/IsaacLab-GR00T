"""Offline SAM3 sweep of debug dumps; never used by the agent/controller."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from openarm_agent.perception import pose as P
from openarm_agent.diag.diagnostics import project, serial


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('--sam3_url', default='http://127.0.0.1:8114')
    parser.add_argument("--debug_gt", action="store_true", help="Explicit opt-in to offline diagnosis using saved GT.")
    args = parser.parse_args()
    if not args.debug_gt:
        parser.error("--debug_gt is required for this GT-based offline diagnostic")
    client = P.Sam3Http(args.sam3_url)
    # First three calls are reset + two pre-pick estimates; sweep all post-place calls.
    sources = []
    for seed_dir in sorted(args.root.glob('*/debug_perception/*')):
        sources.extend(sorted(seed_dir.glob('call_*/capture.npz'))[3:])
    for source in sources:
        dest = source.parent / 'prompt_sweep'
        dest.mkdir(exist_ok=True)
        if (dest / 'results.json').exists():
            continue
        cap = dict(np.load(source))
        rgb = cap['left_rgb']
        rows = []
        for prompt in ('black mug', 'mug', 'cup', 'black cup', 'coffee mug'):
            for threshold in (0.2, 0.1):
                mask, info = client.segment(rgb, prompt, threshold)
                row = {'prompt': prompt, 'min_score': threshold, 'found': mask is not None,
                       'info': {k: v for k, v in info.items() if k != 'mask_png_base64'}}
                if mask is not None:
                    name = prompt.replace(' ', '_') + '_' + str(threshold)
                    Image.fromarray(mask.astype('uint8')*255).save(dest / (name + '_mask.png'))
                    overlay = rgb.copy()
                    overlay[mask] = (0.5*overlay[mask] + 0.5*np.array([255, 30, 60])).astype('uint8')
                    Image.fromarray(overlay).save(dest / (name + '_overlay.png'))
                    points = P.backproject(cap['noisy_depth'], cap['left_K'], cap['left_pos_w'], cap['left_quat_w_ros'], mask)
                    est = P.estimate_object(points, 'mug')
                    row.update(mask_pixels=int(mask.sum()), points_before=len(points),
                               points_after=len(P.robust_inliers(points)), estimate=est)
                    if est.get('ok'):
                        row['raw_center_gt_error_mm'] = 1000*float(np.linalg.norm(est['xy'] - cap['gt_mug_pos_w'][:2]))
                    uv = project(cap['gt_mug_pos_w'], cap)
                    row['contains_projected_gt_origin'] = bool(uv['inside'] and mask[int(uv['uv'][1]), int(uv['uv'][0])])
                rows.append(row)
        (dest / 'results.json').write_text(json.dumps(rows, default=serial, indent=2))
        print(source.parent, flush=True)


if __name__ == '__main__':
    main()
