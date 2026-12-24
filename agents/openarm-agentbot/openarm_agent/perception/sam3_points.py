"""Segment one object per image with SAM3 from points on it (offline, for figures and checks).

Runs in the SAM3 venv like sam3_server.py, so it imports nothing from openarm_agent.

    <venv-sam3>/bin/python openarm_agent/perception/sam3_points.py in.npz out.npz

in.npz: images (n, h, w, 3) uint8, points (n, k, 2) pixels. out.npz: masks (n, h, w) bool, scores (n,).
"""
import argparse
import glob
import os
import sys

import numpy as np
import torch
from PIL import Image

DEFAULT_CKPT = os.path.expanduser("~/.cache/huggingface/hub/models--facebook--sam3/snapshots/*/sam3.pt")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("target")
    ap.add_argument("--checkpoint")
    a = ap.parse_args()
    checkpoint = a.checkpoint or next(iter(sorted(glob.glob(DEFAULT_CKPT))), None)
    if not checkpoint:
        print(f"SAM3 weights not found: {DEFAULT_CKPT}", file=sys.stderr)
        return 2
    from sam3.model.sam3_image_processor import Sam3Processor
    from sam3.model_builder import build_sam3_image_model

    model = build_sam3_image_model(checkpoint_path=checkpoint, load_from_HF=False, device="cuda", enable_inst_interactivity=True)
    processor = Sam3Processor(model, device="cuda", confidence_threshold=0.0)
    with np.load(a.source) as data:
        images, points = data["images"], data["points"]
    masks, scores = [], []
    for image, at in zip(images, points):
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            state = processor.set_image(Image.fromarray(image))
            options, score, _ = model.predict_inst(state, point_coords=np.asarray(at, float),
                                                   point_labels=np.ones(len(at), int), multimask_output=True)
        best = int(np.argmax(score))
        masks.append(np.asarray(options[best]) > 0)
        scores.append(float(score[best]))
    np.savez_compressed(a.target, masks=np.array(masks), scores=np.array(scores))
    print(f"{len(masks)} images, peak {torch.cuda.max_memory_allocated() / 1e9:.1f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
