"""Whole-vector state dropout for the DiT4DiT pour-water v2 recipe (train pipeline only).

With probability ``prob`` a sample's ``keys`` (default ``states``) are replaced by zeros of the
same shape and dtype; otherwise the sample is returned untouched. One draw per sample, shared by
all keys, never a partial zeroing.

Place it AFTER ``SinCosKeys``: zeroing the raw joint angles is not "no state" -- sin(0)=0 /
cos(0)=1 encode a real pose (all joints at 0 rad). An all-zero sin/cos vector matches no pose
(sin^2 + cos^2 = 0), so it is an unambiguous "state absent" signal that forces the action head to
rely on the images.

RNG: ``np.random`` global state, like FluxVLA's own random transforms (``AugVideo`` gates on
``np.random.random()``, fluxvla/transforms/transform_images.py:1213,1220). The train runner's
DataLoader reseeds it per worker (``worker_init_function``, fluxvla/engines/utils/torch_utils.py),
so workers draw independent streams.
"""
from __future__ import annotations

from typing import Iterable

import numpy as np
import torch

from fluxvla.engines import TRANSFORMS


@TRANSFORMS.register_module()
class StateDropout:
    """Zero the whole ``keys`` vectors of a sample with probability ``prob``.

    Args:
        keys: data keys to zero together (numpy arrays or torch tensors). Every key must be
            present, dropped or not, so a pipeline misconfiguration fails on the first sample.
        prob: drop probability in [0, 1].
    """

    def __init__(self, keys: Iterable[str] = ('states', ), prob: float = 0.2):
        prob = float(prob)
        if not 0.0 <= prob <= 1.0:
            raise ValueError(f'StateDropout prob must be in [0, 1], got {prob}')
        self.keys = tuple(keys)
        self.prob = prob

    def _check(self, data: dict) -> None:
        for key in self.keys:
            if key not in data:
                raise KeyError(f'StateDropout: key {key!r} missing from the sample')
            value = data[key]
            if not (torch.is_tensor(value) or isinstance(value, np.ndarray)):
                raise TypeError(f'StateDropout: {key!r} must be a numpy array or torch '
                                f'tensor, got {type(value).__name__}')

    def __call__(self, data: dict) -> dict:
        self._check(data)
        if self.prob > 0.0 and np.random.random() < self.prob:
            for key in self.keys:
                value = data[key]
                # zeros_like keeps shape, dtype (and device for tensors).
                data[key] = (torch.zeros_like(value) if torch.is_tensor(value)
                             else np.zeros_like(value))
        return data
