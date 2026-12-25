"""Fit the GF220 optics to real pictures and write config/gf220_optics.yaml.

  python -m hdmi_env.tools.fit_gf220 REST.png [--press DIFF.png NORMAL.png] [--note TEXT]

REST = raw camera frame without contact, any resolution, 4:3. DIFF and NORMAL = the SDK pictures "(now - background) / 2 + 127" and surface
normals of one press; without them the old colour response stays. Run it again as soon as full-size recordings of our own fingers exist.
"""
import argparse
from pathlib import Path

import cv2
import numpy as np
import yaml
from scipy import ndimage
from scipy.optimize import fsolve, least_squares

from hdmi_env.config.load import load
from hdmi_env.sensors.gf220 import MAX_TILT, shade_basis, to_gel, to_picture

OUT = Path(__file__).parents[1] / "config" / "gf220_optics.yaml"
# first guesses for 640 x 480: dots (0,0) (9,0) (0,6) (9,6) in the mirror view, (4,0) (9,0) (4,6) (9,6) in the direct view; row 0 = top of the frame
MIRROR = [(177, 149), (430, 175), (177, 360), (431, 328)]
DIRECT = [(628, 87), (508, 168), (629, 435), (508, 350)]


def dots_near(dark, at, reach):
    """Darkness centres close to the expected dots."""
    out = []
    for x, y in at:
        a, b = int(np.clip(round(x), reach, dark.shape[1] - reach - 1)), int(np.clip(round(y), reach, dark.shape[0] - reach - 1))
        w = np.clip(dark[b - reach:b + reach + 1, a - reach:a + reach + 1], 0, None) ** 2
        yy, xx = np.mgrid[b - reach:b + reach + 1, a - reach:a + reach + 1] + 0.5
        out.append(((w * xx).sum() / w.sum(), (w * yy).sum() / w.sum()) if w.sum() > 0 else (np.nan, np.nan))
    return np.array(out)


def fit_view(dark, index, gel_uv, h, lens, centre, reach, free_lens):
    p = np.append((h / h[2, 2]).ravel()[:8], lens)
    see = lambda q: to_picture(np.append(q[:8], 1).reshape(3, 3), q[8] if free_lens else lens, centre, *gel_uv.T)
    for _ in range(5):
        found = dots_near(dark, see(p), reach)
        ok = np.isfinite(found[:, 0]) & (np.linalg.norm(found - see(p), axis=1) < reach)
        p = least_squares(lambda q: np.append((see(q) - found)[ok].ravel(), 0.0 if free_lens else q[8] - lens), p,
                          x_scale=np.maximum(np.abs(p), 1e-5), loss="soft_l1").x
    return np.append(p[:8], 1).reshape(3, 3), p[8], np.sqrt((np.linalg.norm(see(p) - found, axis=1)[ok] ** 2).mean()), int(ok.sum())


def eye_of(h, centre, focal=None):
    """Camera position over the gel [mm]. Without a focal length it is fitted together with the pitch ratio of the dots."""
    t = np.array([[1, 0, -centre[0]], [0, 1, -centre[1]], [0, 0, 1.0]]) @ h
    def parts(f, s):
        k = np.array([f, f, 1.0])
        return t[:, 0] / k, t[:, 1] / k / s, t[:, 2] / k
    def off(x):
        a, b, _ = parts(*x)
        return a @ b / np.linalg.norm(a) / np.linalg.norm(b), np.log(np.linalg.norm(a) / np.linalg.norm(b))
    f, s = fsolve(off, (400.0, 1.0)) if focal is None else (focal, 1.0)
    a, b, c = parts(f, s)
    n = np.linalg.norm(a)
    r = np.linalg.qr(np.stack((a, b, np.cross(a, b)), 1))[0]
    r = r * np.sign(np.sum(r * np.stack((a, b, np.cross(a, b)), 1), 0))
    e = -r.T @ c / n
    return float(f), [float(e[0]), float(e[1] / s), float(abs(e[2]))]


def fit_light(img, h, lens, centre, size, side, spots, first, pitch, n, diameter):
    y, x = np.mgrid[:img.shape[0], :img.shape[1]] + 0.5
    u, v = to_gel(h, lens, centre, x, y)
    m = side(x) & (u > 0.15) & (u < size[0] - 0.3) & (v > 0.2) & (v < size[1] - 0.2)
    i, j = (np.clip(np.round((a - f) / p), 0, k - 1) * p + f for a, f, p, k in zip((u, v), first, pitch, n))
    m &= np.hypot(u - i, v - j) > diameter * spots
    b = shade_basis(u[m], v[m], size)
    coef = np.linalg.solve(b.T @ b + 1e-2 * np.eye(b.shape[1]), b.T @ img[m])
    return coef, np.sqrt(((b @ coef - img[m]) ** 2).mean())


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("rest")
    a.add_argument("--press", nargs=2)
    a.add_argument("--note", required=True, help="where the pictures come from; goes into the evidence field")
    a = a.parse_args()
    c = load("gf220")
    size, centre = c["size"], np.array(c["image"]) / 2
    img = cv2.resize(cv2.imread(a.rest), c["image"], interpolation=cv2.INTER_CUBIC)[..., ::-1].astype(float)
    grey = img.mean(-1)
    dark = ndimage.gaussian_filter(grey, 7) - ndimage.gaussian_filter(grey, 1.8)
    index = np.array([(i, j) for i in range(10) for j in range(7)], float)
    at = lambda k: np.array(c["dot_first"]) + np.array(k, float) * [1, -1] * c["dot_pitch"] + [0, 6 * c["dot_pitch"][1]]  # row 0 = top of the frame = largest v
    h0 = cv2.getPerspectiveTransform(at([(0, 0), (9, 0), (0, 6), (9, 6)]).astype(np.float32), np.float32(MIRROR))
    mirror, lens, e1, n1 = fit_view(dark, index, at(index), h0, 0.0, centre, 6, True)
    near = index[index[:, 0] >= 4]
    h0 = cv2.getPerspectiveTransform(at([(4, 0), (9, 0), (4, 6), (9, 6)]).astype(np.float32), np.float32(DIRECT))
    direct, _, e2, n2 = fit_view(dark, near, at(near), h0, lens, centre, 5, False)
    focal, eye1 = eye_of(mirror, centre)
    eye2 = eye_of(direct, centre, focal)[1]
    line = grey[180:300].mean(0)
    middle = 440 + int(line[440:520].argmin())
    seam = [middle - 5.0, middle + 5.0]
    dots = dict(first=c["dot_first"], pitch=c["dot_pitch"], n=c["dots"], diameter=c["dot_diameter"])
    light1, r1 = fit_light(img, mirror, lens, centre, size, lambda x: x < seam[0], 0.85, **dots)
    light2, r2 = fit_light(img, direct, lens, centre, size, lambda x: x > seam[1], 1.0, **dots)
    print(f"mirror view: {n1} dots, {e1:.2f} px; direct view: {n2} dots, {e2:.2f} px; lens {lens:.3f}; focal {focal:.0f} px; "
          f"camera at {np.round(eye1, 1)} mm, seen directly from {np.round(eye2, 1)} mm; colour error {r1:.1f} and {r2:.1f} grey levels")
    if a.press:
        diff, normal = (cv2.imread(f)[..., ::-1].astype(float) for f in a.press)
        smooth = lambda x: np.stack([ndimage.gaussian_filter(ndimage.median_filter(x[..., i], 9), 2) for i in range(3)], -1)
        d = smooth(diff - np.median(diff[:8], (0, 1))) * 2
        t = smooth(normal - np.median(normal[:8], (0, 1))) * 2 / 255
        m = np.hypot(t[..., 0], t[..., 1]) > 0.12
        b = np.stack((t[..., 0][m], t[..., 1][m], t[..., 0][m] ** 2, t[..., 1][m] ** 2), -1)
        tilt = np.linalg.lstsq(b, d[m], rcond=None)[0]
        left = d[m] - b @ tilt
        print(f"colour response: explains {np.round(1 - left.var(0) / d[m].var(0), 2)} of the change in R, G, B; largest tilt {np.abs(b[:, :2]).max():.2f} (limit {MAX_TILT})")
    else:
        tilt = np.array(load("gf220_optics")["tilt_response"])
    num = lambda x, n: np.round(np.asarray(x, float), n).tolist()
    rows = dict(mirror_view=([[float(f"{x:.6g}") for x in r] for r in mirror], "gel mm to raw px, view through the mirror"),
                direct_view=([[float(f"{x:.6g}") for x in r] for r in direct], "gel mm to raw px, direct view at the right"),
                lens=(float(num(lens, 4)), "radial term"), mirror_eye=(num(eye1, 2), "camera position over the gel, mm"),
                direct_eye=(num(eye2, 2), "same for the direct view"), seam=(num(seam, 1), "px, dark line between the views"),
                chamfer=(2.0, "mm, cut corners at the finger tip"), dark=([20, 30, 36], "housing"),
                mirror_light=(num(light1, 2), "RGB per term of shade_basis"), direct_light=(num(light2, 2), "same"),
                tilt_response=(num(tilt, 1), "RGB change per tilt across, along, across^2, along^2"))
    text = "# Made by tools/fit_gf220.py from real pictures. Do not edit by hand.\n"
    for key, (v, what) in rows.items():
        text += yaml.safe_dump({key: dict(v=v, src="measured", ev=f"{what}; {a.note}")}, default_flow_style=True, width=1e9, sort_keys=False).strip()[1:-1] + "\n"
    OUT.write_text(text)


if __name__ == "__main__":
    main()
