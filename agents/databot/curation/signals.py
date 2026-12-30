"""One pass over a video gives every number the camera checks need. Nothing is judged here, so a new threshold never
needs the video again."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np


@dataclass
class Camera:
    frames: int
    step: np.ndarray        # change between neighbouring frames, mean grey levels of a 160 x 120 picture
    back: np.ndarray        # change between a frame and the one two later
    light: np.ndarray       # mean brightness per frame
    dim: np.ndarray         # share of pixels darker than 10, per frame
    dark: float             # its median
    noise: float            # median of step
    seen: float             # share of the picture that ever differs from its median by more than 20
    sharp: float            # median variance of the Laplacian at 320 x 240, every 5th frame
    picture: np.ndarray | None      # median picture, 320 x 240


def frames_of(video) -> Iterator[np.ndarray]:
    """A path, or any object with read_frames() (the platform hands out bytes, not files)."""
    if hasattr(video, "read_frames"):
        yield from video.read_frames()
        return
    import cv2                      # here and below: the platform loads the list of checks where OpenCV is not installed
    cap = cv2.VideoCapture(str(video))
    while True:
        ok, x = cap.read()
        if not ok:
            return
        yield x


def measure(video) -> Camera:
    import cv2
    cv2.setNumThreads(1)
    small, view, sharp, dark = [], [], [], []
    for k, x in enumerate(frames_of(video)):
        g = cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) if x.ndim == 3 else x
        v = cv2.resize(g, (320, 240), interpolation=cv2.INTER_AREA)
        small.append(cv2.resize(v, (160, 120), interpolation=cv2.INTER_AREA))
        dark.append(float((small[-1] < 10).mean()))
        if k % 5 == 0:
            sharp.append(cv2.Laplacian(v, cv2.CV_64F).var())
            view.append(v)
    n, none = len(small), np.zeros(0)
    if n < 3:
        return Camera(n, none, none, none, none, 0.0, 0.0, 0.0, 0.0, None)
    s = np.stack(small).astype(np.int16)
    step = np.abs(np.diff(s, axis=0)).mean((1, 2))
    return Camera(n, step, np.abs(s[2:] - s[:-2]).mean((1, 2)), s.mean((1, 2)), np.array(dark), float(np.median(dark)), float(np.median(step)),
                  float((np.abs(s[::3] - np.median(s[::3], axis=0)) > 20).any(0).mean()), float(np.median(sharp)),
                  np.median(np.stack(view), 0).astype(np.uint8))


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) of every stretch of True."""
    e = np.diff(np.concatenate([[0], mask.astype(int), [0]]))
    return list(zip(np.flatnonzero(e == 1).tolist(), np.flatnonzero(e == -1).tolist()))


def longest(mask: np.ndarray) -> int:
    return max((b - a for a, b in runs(mask)), default=0)


def stopped(step: np.ndarray, w: int, same: float, share: float, refresh: float) -> np.ndarray:
    """Frames in which the feed has stopped: w equal pictures in a row, or mostly equal ones over twice that time. The
    codec renews a stopped picture every few frames, by less than refresh; new pictures of a slow camera differ by more."""
    out = np.zeros(len(step), bool)
    for a, b in runs(step < same):
        if b - a >= w:
            out[a:b] = True
    n = min(2 * w, len(step))
    if n:
        s = np.lib.stride_tricks.sliding_window_view(step, n)
        for k in np.flatnonzero(((s < same).mean(1) > share) & (s.max(1) < refresh)):
            out[k:k + n] = True
    return out
