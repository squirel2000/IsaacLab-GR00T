"""Visual models of the HDMI plug and socket as USD, from the same cross-sections as the collision shapes. mm."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from hdmi_env.assets.draw import Drawing
from hdmi_env.physics.geometry import PLUG, SOCKET, plug_hulls, profile, socket_floor, socket_walls

N = 180  # corners per outline
ANGLES = np.linspace(0, 2 * np.pi, N, endpoint=False) + 1e-4
OVERMOLD = (20.5, 11.0, 30.0)  # width, thickness, length; the specification allows 20.9 x 11.45
FRAME, INSERT = (92.0, 216.0), (76.0, 200.0)  # desk socket box: aluminium frame and black insert, x and y
FACE = 6.0  # flat rim around the opening that the plug can slide on
GAP = 2.0  # the overmold stays this far from the seated socket (HDMI Specification 1.3, Figure 4-3)
LOOKS = {"steel": ((0.78, 0.78, 0.80), 1.0, 0.28), "black": ((0.025, 0.025, 0.03), 0.0, 0.5), "gold": ((0.9, 0.68, 0.25), 1.0, 0.3),
         "boot": ((0.02, 0.02, 0.022), 0.0, 0.55), "aluminium": ((0.72, 0.73, 0.75), 0.9, 0.35), "blue": ((0.02, 0.13, 0.55), 0.0, 0.4),
         "white": ((0.86, 0.86, 0.84), 0.0, 0.35)}


def shell_length(c: dict) -> float:
    return c["insertion_depth"] + GAP


def _sample(polygon) -> np.ndarray:
    """Outline of a star-shaped polygon at the same angles for every loop."""
    p = np.array(polygon, float)
    e = np.roll(p, -1, 0) - p
    d = np.stack((np.cos(ANGLES), np.sin(ANGLES)), 1)
    cross = lambda a, b: a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = cross(p, e) / cross(d[:, None], e)
        u = cross(p, d[:, None]) / cross(d[:, None], e)
    t[~((t > 0) & (u >= -1e-9) & (u <= 1 + 1e-9))] = np.inf
    return d * t.min(1)[:, None]


def _rounded(polygon, r) -> np.ndarray:
    p, out = np.array(polygon, float), []
    for i, corner in enumerate(p):
        a, b = p[i - 1] - corner, p[(i + 1) % len(p)] - corner
        a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
        cut = r / np.tan(np.arccos(np.clip(a @ b, -1, 1)) / 2)
        out += [(1 - u) ** 2 * (corner + a * cut) + 2 * u * (1 - u) * corner + u * u * (corner + b * cut) for u in np.linspace(0, 1, 7)]
    return _sample(out)


def _grow(loop, by) -> np.ndarray:
    t = np.roll(loop, -1, 0) - np.roll(loop, 1, 0)
    n = np.stack((t[:, 1], -t[:, 0]), 1)
    return loop + by * n / np.linalg.norm(n, axis=1, keepdims=True)


def _rectangle(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


def plug(c: dict, path: Path):
    """+z towards the tip, z = 0 at the front of the overmold, wide edge at +y."""
    f, tip = Drawing(path, LOOKS, 1e-3), shell_length(c)
    outer = _rounded(profile(c, PLUG), 0.5)
    inner = _grow(outer, -0.32)
    f.loft("shell", "steel", [(outer, -1), (outer, tip - 0.25), (_grow(outer, -0.18), tip), (inner, tip), (inner, tip - 1.2)])
    slot = _sample([(-5.725, 0.65), (5.725, 0.65), (5.725, -0.05), (4.75, -0.65), (-4.75, -0.65), (-5.725, -0.05)])
    f.loft("insulator", "black", [(inner, tip - 0.3), (_grow(slot, 0.3), tip - 0.3), (slot, tip - 0.9), (slot, tip - 6)], cap_last=True)
    for i in range(19):
        f.box(f"contact{i}", "gold", (0.3, 0.12, 4.0), ((i - 9) * 0.5, -0.62 if i % 2 else 0.62, tip - 3.6))
    for x, name in ((-2.5, "a"), (2.5, "b")):  # locking holes, 4 mm from the tip
        f.box(f"lock_{name}", "black", (1.4, 0.05, 1.4), (x, -c["plug_shell_h"] / 2, tip - 4.7))
    w, h, length = OVERMOLD
    body = _rounded(_rectangle(w, h), 2.0)
    f.loft("overmold", "boot", [(body * 0.55, -length - 10), (body * 0.62, -length - 2), (_grow(body, -0.6), -length - 1), (body, -length),
                                (body, -0.6), (_grow(body, -0.6), 0)], cap_first=True, cap_last=True)
    bends = np.array([(0, -36), (0, -48), (8, -60), (26, -66), (42, -76), (50, -96), (54, -130), (58, -170), (58, -215), (50, -250), (20, -275)], float)
    at = np.linspace(0, len(bends) - 1, 120)
    line = np.stack([np.interp(at, np.arange(len(bends)), bends[:, k]) for k in (0, 1)], 1)
    for _ in range(60):  # smooth the corners
        line[1:-1] = (line[:-2] + line[1:-1] + line[2:]) / 3
    f.tube("cable", "boot", np.insert(line, 1, 0.0, axis=1), 2.9)  # leaves between the fingers and runs up the wrist
    lift = tip - c["insertion_depth"] / 2
    for s in plug_hulls(c):
        f.collider(s.name, np.array(s.points) + (0, 0, lift), c["wall_friction"])
    f.collider("housing", [(x, y, z) for x in (-w / 2, w / 2) for y in (-h / 2, h / 2) for z in (-length, 0)], c["gel_friction"])
    f.body(c["plug_mass"], (0, 0, -length / 2 * 1e-3), (1.5e-5,) * 3)
    f.save()


def housing() -> tuple[np.ndarray, np.ndarray]:
    """The overmold as a closed triangle mesh (vertices, faces), same frame as plug()."""
    w, h, length = OVERMOLD
    body = _rounded(_rectangle(w, h), 2.0)
    levels = [(_grow(body, -0.6), -length - 1), (body, -length), (body, -0.6), (_grow(body, -0.6), 0)]
    points = np.concatenate([np.column_stack((loop, np.full(N, z))) for loop, z in levels] + [[[0, 0, -length - 1], [0, 0, 0]]])
    i, j = np.arange(N), np.roll(np.arange(N), -1)
    faces = [np.stack(t, 1) for k in range(len(levels) - 1) for a in (k * N,) for t in ((a + i, a + j, a + N + j), (a + i, a + N + j, a + N + i))]
    low, top, last = len(points) - 2, len(points) - 1, (len(levels) - 1) * N
    return points, np.concatenate(faces + [np.stack((np.full(N, low), j, i), 1), np.stack((np.full(N, top), last + i, last + j), 1)])


def _labels(file: Path):
    """Picture of the black insert, seen from the robot: up is +x, right is -y."""
    k, (w, h) = 8, INSERT
    im = Image.new("RGB", (round(h * k), round(w * k)), (16, 16, 18))
    d, font = ImageDraw.Draw(im), ImageFont.truetype("DejaVuSans.ttf", 38)
    for y, text in ((0, "HDMI"), (32, "USB 3.0"), (62, "LAN"), (-58, "110 V")):
        d.text(((h / 2 - y) * k, (w / 2 - 25.5) * k), text, font=font, fill=(225, 225, 225), anchor="mm")
    im.transpose(Image.Transpose.ROTATE_270).save(file)


def socket(c: dict, height: float, path: Path, second_edge: bool = False):
    """Desk socket box with the HDMI socket in the middle. Mouth at z = 0, hole towards -z, wide edge at +y."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _labels(picture := path.with_name("socket_labels.png"))
    f, deep = Drawing(path, LOOKS | {"insert": dict(diffuse=picture)}, 1e-3), c["insertion_depth"]
    hole = _rounded(profile(c, SOCKET), 0.4)
    rim, border = _grow(hole, 0.45), _sample(_rectangle(*INSERT))
    f.loft("insert", "insert", [(border, -height), (border, -0.6), (rim, -0.6)], flat_uv=INSERT)
    outside = _rounded(_rectangle(*FRAME), 5.0)
    f.loft("frame", "aluminium", [(outside, -height), (outside, -1.0), (_grow(outside, -0.7), -0.3), (_grow(border, 0.3), -0.3), (border, -0.9)])
    f.loft("liner", "steel", [(rim, -0.6), (rim, 0), (hole, 0), (hole, -deep)])
    f.loft("floor", "black", [(hole, -deep), (hole * 0.5, -deep)], cap_last=True)
    tongue = _sample([(-5.4, 0.45), (5.4, 0.45), (5.4, -0.1), (4.7, -0.45), (-4.7, -0.45), (-5.4, -0.1)])
    f.loft("tongue", "black", [(tongue, -deep), (tongue, -2.6), (tongue * 0.95, -2.0)], cap_last=True)
    for i in range(19):
        f.box(f"contact{i}", "gold", (0.3, 0.06, deep - 2.7), ((i - 9) * 0.5, -0.46 if i % 2 else 0.46, -(deep + 2.7) / 2))
    # neighbours, only for the look: two USB-A, one RJ45, one mains outlet; all lie flush
    for n, y in enumerate((24.0, 40.0)):
        f.box(f"usb{n}_rim", "steel", (14.5, 7.0, 0.5), (0, y, -0.6))
        f.box(f"usb{n}_hole", "black", (13.1, 5.6, 0.5), (0, y, -0.55))
        f.box(f"usb{n}_tongue", "blue", (11.0, 1.9, 0.5), (0, y + 1.0, -0.5))
    f.box("lan_rim", "steel", (16.0, 14.0, 0.5), (0, 62, -0.6))
    f.box("lan_hole", "black", (12.0, 10.0, 0.5), (0, 62, -0.55))
    f.box("lan_latch", "black", (6.0, 3.0, 0.5), (0, 67.5, -0.55))
    for i in range(8):
        f.box(f"lan_contact{i}", "gold", (0.45, 4.0, 0.5), ((i - 3.5) * 1.02, 58.5, -0.5))
    f.box("mains", "white", (42.0, 42.0, 0.6), (0, -58, -0.6))
    for i, x in enumerate((-6.35, 6.35)):
        f.box(f"mains_slot{i}", "black", (1.8, 8.0, 0.5), (x, -55, -0.5))
    f.box("mains_earth", "black", (5.0, 5.0, 0.5), (0, -66, -0.5))
    floor = socket_floor(c)
    f.collider("floor", [np.add(floor.pos, np.multiply(floor.half, k)) for k in np.array(np.meshgrid(*[(-1, 1)] * 3)).reshape(3, -1).T], c["wall_friction"])
    for s in socket_walls(c, FACE, second_edge):  # wide enough for the plug to slide around on the face while it looks for the hole
        f.collider(s.name, s.points, c["wall_friction"])
    (bx, by), x0, y0 = np.divide(FRAME, 2), c["socket_opening_w"] / 2 + FACE, c["socket_opening_h"] / 2 + FACE
    for n, (x1, x2, y1, y2) in enumerate(((-bx, bx, y0, by), (-bx, bx, -by, -y0), (x0, bx, -y0, y0), (-bx, -x0, -y0, y0))):
        f.collider(f"face{n}", [(x, y, z) for x in (x1, x2) for y in (y1, y2) for z in (-height, -0.3)], c["wall_friction"])
    f.save()
