"""Compact S2 marker recording; same reference-sorted pixel displacement as G2b."""
from pathlib import Path
import numpy as np


def marker_grid(markers):
    m = np.asarray(markers)
    if m.shape != (2, 63, 2) or not np.isfinite(m).all():
        raise ValueError(f'invalid marker observation {m.shape}')
    order = np.lexsort((np.round(m[0, :, 0], 1), np.round(m[0, :, 1], 1)))
    return (m[1] - m[0])[order].reshape(7, 9, 2)


class MarkerLog:
    def __init__(self):
        self.steps, self.fields, self.shears = [], [], []

    def append(self, step, pads):
        # Retain the existing slip monitor's full-precision signal independently
        # of the compact stored grids; enabling logging must not quantize decisions.
        means = [np.mean(np.asarray(pads[s], dtype=float)[1] - np.asarray(pads[s], dtype=float)[0], axis=0)
                 for s in ('left', 'right')]
        self.shears.append(.5 * (means[0] - means[1]))
        self.steps.append(int(step))
        self.fields.append(np.stack([marker_grid(pads[s]) for s in ('left', 'right')]).astype(np.float16))

    def save(self, path):
        path = Path(path)
        with path.open('xb') as f:
            np.savez_compressed(f, step=np.asarray(self.steps, dtype=np.int64),
                                displacement=np.asarray(self.fields, dtype=np.float16),
                                units='pixel', axes='step,pad(left/right),y,x,xy', schema='s2-markers-v1')
        return path.name
