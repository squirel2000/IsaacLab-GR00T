"""Outlines for the Studio images, on synthetic masks: no recordings, no SAM."""

import cv2
import numpy as np

from openarm_agent.verify import packing_overlays as overlays
from openarm_agent.verify.packing_cameras import SIZE


def disc(at, radius) -> np.ndarray:
    mask = np.zeros(SIZE[::-1], np.uint8)
    cv2.circle(mask, at, radius, 1, -1)
    return mask > 0


def test_rings_cover_the_mask_and_drop_specks():
    mask = disc((200, 150), 40) | disc((400, 300), 60) | disc((600, 20), 2)
    found = overlays.rings(mask)
    assert len(found) == 2
    drawn = np.zeros(SIZE[::-1], np.uint8)
    cv2.fillPoly(drawn, [np.array(r) for r in found], 1)
    kept = mask & ~disc((600, 20), 2)
    assert (drawn.astype(bool) & kept).sum() / (drawn.astype(bool) | kept).sum() > 0.95


def test_prompt_points_are_inside_and_apart():
    mask = np.zeros(SIZE[::-1], bool)
    mask[100:160, 100:400] = True
    points = np.array(overlays.prompt_points(mask))
    assert len(points) == 3 and mask[points[:, 1], points[:, 0]].all()
    assert min(np.linalg.norm(points[i] - points[j]) for i in range(3) for j in range(i)) > 30


def test_prompt_points_of_small_and_empty_masks():
    small = overlays.prompt_points(disc((50, 50), 5))
    assert small == [small[0]] * 3
    assert overlays.prompt_points(np.zeros(SIZE[::-1], bool)) == []


def test_window_is_4_by_3_inside_the_image():
    for points in ([[5, 5], [30, 20]], [[630, 470]], [[100, 100], [500, 200]], [[0, 0], [639, 479]]):
        x, y, w, h = overlays.window(points)
        assert abs(w / h - 4 / 3) < 0.01
        assert x >= 0 and y >= 0 and x + w <= SIZE[0] and y + h <= SIZE[1]
        assert all(x <= u <= x + w and y <= v <= y + h for u, v in points)
