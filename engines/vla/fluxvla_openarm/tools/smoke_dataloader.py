#!/usr/bin/env python3
"""Build a config's training dataset and fetch real samples (CPU; no training).

Catches key-name, video-decode (mp4v) and normalization-shape errors before a GPU job.
    cd engines/vla/FluxVLA && python ../fluxvla_openarm/tools/smoke_dataloader.py CONFIG [N]
"""
import sys

import torch
from mmengine import Config

if not torch.cuda.is_available():
    # fluxvla's eagle2 radio_model.py calls get_device_capability() at import time.
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

from fluxvla.engines import build_dataset_from_cfg  # noqa: E402


def main() -> None:
    cfg = Config.fromfile(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    ds = build_dataset_from_cfg(cfg.train_dataloader.dataset)
    it = iter(ds)
    for i in range(n):
        sample = next(it)
        shapes = {k: tuple(getattr(v, "shape", ())) for k, v in sample.items()}
        print(i, shapes)
        assert tuple(sample["actions"].shape)[-2] == 40, shapes["actions"]
        assert sample["embodiment_ids"].reshape(-1)[0] == 10
    print(f"OK: {n} samples")


if __name__ == "__main__":
    main()
