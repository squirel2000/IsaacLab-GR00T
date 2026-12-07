"""Two-pad affine marker estimate of transverse plug rotation in the hand frame."""

import numpy as np

ALARM_DEG = .3
# Independent through-origin fits on the F3a X and F4b 0.6-degree Y ramps.
GAIN = np.array([1.0558160595577826, 1.0026814627753995])


def marker_coordinates(uv, valid):
    """Differential isotropic strain (hand X) and opposite image rotation (hand Y)."""
    affine = []
    for pad, mask in zip(uv, valid, strict=True):
        paired = mask.all(axis=0) & np.isfinite(pad).all(axis=(0, 2))
        if np.count_nonzero(paired) < 3:
            return None
        rest, live = pad[:, paired].astype(float)
        centered = rest - rest.mean(axis=0)
        flow = live - rest
        fit, _, rank, _ = np.linalg.lstsq(centered, flow - flow.mean(axis=0), rcond=None)
        if rank != 2:
            return None
        affine.append(fit)
    contrast = affine[0] - affine[1]
    return np.rad2deg(np.array([np.trace(contrast), contrast[1, 0] - contrast[0, 1]]) / 4.)


class SlipDetector:
    """Reference the settled grasp. Latch the first alarm and retain the peak for the seat report."""
    def __init__(self):
        self.reference = None
        self.estimate = None
        self.event = None
        self.peak_deg = 0.

    def update(self, tick, phase, uv, valid):
        sample = marker_coordinates(uv, valid)
        if phase == "fh_zero":
            if sample is not None:
                self.reference = sample
            return
        self.estimate = None
        if sample is None or self.reference is None:
            return
        self.estimate = np.r_[GAIN * (sample - self.reference), 0.]
        angle = float(np.linalg.norm(self.estimate))
        self.peak_deg = max(self.peak_deg, angle)
        if angle >= ALARM_DEG and self.event is None:
            self.event = dict(tick=int(tick), phase=phase, estimate_deg=angle,
                              hand_rotvec_deg=self.estimate.tolist())
            return self.event
