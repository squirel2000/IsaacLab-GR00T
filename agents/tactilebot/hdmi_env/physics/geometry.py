"""Collision shapes of the HDMI Type A socket and plug shell. mm; mouth plane z = 0, the hole goes to -z, plug axis +z up.

Cross-section (HDMI Specification 1.3, Figures 4-1 and 4-2): wide edge at +y, straight sides, a shallow step inwards,
then a bevel down to the narrow edge at -y. The bevels stop the plug from going in upside down.
"""
import math
from dataclasses import dataclass

WALL = 2.0  # mm, thickness of the socket walls
SOCKET, PLUG = "socket_opening", "plug_shell"


@dataclass(frozen=True)
class Box:
    name: str
    pos: tuple
    half: tuple


@dataclass(frozen=True)
class Hull:
    name: str
    points: tuple  # corners of one convex solid


def profile(c: dict, part: str) -> list[tuple]:
    """The eight corners (x, y), clockwise from the right end of the wide edge."""
    h = c[f"{part}_h"] / 2
    right = [(c[f"{part}_w"] / 2, h), (c[f"{part}_w"] / 2, h - c[f"{part}_side_h"]),
             (c[f"{part}_step_w"] / 2, c[f"{part}_step_h"] - h), (c[f"{part}_bottom_w"] / 2, -h)]
    return right + [(-x, y) for x, y in reversed(right)]


def socket_floor(c: dict) -> Box:
    t = WALL / 2
    return Box("floor", (0, 0, -c["insertion_depth"] - t),
               (c["socket_opening_w"] / 2 + WALL, c["socket_opening_h"] / 2 + WALL, t))


def _band(chain: list, d: float, wall: float = WALL) -> tuple[list, list]:
    """Inner line of a wall along the profile corners `chain`, moved outwards by d, and its outer line at wall.

    Both run this far past the ends, so neighbouring walls overlap and leave no gap at the corners.
    """
    edges = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(chain, chain[1:])]
    unit = [(x / math.hypot(x, y), y / math.hypot(x, y)) for x, y in edges]
    normal = [(-y, x) for x, y in unit]  # away from the hole, because the profile runs clockwise
    first = [chain[0][i] - wall * unit[0][i] for i in (0, 1)]
    last = [chain[-1][i] + wall * unit[-1][i] for i in (0, 1)]
    move = lambda p, n, by: (p[0] + by * n[0], p[1] + by * n[1])
    inner = [move(first, normal[0], d)]
    for p, a, b in zip(chain[1:-1], normal, normal[1:]):
        k = d / (1 + a[0] * b[0] + a[1] * b[1])
        inner.append((p[0] + k * (a[0] + b[0]), p[1] + k * (a[1] + b[1])))
    inner.append(move(last, normal[-1], d))
    return inner, [move(last, normal[-1], wall), move(first, normal[0], wall)]


def _ring(c: dict, name: str, low: float, high: float, grow: float, lead: float, wall: float) -> list[Hull]:
    """Six convex solids around a hole that is `grow` wider on every side than the socket opening, each with its 45 degree lead-in.

    A wall plus a separate lead-in would leave a hidden edge at the seam, and the plug catches on it. The step and the
    bevel of one side form one solid, because the edge between them points into the hole.
    """
    p = profile(c, SOCKET)
    chains = {"wide": (7, 0), "side_pos": (0, 1), "bevel_pos": (1, 2, 3), "narrow": (3, 4), "bevel_neg": (4, 5, 6),
              "side_neg": (6, 7)}
    walls = []
    for part, ids in chains.items():
        inner, outer = _band([p[i] for i in ids], grow, wall)
        mouth, _ = _band([p[i] for i in ids], grow + lead, wall)
        walls.append(Hull(name + part, tuple((*q, z) for ring, z in ((inner + outer, low), (inner, high - lead), (mouth + outer, high))
                                             for q in ring)))
    return walls


def socket_walls(c: dict, wall: float = WALL, second_edge: bool = False) -> list[Hull]:
    """The hole. second_edge = a wider entrance above the real hole, so that a plug that is off centre stops on the inner rim."""
    low = -c["insertion_depth"] - WALL
    if not second_edge:
        return _ring(c, "", low, 0.0, 0.0, c["lead_in"], wall)
    at, gap = -c["second_edge_depth"], c["second_edge_gap"]
    return (_ring(c, "inner_", low, at, 0.0, c["second_edge_lead"], wall) + _ring(c, "outer_", at, 0.0, gap, c["lead_in"], wall))


def plug_hulls(c: dict, flipped: bool = False) -> list[Hull]:
    """The plug shell as two convex solids, origin at its centre. flipped = turned upside down (180 degrees about z)."""
    s, z = -1 if flipped else 1, c["insertion_depth"] / 2
    p = [(s * x, s * y) for x, y in profile(c, PLUG)]
    return [Hull(name, tuple((*p[i], e) for i in ids for e in (-z, z)))
            for name, ids in (("shell_wide", (7, 0, 1, 2, 5, 6)), ("shell_narrow", (2, 3, 4, 5)))]


def max_tilt_deg(c: dict, depth_mm: float) -> float:
    """Largest tilt about the long side that the clearance allows at this depth."""
    return math.degrees(math.atan((c["socket_opening_h"] - c["plug_shell_h"]) / depth_mm))
