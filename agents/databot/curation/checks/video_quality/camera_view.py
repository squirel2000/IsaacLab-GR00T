from __future__ import annotations

import numpy as np

from ...baseline import unpng
from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class CameraView(BaseCheck):
    """Is this the view the camera should have? A wrist camera has to follow its arm; a fixed camera has to show the same
    scene as in the accepted episodes of its setup."""
    name = "camera_view"
    label, plain = "視角不對", "腕部鏡頭沒有跟著手臂、固定鏡頭移位，或兩支鏡頭互換"
    codes = ("camera.wrong_view", "camera.moved", "camera.swapped")
    keys = {"wrong_view_travel": ("手臂至少動多少才判斷", "≥", "rad"), "wrong_view_seen": ("腕部畫面至少要有多少在變", "≥", "比例"),
            "view_shift": ("固定鏡頭可移位", "≤", "px（寬 320）"), "view_shift_agree": ("同方向的區塊比例下限", "≥", "比例"), "wrong_view_sharp": ("清晰度低於多少不判斷", "≥", ""), "view_shift_blocks": ("至少幾個有紋理的區塊", "≥", "塊"),
            "setup_min": ("同一組鏡頭設置最少集數", "≥", "集"), "swap_margin": ("互換判定的相關差", "≤", "")}
    group = True

    def find(self, ep, m):
        out, groups = [], ep.groups("action")
        mounts = (ep.card.get("camera_mounts") or {}).get("value", {})
        for cam, x in self.cameras(ep, live=False).items():
            m.setdefault("pictures", {})[cam] = x.picture
            m[f"cam_seen/{cam}"] = x.seen
        for cam, x in self.cameras(ep).items():
            limb = mounts.get(cam)
            travel = float(np.ptp(ep.action[:, groups[limb]], axis=0).max()) if limb in groups else 0.0
            if travel > self.th("wrong_view_travel") and x.seen < self.th("wrong_view_seen") and x.sharp > self.th("wrong_view_sharp"):
                out.append(Finding("camera.wrong_view", f"camera:{cam}", f"{limb} travels {travel:.1f} rad but only {x.seen:.0%} of its view changes"))
        return out

    def compare(self, r, base):
        out, pics = [], r["metrics"].get("pictures", {})
        ref = {cam: unpng(p) for cam, p in base["setups"].get(r["dataset"], {"pictures": {}})["pictures"].items()}
        if pics and not ref:
            r["skipped"]["setup"] = f"{self.unknown_setup(r)}: swapped and moved cameras were not checked"
        mounts = (r["card"].get("camera_mounts") or {}).get("value", {})
        for cam, p in pics.items():
            if cam not in ref or mounts.get(cam) != "fixed":
                continue
            px, agree, blocks = view_shift(ref[cam], p)
            r["metrics"][f"cam_shift/{cam}"] = [px, agree, blocks]
            if blocks < self.th("view_shift_blocks"):
                r["skipped"][f"view_shift/{cam}"] = f"only {blocks} textured blocks in the picture, {self.th('view_shift_blocks')} needed"
            elif px >= self.th("view_shift") and agree >= self.th("view_shift_agree"):
                out.append(Finding("camera.moved", f"camera:{cam}", f"view is {px:.0f} px (of 320) away from this setup's reference"))
        looks = {cam: max(ref, key=lambda k: alike(ref[k], p)) for cam, p in pics.items() if cam in ref}
        for a, b in looks.items():
            if a < b and looks.get(b) == a and min(alike(ref[b], pics[a]) - alike(ref[a], pics[a]), alike(ref[a], pics[b]) - alike(ref[b], pics[b])) > self.th("swap_margin"):
                out.append(Finding("camera.swapped", f"camera:{a}", f"{a} and {b} show each other's view"))
        return out


def view_shift(ref: np.ndarray, img: np.ndarray, reach: int = 14) -> tuple[float, float, int]:
    """Shift by vote of picture blocks: an object that moved changes a few blocks, a bumped camera changes them all."""
    import cv2

    def edges(x):
        x = cv2.GaussianBlur(x.astype(np.float32), (3, 3), 0)
        return np.minimum(np.hypot(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1)), 200)
    a, b, votes = edges(ref), edges(img), []
    for y in range(reach, 240 - reach - 39, 34):
        for x in range(reach, 320 - reach - 51, 48):
            t = a[y:y + 40, x:x + 52]
            if t.std() < 12:
                continue
            c = cv2.matchTemplate(b[y - reach:y + 40 + reach, x - reach:x + 52 + reach], t, cv2.TM_CCOEFF_NORMED)
            _, v, _, p = cv2.minMaxLoc(c)
            if v >= 0.6:
                votes.append((p[0] - reach, p[1] - reach))
    if not votes:
        return 0.0, 0.0, 0
    v = np.array(votes, float)
    mid = np.median(v, 0)
    return float(np.hypot(*mid)), float((np.abs(v - mid).max(1) <= 1).mean()), len(v)


def alike(a: np.ndarray, b: np.ndarray) -> float:
    """Correlation of two pictures at 40 x 30."""
    def f(x):
        import cv2
        x = cv2.resize(x, (40, 30), interpolation=cv2.INTER_AREA).astype(np.float32)
        x -= x.mean()
        return x / (np.linalg.norm(x) + 1e-6)
    return float((f(a) * f(b)).sum())
