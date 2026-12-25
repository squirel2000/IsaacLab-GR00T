"""Pictures of one GF220 finger: the raw 640 x 480 camera frame and the 300 x 200 frame that the SDK straightens from it.

The raw frame shows the gel twice: through the slanted mirror (left, sharp) and directly at a low angle (right of the seam).
Both views, the light and the colour response come from config/gf220_optics.yaml, made by tools/fit_gf220.py. Gel axes: see config/gf220.yaml.
"""
import numpy as np
import torch
import torch.nn.functional as F
from scipy import fft, ndimage

from hdmi_env.config.load import load
from hdmi_env.sensors.gel import CELL, Gel, Skin

EDGES = (0.8, 2.5)  # mm, widths of the bright rims next to the lights
MAX_TILT = 0.6  # the response was fitted up to this surface tilt


def shade_basis(u, v, size):
    """Terms of the smooth colour field over the gel: a polynomial and the rims at the cable side and both long sides."""
    s, t = u / size[0], v / size[1]
    poly = [s**a * t**b for a in range(5) for b in range(5 - a)]
    rims = [np.exp(-d / e) * x**k for e in EDGES for d, x in ((u, t), (v, s), (size[1] - v, s)) for k in range(3)]
    return np.stack(poly + rims, -1)


def to_picture(h, k1, centre, u, v):
    """Pixels of gel points: homography, then the radial lens term."""
    p = np.stack((u, v, np.ones_like(u)), -1) @ np.asarray(h).T
    d = p[..., :2] / p[..., 2:] - centre
    return centre + d * (1 + k1 * (d**2).sum(-1, keepdims=True) / centre[0] ** 2)


def to_gel(h, k1, centre, x, y):
    d = target = np.stack((x, y), -1) - centre
    for _ in range(8):
        d = target / (1 + k1 * (d**2).sum(-1, keepdims=True) / centre[0] ** 2)
    p = np.concatenate((d + centre, np.ones(d.shape[:-1] + (1,))), -1) @ np.linalg.inv(np.asarray(h)).T
    return p[..., 0] / p[..., 2], p[..., 1] / p[..., 2]


class Gf220:
    def __init__(self, device="cpu", seed: int = 0):
        c, o = self.c, self.o = load("gf220"), load("gf220_optics")
        self.device, self.size = device, c["size"]
        self.gel = Gel(c["size"], c["thickness"], c["shear_modulus"], c["poisson"], device)
        self.rng = torch.Generator(device).manual_seed(seed)
        put = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.float32, device=device)
        (w, h), centre = c["image"], np.array(c["image"]) / 2
        x, y = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
        light, uv, eye, on = np.zeros((h, w, 3)) + o["dark"], np.zeros((h, w, 2)), np.zeros((h, w, 3)), np.zeros((h, w), bool)
        blur = np.where(x < o["seam"][0], 0.05, 0.25)  # mm, softness of the dots; the direct view is out of focus
        light[:, x[0] < o["seam"][0] * 0.2] = 2.0
        for name, side in (("mirror", x < o["seam"][0]), ("direct", x > o["seam"][1])):
            u, v = to_gel(o[f"{name}_view"], o["lens"], centre, x, y)
            chamfer = np.minimum(v, self.size[1] - v) + (self.size[0] - u) > o["chamfer"]
            m = side & (u > 0) & (u < self.size[0]) & (v > 0) & (v < self.size[1]) & chamfer
            light[m] = shade_basis(u[m], v[m], self.size) @ np.array(o[f"{name}_light"])
            uv[m], eye[m], on = np.stack((u[m], v[m]), -1), o[f"{name}_eye"], on | m
        soft = ndimage.gaussian_filter(np.clip(light, 0, 255), (0.8, 0.8, 0))
        self.light, self.uv, self.eye, self.blur, self.on = put(soft), put(uv), put(eye), put(blur), torch.as_tensor(on, device=device)
        self.tilt, self.dot_colour = put(o["tilt_response"]), put(c["dot_colour"])
        rows, cols = c["straight"]
        self.rest_uv = np.stack(np.meshgrid(*(np.arange(n) * p + a for n, p, a in zip(c["dots"], c["dot_pitch"], c["dot_first"])), indexing="ij"), -1)
        us = (np.arange(rows) + 0.5) * c["straight_scale"] + c["straight_origin"][0]
        vs = (np.arange(cols) + 0.5) * c["straight_scale"] + c["straight_origin"][1]
        at = to_picture(o["mirror_view"], o["lens"], centre, *np.meshgrid(us, vs, indexing="ij"))
        self.unwarp = put(at / centre - 1)[None]

    # --- contact
    def press(self, gap, force: float, shear=(0.0, 0.0), twist: float = 0.0) -> Skin:
        """gap [mm] on the gel cells (see gel.Gel.touch), force into the gel [N], shear along u and v [N], twist [N mm]."""
        gap = torch.as_tensor(gap, dtype=torch.float32, device=self.device)
        return self.gel.skin(self.gel.touch(gap, force), shear, twist)

    # --- pictures
    def _at(self, fields, uv):
        """Values of cell fields (n, rows, cols) at gel points."""
        g = torch.stack((uv[..., 1] / self.size[1], uv[..., 0] / self.size[0]), -1) * 2 - 1
        return F.grid_sample(fields[None], g[None], align_corners=False, padding_mode="border")[0]

    def raw(self, skin: Skin, noise: bool = True) -> torch.Tensor:
        """480 x 640 x 3 uint8, RGB."""
        c = self.c
        gu, gv = torch.gradient(skin.height, spacing=CELL)
        fields = torch.stack((skin.height, skin.du, skin.dv, gu, gv))
        height = self._at(fields[:1], self.uv)[0]
        seen = self.uv + (self.eye[..., :2] - self.uv) * (height / self.eye[..., 2].clamp(min=1.0))[..., None]  # the raised surface hides what is behind
        _, du, dv, gu, gv = self._at(fields, seen)
        up = 1 / torch.sqrt(1 + gu**2 + gv**2)
        across, along = (-gv * up).clamp(-MAX_TILT, MAX_TILT), (gu * up).clamp(-MAX_TILT, MAX_TILT)
        colour = self.light + torch.stack((across, along, across**2, along**2), -1) @ self.tilt * self.on[..., None]
        ink = seen - torch.stack((du, dv), -1)  # which spot of the gel is seen here
        pitch, first, n = (torch.tensor(c[k], device=self.device, dtype=torch.float32) for k in ("dot_pitch", "dot_first", "dots"))
        nearest = torch.minimum(((ink - first) / pitch).round().clamp(min=0), n - 1)
        off = (ink - first - nearest * pitch).norm(dim=-1)
        dot = torch.sigmoid((c["dot_diameter"] / 2 - off) / self.blur) * self.on
        colour = colour + dot[..., None] * (self.dot_colour - colour)
        if noise:
            colour = colour + torch.randn(colour.shape, generator=self.rng, device=self.device) * c["noise"]
        return colour.clamp(0, 255).round().to(torch.uint8)

    def straight(self, raw: torch.Tensor) -> torch.Tensor:
        """300 x 200 x 3 uint8 as the SDK shows it: top = cable side, bottom = finger tip."""
        x = raw.permute(2, 0, 1)[None].float()
        return F.grid_sample(x, self.unwarp, align_corners=False)[0].permute(1, 2, 0).round().to(torch.uint8)

    # --- reading a straightened picture, without knowledge of the simulation
    def dot_pixels(self) -> np.ndarray:
        """Resting dots in the straightened picture, 10 x 7 x (row, column)."""
        return (self.rest_uv - self.c["straight_origin"]) / self.c["straight_scale"]

    def track(self, straight, last=None) -> np.ndarray:
        """Dot shifts since rest in px, 10 x 7 x (towards the tip, across); nan where a dot is lost.

        last = shifts in the picture before; needed when dots move by more than half their distance, as on the real finger."""
        grey = np.array(straight.cpu() if torch.is_tensor(straight) else straight, float).mean(-1)
        dark = ndimage.gaussian_filter(grey, 6) - ndimage.gaussian_filter(grey, 1.2)
        peak = (dark == ndimage.maximum_filter(dark, 9)) & (dark > 6)
        found = np.array([ndimage.center_of_mass(np.clip(dark[a - 3:a + 4, b - 3:b + 4] - 0.25 * dark[a, b], 0, None)) + np.array([a - 3, b - 3])
                          for a, b in zip(*np.nonzero(peak)) if 3 <= a < grey.shape[0] - 3 and 3 <= b < grey.shape[1] - 3]).reshape(-1, 2) + 0.5
        rest = self.dot_pixels()
        shift = np.full(rest.shape, np.nan)
        if len(found):
            # neighbours move alike: start from the rest position and refine with the median shift around each dot
            guess = np.zeros(rest.shape) if last is None else np.nan_to_num(last)
            for _ in range(4 if last is None else 1):
                d = np.linalg.norm((rest + guess)[:, :, None] - found, axis=-1)
                k = d.argmin(-1)
                shift = np.where((d.min(-1) < 11)[..., None], found[k] - rest, np.nan)
                guess = np.stack([ndimage.generic_filter(shift[..., i], lambda x: np.nanmedian(x) if np.isfinite(x).any() else 0.0, 3, mode="nearest") for i in (0, 1)], -1)
        return shift

    def relief(self, straight, rest) -> np.ndarray:
        """Depth of the imprint [mm] on the straightened pixels, from the colour change against a picture without contact (as the SDK does it)."""
        now, old = (np.asarray(torch.as_tensor(x).cpu(), float) for x in (straight, rest))
        keep = np.ones(now.shape[:2])
        for x in (now, old):  # leave out the dots
            grey = ndimage.gaussian_filter(x.mean(-1), 1.0)
            keep[ndimage.grey_closing(grey, 13) - grey > 5] = 0
        keep = ndimage.minimum_filter(keep, 5)
        fill = lambda x: ndimage.gaussian_filter(x * keep, 3) / np.maximum(ndimage.gaussian_filter(keep, 3), 1e-6)
        change = np.stack([fill(now[..., i] - old[..., i]) for i in range(3)], -1)
        m, n = self.tilt.cpu().numpy(), np.zeros(change.shape[:2] + (2,))
        use = (ndimage.maximum_filter(np.maximum(now, old), (7, 7, 1)) < 250).astype(float)  # a full channel says nothing
        for _ in range(8):  # tilt that explains the colour, Gauss-Newton
            j = (m[:2] + 2 * n[..., None] * m[2:]) * use[..., None, :]
            miss = (change - np.concatenate((n, n**2), -1) @ m) * use
            n += np.linalg.solve(j @ np.swapaxes(j, -1, -2) + 30 * np.eye(2), (j @ miss[..., None]))[..., 0]
            n = n.clip(-MAX_TILT, MAX_TILT)
        n[(np.abs(change).max(-1) < 2.0)] = 0
        up = np.sqrt(np.clip(1 - (n**2).sum(-1), 0.2, 1))
        gu, gv = n[..., 1] / up, -n[..., 0] / up
        div = np.gradient(gu, axis=0) + np.gradient(gv, axis=1)
        lam = [2 * np.cos(np.pi * (np.arange(k) + 1) / k) - 2 for k in div.shape]  # the rim of the picture is taken as not pressed, like the SDK
        return fft.idstn(fft.dstn(div, norm="ortho") / (lam[0][:, None] + lam[1]), norm="ortho") * self.c["straight_scale"]

    def imprint(self, relief) -> tuple[np.ndarray, float]:
        """Centre (u, v) [mm] of the outline at 45 % of the depth, and the depth [mm], of the deepest imprint."""
        top = float(relief.max())
        parts = ndimage.label(relief > 0.45 * top)[0]
        w = ndimage.binary_fill_holes(parts == parts[np.unravel_index(relief.argmax(), relief.shape)]) if top > 0 else np.zeros(relief.shape)
        i, j = np.indices(relief.shape) + 0.5
        mean = lambda x: float((w * x).sum() / max(w.sum(), 1))
        at = np.array([mean(i), mean(j)]) * self.c["straight_scale"] + self.c["straight_origin"]
        eye = np.array(self.o["mirror_eye"])
        return at + (eye[:2] - at) * mean(relief) / 2 / eye[2], top  # raised slopes appear further away from the camera
