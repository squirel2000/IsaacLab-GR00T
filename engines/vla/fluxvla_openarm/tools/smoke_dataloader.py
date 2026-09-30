#!/usr/bin/env python3
"""Build a config's training dataset and fetch real samples (CPU; no training).

Catches key-name, video-decode (mp4v) and normalization-shape errors before a GPU job.
    cd engines/vla/FluxVLA && python ../fluxvla_openarm/tools/smoke_dataloader.py CONFIG [N] \
        [--dump-png DIR] [--dump-count K]

The per-sample assertions depend on the config's model type: GR00T N1.7 (horizon 40, embodiment
id 10) or DiT4DiT (tiled video [3, T, H, V*W], actions [horizon, action_dim], first
ori_action_dim action dims valid), with the DiT4DiT expectations read from the config itself.

Both report the saturation of the normalized actions: the fraction of valid (action_masks) values
with |x| >= 0.999. clip_norm=True keeps every action in [-1, 1] even with wrong statistics, so a
range check alone proves nothing; wrong bounds show up as mass piled on +-1. The bound applies to
the continuous RELATIVE dims (the config's RelativeActions mask: the arms), where per-step
min/max bounds should rarely be hit. The ABSOLUTE hand dims are reported but not bounded: their
min/max are q01/q99 and the hand commands sit at open (= q01, e.g. exactly 0.0) or closed (~q99)
most of the time, so ~90% of them land on +-1 by design (measured on the 0519 dataset). The
DiT4DiT run fails when the relative dims exceed MAX_SATURATION; N1.7 only reports.

Train-only augmentations (DiT4DiT v2): the fraction of samples whose `states` are ALL zero is
always reported. When the train pipeline has a StateDropout, that fraction must lie within
max(4 binomial sigmas, 0.05) of its prob (a real sin/cos state is never all zero: sin^2+cos^2=1).
`--dump-png DIR` writes the first K samples' first and last video frames (all views tiled, one
above the other) as sample<i>_first_last.png, to eyeball an AugVideo crop/jitter that varies
across samples but is shared by every frame and view of one sample.
"""
import argparse
import math
import os
import sys
import time

import numpy as np
import torch
from mmengine import Config

if not torch.cuda.is_available():
    # fluxvla's eagle2 radio_model.py calls get_device_capability() at import time.
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

from fluxvla.engines import build_dataset_from_cfg  # noqa: E402

SATURATION_LEVEL = 0.999
MAX_SATURATION = 0.05


def _train_transforms(cfg):
    return cfg.train_dataloader.dataset.datasets[0].transforms


def _relative_mask(cfg):
    """Boolean mask of the relative (delta) action dims, from the config's RelativeActions."""
    for t in _train_transforms(cfg):
        if t.type in ("RelativeActions", "DeltaActions"):
            return np.asarray(t.mask, dtype=bool)
    return np.zeros(0, dtype=bool)


def _saturated_counts(sample, dims):
    """(#valid normalized values with |x| >= SATURATION_LEVEL, #valid values) in action `dims`."""
    actions = np.abs(np.asarray(sample["actions"], dtype=np.float32))
    valid = np.asarray(sample["action_masks"]).astype(bool)
    selected = np.zeros(actions.shape[-1], dtype=bool)
    selected[:dims.shape[0]] = dims
    valid = valid & selected
    return int((actions[valid] >= SATURATION_LEVEL).sum()), int(valid.sum())


def _check_n17(sample, shapes):
    assert tuple(sample["actions"].shape)[-2] == 40, shapes["actions"]
    assert sample["embodiment_ids"].reshape(-1)[0] == 10


def _dit4dit_checker(cfg):
    head = cfg.model.vla_head
    transforms = _train_transforms(cfg)
    video = [t for t in transforms if t.type == "PrepareVideo"][0]
    resize = [t for t in transforms if t.type == "ResizeImages"][0]
    images = (3, video.frame_window_size, resize.height, video.num_views * resize.width)
    actions = (head.action_horizon, head.action_dim)
    valid = head.ori_action_dim

    def check(sample, shapes):
        assert shapes["images"] == images, (shapes["images"], images)
        assert shapes["actions"] == actions, (shapes["actions"], actions)
        assert shapes["states"] == (1, head.state_dim), shapes["states"]
        masks = np.asarray(sample["action_masks"]).astype(bool)
        assert masks[..., :valid].all() and not masks[..., valid:].any(), masks.sum(-1)
        assert np.isfinite(np.asarray(sample["actions"], dtype=np.float32)).all()

    return check


def _checker(cfg):
    """(per-sample check, whether the saturation bound is enforced)."""
    if cfg.model.type == "DiT4DiTVLA":
        return _dit4dit_checker(cfg), True
    return _check_n17, False   # N1.7: reported only, behaviour unchanged


def _state_dropout_prob(cfg):
    """prob of the train pipeline's StateDropout, or None when it has none."""
    for t in _train_transforms(cfg):
        if t.type == "StateDropout":
            return float(t.prob)
    return None


def _states_all_zero(sample) -> bool:
    return bool(np.all(np.asarray(sample["states"], dtype=np.float32) == 0))


def _check_state_dropout_rate(n_zero: int, n: int, prob) -> None:
    """Fail when the all-zero-states fraction is implausible for the config's StateDropout prob
    (None: no StateDropout, so no sample may be all zero)."""
    rate = n_zero / max(n, 1)
    if prob is None:
        assert n_zero == 0, f"{n_zero}/{n} samples have all-zero states without a StateDropout"
        return
    tol = max(4 * math.sqrt(prob * (1 - prob) / max(n, 1)), 0.05)
    assert abs(rate - prob) <= tol, (
        f"all-zero states in {rate:.2%} of samples, StateDropout prob {prob} (tolerance {tol:.3f})")


def first_last_tile(images) -> np.ndarray:
    """[3, T, H, W] float video in [0, 1] -> HWC uint8 [2H, W, 3]: frame 0 above frame T-1."""
    video = np.asarray(images, dtype=np.float32)
    assert video.ndim == 4 and video.shape[0] == 3, video.shape
    both = np.concatenate([video[:, 0], video[:, -1]], axis=1)          # [3, 2H, W]
    return (np.clip(both, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).transpose(1, 2, 0)


def _dump_png(sample, out_dir: str, i: int) -> str:
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"sample{i}_first_last.png")
    Image.fromarray(first_last_tile(sample["images"])).save(path)
    return path


def _parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("config")
    p.add_argument("n", nargs="?", type=int, default=3, help="samples to fetch (default 3)")
    p.add_argument("--dump-png", default=None, metavar="DIR",
                   help="write the first --dump-count samples' first/last frames as PNGs")
    p.add_argument("--dump-count", type=int, default=2)
    return p.parse_args(argv)


def main(argv=None) -> None:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    cfg = Config.fromfile(args.config)
    n = args.n
    check, enforce_saturation = _checker(cfg)
    dropout_prob = _state_dropout_prob(cfg)
    n_zero_states = 0
    ds = build_dataset_from_cfg(cfg.train_dataloader.dataset)
    it = iter(ds)
    start = time.perf_counter()
    rel = _relative_mask(cfg)
    groups = {"relative": rel, "absolute": ~rel}
    counts = {name: [0, 0] for name in groups}
    for i in range(n):
        sample = next(it)
        shapes = {k: tuple(getattr(v, "shape", ())) for k, v in sample.items()}
        print(i, shapes)
        check(sample, shapes)
        n_zero_states += _states_all_zero(sample)
        if args.dump_png and i < args.dump_count:
            print(f"  wrote {_dump_png(sample, args.dump_png, i)}")
        for name, dims in groups.items():
            sat, cnt = _saturated_counts(sample, dims)
            counts[name][0] += sat
            counts[name][1] += cnt
    elapsed = time.perf_counter() - start
    fractions = {name: sat / max(cnt, 1) for name, (sat, cnt) in counts.items()}
    for name, (sat, cnt) in counts.items():
        print(f"action saturation (|x| >= {SATURATION_LEVEL}) {name} dims: "
              f"{fractions[name]:.4f} ({sat}/{cnt} valid values)")
    print(f"all-zero states: {n_zero_states}/{n} samples ({n_zero_states / max(n, 1):.2%}); "
          f"StateDropout prob: {dropout_prob}")
    _check_state_dropout_rate(n_zero_states, n, dropout_prob)
    if enforce_saturation:
        assert counts["relative"][1] > 0, "no relative action dims to check"
        assert fractions["relative"] < MAX_SATURATION, (
            f"{fractions['relative']:.2%} of normalized relative (arm) actions saturate at +-1: "
            "check the per-step action statistics")
    print(f"OK: {n} samples ({n / elapsed:.2f} samples/s, single process)")


if __name__ == "__main__":
    main()
