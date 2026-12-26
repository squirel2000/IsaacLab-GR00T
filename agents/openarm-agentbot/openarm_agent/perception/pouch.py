"""Packing M3b: pouch and tray poses from the head RGB-D (SAM3 mask -> depth back-projection -> planar fit).

The skills read the same quantities the simulator observation gives (packing_scene_0/mdp/observations.py):
- pouch: centroid (x, y, z) and a planar yaw whose x axis is the pouch's SHORT axis, signed toward +x of the env
  (a pinch closes along the short axis); z up, no roll / pitch;
- tray: the floor slab centre (x, y, z), no rotation.

Camera: the head rig's pose is randomized at reset (+-5 mm, +-1 deg) and the reported camera pose is the nominal
one, i.e. an extrinsic calibration error of up to ~15 mm on the table (M3a snapshots: -14.7 / +13 mm). Before each
estimate the camera tilt and height are re-fitted to the table plane (known height TABLE_TOP_Z), as one would on the
real robot; the remaining error is the rig's x / y shift and yaw.

Estimates (pure numpy, world = env frame):
- pouch xy = mean of the masked points, yaw from the 2-D PCA of their xy (same sign rule), z = a high percentile
  of the visible (top) surface minus half the pouch thickness;
- tray xy = centre of the rim's bounding rectangle in the tray-yaw frame; z = the floor (low percentile of the
  interior points).
Thresholds and percentiles are fitted offline against the simulator poses of the M3a snapshots
(var/runs/packing/m3_skills/m3b_perception/).
"""

from __future__ import annotations

import numpy as np

from openarm_agent.perception.pose import backproject, robust_inliers

# segment_all with this prompt returns every bag instance (each with a score); the size test picks the target.
SAM3_PROMPTS = {"m2_qlatch": "smallest plastic bag", "sata_cable": "smallest plastic bag",
                "tie_bag": "smallest plastic bag", "tray": "orange tray"}
# Visible footprint (short, long) [m] of each pouch from the head camera (5-95 % spans of the masked points). The three
# bags look alike, so instances are told apart by size: on the 12 M3a plan views the Q-Latch (mesh 54 x 89 mm) measures
# 49.7-50.5 x 80.7-81.9 mm ("small plastic bag" took another bag in 1 of 12 views; "smallest plastic bag" + this size
# test picked the Q-Latch in 12 of 12). The 111 first-look views of the Q-Latch M3b runs (where the other two bags lie
# untouched) give the medians: Q-Latch 50.0 x 81.2, SATA cable bag 40.7 x 119.0 (p2-p98 40.2-41.3 x 117.9-119.4; its
# cable coil puts the top ~14 mm above the table), flat cable-tie bag 73.3 x 108.9 (71.6-74.0 x 108.1-109.5); with
# the tolerance below each size range holds exactly one deduplicated instance in 110/111 (SATA: none in 1) and 111/111
# views, and the three ranges do not overlap.
FOOTPRINT_M = {"m2_qlatch": (0.050, 0.081), "sata_cable": (0.041, 0.119), "tie_bag": (0.073, 0.109)}
FOOTPRINT_TOL_M = (0.010, 0.014)
# With a real depth camera's noise (depth_noisy). The SATA size above is the cable coil only: with ideal depth the
# outlier filter drops the flat film around it. Noise widens that filter, the film stays in, and the bag measures up to
# 53 x 141 mm: 42 (zed2i) and 46 (d435i) of 52 plan views failed the size test (2026-12-24, S8 r2 views). The range
# below takes both sizes; it still excludes the other two bags (long 81 mm; short 70 mm and more) and the tray floor.
NOISY_FOOTPRINT_M = {"sata_cable": ((0.049, 0.130), (0.013, 0.025))}


def size_test(pouch: str, noisy: bool = False):
    """((short, long), (tolerances)) [m] of the pouch's visible footprint."""
    return NOISY_FOOTPRINT_M[pouch] if noisy and pouch in NOISY_FOOTPRINT_M else (FOOTPRINT_M[pouch], FOOTPRINT_TOL_M)


TABLE_TOP_Z = 0.5964  # packing_scene_0_env_cfg.TABLE_TOP_Z (scene constant)
TABLE_X_M, TABLE_Y_M = (0.1314, 0.5886), (-0.89, 0.89)  # table-top extent, env frame (scene constant; a lying
# bag's centre is on it: round 2 had bag-sized low-score instances at y +961 mm (3480 carry) and x 97 mm (3461 plan))
PLANE_BAND_M = 0.015  # pixels within this of the table height (reported pose) seed the plane fit
PLANE_INLIER_M = 0.002
PLANE_BANDS_M = (PLANE_BAND_M, 0.045)  # second try when a depth scale error (2 % is 2 cm here) moves the table out of the first
PLANE_MAX_TILT_DEG = 6.0  # a larger correction is another surface, not the table (corrections seen: 2.9 and less)
# Half the tet-mesh thickness (Q-Latch 54 x 89 x 7.5 mm; the others = env POUCH_SPAWN_Z minus its 0.5 mm clearance)
HALF_THICKNESS_M = {"m2_qlatch": 0.00375, "sata_cable": 0.00675, "tie_bag": 0.00175}
POUCH_TOP_PERCENTILE = 75.0
TRAY_FLOOR_PERCENTILE = 10.0
MIN_POINTS = 40


def table_plane_extrinsics(cap: dict, table_z: float = TABLE_TOP_Z, step: int = 2, seed: int = 0):
    """Camera (pos, xyzw quat ROS) with its tilt and height re-fitted to the table plane seen in the depth image.

    RANSAC plane through the pixels near the table height (reported pose), then the smallest rotation that makes the
    plane's normal the world up axis and the camera height the plane distance. x, y and yaw stay as reported; the whole
    pose does (info ok False) when no plane near the table is level. Returns (pos, quat, info)."""
    from scipy.spatial.transform import Rotation

    K = np.asarray(cap["left_K"], float)
    depth = np.asarray(cap["left_depth"], float)
    pos = np.asarray(cap["left_pos_w"], float) - np.asarray(cap.get("env_origin", np.zeros(3)), float)
    rot = Rotation.from_quat(np.asarray(cap["left_quat_w_ros"], float))
    v, u = np.mgrid[0:depth.shape[0]:step, 0:depth.shape[1]:step]
    d = depth[v, u]
    ok = np.isfinite(d) & (d > 0)
    pc = np.stack([(u[ok] - K[0, 2]) * d[ok] / K[0, 0], (v[ok] - K[1, 2]) * d[ok] / K[1, 1], d[ok]], -1)
    pw = rot.apply(pc) + pos
    info = {}
    for band in PLANE_BANDS_M:
        cand = pc[np.abs(pw[:, 2] - table_z) < band]
        pos2, rot2, info = _level_plane(cand, pos, rot, table_z, seed)
        if info["ok"]:
            return pos2, rot2.as_quat(), info
    return pos, rot.as_quat(), info


def _level_plane(cand, pos, rot, table_z, seed):
    from scipy.spatial.transform import Rotation

    if len(cand) < 200:
        return pos, rot, {"ok": False, "n": int(len(cand))}
    rng = np.random.default_rng(seed)
    best_n, best = -1, None
    for _ in range(200):
        a, b, c = cand[rng.choice(len(cand), 3, replace=False)]
        n = np.cross(b - a, c - a)
        if np.linalg.norm(n) < 1e-9:
            continue
        n /= np.linalg.norm(n)
        inl = np.abs(cand @ n - n @ a) < PLANE_INLIER_M
        if inl.sum() > best_n:
            best_n, best = inl.sum(), inl
    q = cand[best]
    c0 = q.mean(axis=0)
    n = np.linalg.svd(q - c0, full_matrices=False)[2][2]  # thin: the full U is n x n (6 s, GBs)
    dist = float(n @ c0)
    if dist < 0:
        n, dist = -n, -dist
    corr = Rotation.align_vectors([rot.inv().apply([0.0, 0.0, 1.0])], [-n])[0]
    tilt = float(np.degrees(corr.magnitude()))
    if tilt > PLANE_MAX_TILT_DEG:
        return pos, rot, {"ok": False, "n": int(best_n), "tilt_deg": tilt}
    rot2 = rot * corr
    pos2 = pos.copy()
    pos2[2] = table_z + dist
    return pos2, rot2, {"ok": True, "n": int(best_n), "tilt_deg": tilt, "dh_mm": float((pos2[2] - pos[2]) * 1000)}


def short_axis_yaw(xy: np.ndarray) -> float:
    """Yaw (rad) of the short principal axis of 2-D points, signed toward +x (the observation's convention)."""
    c = xy - xy.mean(axis=0)
    _, vecs = np.linalg.eigh(c.T @ c)
    short = vecs[:, 0]
    if short[0] < 0:
        short = -short
    return float(np.arctan2(short[1], short[0]))


def yaw_quat(yaw: float) -> np.ndarray:
    """xyzw quaternion of a rotation about z (the simulator's order on Isaac Lab 3.0)."""
    return np.array([0.0, 0.0, np.sin(yaw / 2), np.cos(yaw / 2)])


# Bag centre in the head view. Q-Latch (admitted): the point mean. SATA / tie bag: the midpoint of the 1-99 percentile
# spans along the points' principal axes, which a missing or denser part of the view shifts less (S4 first plans,
# pouch frame: SATA long-axis error max 32.1 -> 16.7 mm with the bag cut by the image border in 2218; tie bag
# short-axis max 16.7 -> 13.7 mm). The S4 sweep passed +-15 mm / +-10 deg for both.
CENTRE = {"m2_qlatch": "mean", "sata_cable": "extent", "tie_bag": "extent"}


def extent_centre(xy: np.ndarray, q: float = 99.0) -> np.ndarray:
    c = xy.mean(axis=0)
    _, vecs = np.linalg.eigh((xy - c).T @ (xy - c))
    proj = (xy - c) @ vecs
    return c + vecs @ ((np.percentile(proj, 100 - q, axis=0) + np.percentile(proj, q, axis=0)) / 2)


def pouch_from_points(points: np.ndarray, half_thickness: float, centre: str = "mean") -> dict:
    pts = robust_inliers(points)
    if len(pts) < MIN_POINTS:
        return {"ok": False, "n_points": int(len(pts))}
    xy = pts[:, :2].mean(axis=0) if centre == "mean" else extent_centre(pts[:, :2])
    z = float(np.percentile(pts[:, 2], POUCH_TOP_PERCENTILE)) - half_thickness
    yaw = short_axis_yaw(pts[:, :2])
    ev = np.linalg.eigvalsh(np.cov((pts[:, :2] - xy).T))
    return {"ok": True, "pos": np.array([xy[0], xy[1], z]), "yaw": yaw, "quat": yaw_quat(yaw),
            "n_points": int(len(pts)), "elongation": float(np.sqrt(ev[1] / max(ev[0], 1e-12)))}


def tray_from_points(points: np.ndarray) -> dict:
    pts = robust_inliers(points, k=4.0)
    if len(pts) < MIN_POINTS:
        return {"ok": False, "n_points": int(len(pts))}
    floor_z = float(np.percentile(pts[:, 2], TRAY_FLOOR_PERCENTILE))
    yaw = short_axis_yaw(pts[:, :2])  # square tray: the axis only sets the rectangle's frame
    c, s = np.cos(yaw), np.sin(yaw)
    rot = np.array([[c, s], [-s, c]])
    local = pts[:, :2] @ rot.T
    lo, hi = np.percentile(local, 1, axis=0), np.percentile(local, 99, axis=0)
    centre = rot.T @ ((lo + hi) / 2)
    return {"ok": True, "pos": np.array([centre[0], centre[1], floor_z]), "n_points": int(len(pts)),
            "extent_m": (hi - lo).tolist()}


def footprint(points: np.ndarray) -> tuple[float, float]:
    """(short, long) extent [m] of points' xy along their principal axes (5-95 percentile spans)."""
    xy = points[:, :2] - points[:, :2].mean(axis=0)
    _, vecs = np.linalg.eigh(xy.T @ xy)
    proj = xy @ vecs
    span = np.percentile(proj, 95, axis=0) - np.percentile(proj, 5, axis=0)
    return float(min(span)), float(max(span))


def camera(cap: dict, self_calibrate: bool = True):
    if self_calibrate:
        return table_plane_extrinsics(cap)
    pos = np.asarray(cap["left_pos_w"], float) - np.asarray(cap.get("env_origin", np.zeros(3)), float)
    return pos, np.asarray(cap["left_quat_w_ros"], float), {"ok": False, "reported": True}


def pouch_candidates(cap: dict, sam3, cam, pouch: str = "m2_qlatch", min_score: float = 0.05,
                     noisy: bool = False) -> list[dict]:
    """Every SAM3 instance of the pouch prompt with its estimate and footprint; those of the right size first."""
    pos, quat, _ = cam
    (short, long_), tol = size_test(pouch, noisy)
    out = []
    for mask, info in sam3.segment_all(cap["left_rgb"], SAM3_PROMPTS[pouch], min_score=min_score):
        pts = backproject(cap["left_depth"], cap["left_K"], pos, quat, mask)
        est = pouch_from_points(pts, HALF_THICKNESS_M[pouch], CENTRE[pouch])
        if not est["ok"]:
            continue
        fs, fl = footprint(robust_inliers(pts))
        est.update(score=info["score"], footprint_mm=(round(fs * 1000, 1), round(fl * 1000, 1)),
                   size_ok=abs(fs - short) <= tol[0] and abs(fl - long_) <= tol[1],
                   mask_px=int(mask.sum()))
        out.append(est)
    out.sort(key=lambda e: (not e["size_ok"], -e["score"]))
    return out


def estimate(cap: dict, sam3, pouch: str = "m2_qlatch", min_score: float = 0.2, self_calibrate: bool = True) -> dict:
    """Pouch and tray estimates from one head capture {left_rgb, left_depth, left_K, left_pos_w, left_quat_w_ros,
    env_origin}; positions in the env frame."""
    out = {}
    if self_calibrate:
        cam_pos, cam_quat, out["camera"] = table_plane_extrinsics(cap)
    else:
        cam_pos = np.asarray(cap["left_pos_w"], float) - np.asarray(cap.get("env_origin", np.zeros(3)), float)
        cam_quat, out["camera"] = np.asarray(cap["left_quat_w_ros"], float), {"ok": False, "reported": True}
    for name, prompt in ((pouch, SAM3_PROMPTS[pouch]), ("tray", SAM3_PROMPTS["tray"])):
        mask, info = sam3.segment(cap["left_rgb"], prompt, min_score=min_score)
        row = {"prompt": prompt, "found": mask is not None, "score": info.get("score")}
        if mask is not None:
            pts = backproject(cap["left_depth"], cap["left_K"], cam_pos, cam_quat, mask)
            est = tray_from_points(pts) if name == "tray" else pouch_from_points(pts, HALF_THICKNESS_M[pouch], CENTRE[pouch])
            row.update(est, mask_px=int(mask.sum()))
        out["pouch" if name != "tray" else "tray"] = row
    return out


# ---------------------------------------------------------------------------------------------------- M3b checks
LYING_MAX_M = 0.015       # a lying bag's estimated centroid is at most this far above the table (tray floor +2 mm)
# a resting pouch's node centroid above the table top (simulator: M3a snapshots; M1.4 objects at start, every seed
# alike: Q-Latch 1.76, SATA 6.87, tie bag 1.40 mm). The plan uses it as the pouch height (the pick is relative to it).
LYING_CENTROID_DZ = {"m2_qlatch": 0.0018, "sata_cable": 0.0069, "tie_bag": 0.0014}
TRAY_FLOOR_DZ = 0.001     # tray floor slab centre above the table top (plate_pose z = 0.5974)
TRAY_INNER_HALF_M = 0.0605
# A dropped SATA bag can lie with one end on the tray wall. Its cable coil stays straight, so its middle is higher than
# LYING_CENTROID_DZ: ``leaning`` finds 19 of 282 recorded picks on Isaac Lab 3.1, 9.6-15.9 mm up, and its height from the
# camera estimate is 0.4 mm too low to 2.4 mm too high; 0 on the 50 admission picks of graph v4. Planned at the flat
# height the pinch holds the bag by its lower edge (8121 turned in the hand over the tray and fell). The film of the
# other two bags bends over the wall.
LEAN_HALF_LONG_M = {"sata_cable": 0.0595}  # half the coil's long side (FOOTPRINT_M)
TRAY_OUTER_HALF_M = 0.0625
TRAY_TOP_DZ = 0.020       # wall top above the table top
HOLD_NEAR_M = 0.05        # a missed pinch leaves the bag within this of where it lay at the plan
OTHER_BAG_M = 0.06        # an instance this close to a non-target bag seen at the first look is that bag
CARRY_PERSIST = 2         # consecutive carry looks that must see the bag lying before "dropped"
OTHER_BAG_MIN_SCORE = 0.2  # weak instances at the first look are not bags (data-1 3200: the empty tray at 0.06)
# An instance near where another bag lay is that bag only while the bag itself is not seen elsewhere in the view
# (round-2 3480: the dropped Q-Latch slid half under the tie bag, 56 mm from where that bag lay, and was discarded as
# the tie bag although the tie bag was segmented on its own; in round-1 3431 it went fully under the SATA cable bag and
# no camera instance of it exists, which no rule can recover). The other bag is "seen" when a confident
# instance of not-target size lies within OTHER_BAG_M of its first-look place with about its first-look footprint;
# an arm cutting a bigger bag to target size leaves no such instance, so the cut piece is still discarded.
OTHER_FP_TOL_M = 0.015    # per side, first-look footprint vs now (3480: tie bag 73 x 109 -> 78 x 121 after the bump)
SAME_INSTANCE_M = 0.02    # two instances closer than this are one object (SAM3 repeats an instance at low score)
# A bag that fell or was pushed can lie crumpled and fail the strict size test (data-2 replay: 3 of 30 re-plan views,
# 2 of 15 home views). When no instance passes it, take one with a loose bag-like footprint; the other bags are
# already excluded by where they lay at the first look, the empty tray floor (103 x 108 mm) by the short-side cap.
# Per pouch (short, long) ranges; SATA / tie bag: provisional (no crumpled views yet), each excludes the other two bags'
# untouched sizes and the tray floor.
LOOSE_M = {"m2_qlatch": ((0.025, 0.070), (0.045, 0.110)),
           "sata_cable": ((0.025, 0.055), (0.085, 0.155)),
           "tie_bag": ((0.058, 0.095), (0.060, 0.130))}
# (SATA long side up to 155 mm: in the 121 mm tray the 13.5 mm thick bag leans on a wall and its side face shows,
# S4 home views 131-146 mm; 140 left 3 of 20 "not found" -> repick -> lost.)
# A bag in the tray can lean on a wall or bunch up, so its estimated centroid sits higher than a lying bag's (S4 tie bag
# 2308, home view: 23.3 mm -> "not found" -> repick -> lost). Inside the perceived tray opening the height cap is
# IN_TRAY_MAX_M (Q-Latch too: v3 9536 leaned on the wall, estimate 18.6 mm up -> repick lost; task_done's 'placed' term
# allows 50 mm). A bag in the hand is never over the tray when the tray gate looks (home), and the carry check ignores
# the tray region.
IN_TRAY_MAX_M = 0.040
# First look only, SATA / tie bag: at the rest pose the right hand's fingers can cover part of a bag lying at the far
# right of the table (S4 tie bag 2317: 61.7 x 109.7 mm, the short side 11 mm short -> no target -> lost). When no
# instance passes the strict size, take one whose long side passes and whose short side is up to 25 mm short; each
# range excludes the other two bags' untouched sizes and the tray floor. Q-Latch keeps its admitted rules.
PARTIAL_FIRST_M = {"sata_cable": ((0.016, 0.051), (0.105, 0.133)),
                   "tie_bag": ((0.048, 0.083), (0.095, 0.123))}
# SATA / tie bag, once the other bags are known: a confident instance INSIDE the tray opening is the target when its short
# side is below the tray floor's (98-136 mm instances of the empty floor, score <= 0.08). A bag leaning in the tray shows
# its side face (S4 SATA 2212 home view: 62.7 x 142.0 mm, score 0.48 -> "not found" under both size tests).
IN_TRAY_SIZE_M = ((0.020, 0.090), (0.045, 0.160))
IN_TRAY_MIN_SCORE = 0.2
# SATA / tie bag, except in the carry check: an instance is never a part of a first-look bag that is smaller than it (a
# cut or covered bag only shrinks), i.e. one side longer than that bag's first-look side by more than OTHER_FP_TOL_M.
# S7 place misses (3650 / 3651 / 3750): the bag landed beside / onto the Q-Latch, which then showed only its uncovered
# part (19.8-27.6 x 82 mm or nothing), so "the other bag is seen elsewhere" failed and the 40.6 x 119.0 SATA bag /
# 75.7 x 108.8 tie bag next to it was discarded as the 50 x 81 mm Q-Latch -> repick lost.
def larger_than_other(fp_m, other_fp_m) -> bool:
    return bool(np.any(np.asarray(fp_m, float) - np.asarray(other_fp_m, float) > OTHER_FP_TOL_M))


# SATA / tie bag, home view and re-plan only: a bag that came down on the tray wall rests on it, partly inside, its
# estimated centroid higher than a lying bag's and outside the tray opening (S8 tie bag 9211: placed 61 mm off centre
# after turning ~70 deg in the hand; centroid 12.4 mm up on the wall, estimate 18.7 mm, 71.8 mm from the perceived tray
# centre -> "not found" -> repick lost). Within rim_band() outside the opening a target-size instance has the height
# cap IN_TRAY_MAX_M (loose sizes keep LYING_MAX_M: S7 SATA 3600 home view, a 54.7 x 139 mm piece of the bag in the tray
# at 63.5 mm, 26 mm up). Not in the hold / carry checks: there a bag held a few cm up next to the tray must not read as
# lying.
# One end of a long bag can rest on the wall while the rest lies outside: the band is half the bag, its flat film and the
# tray error (Isaac Lab 3.1 SATA 8114, dropped in the carry: leaning on the outside of the wall, centre 136 mm from the
# tray's, estimate 16-17 mm up, 1.7 mm over LYING_MAX_M -> "not found" -> repick lost).
def rim_band(pouch: str) -> float:
    return FOOTPRINT_M[pouch][1] / 2 + 0.020
# SATA / tie bag hold check: the hand at the hold point can cover most of a missed bag (S8 SATA 9109: the fingers landed
# on the tray's near wall and missed; the hand hid 54 mm of the 119 mm bag -> a 38.8 x 65.4 mm instance 31 mm from
# where it lay, no size test passed -> "held"). Near where the bag lay, a confident lying instance that is the target
# cut short (one side matches the target's, neither side is longer, the long side >= HOLD_CUT_MIN_M) is the missed bag.
HOLD_CUT_MIN_M = 0.040
# When SAM3 finds no tray in a view, the tray of the last plan look stands in (S8 r2 tie bag 9294: the bag lay in the
# tray 25.7 mm off centre, no "orange tray" mask at the tray gate -> every instance read as outside -> repick -> lost).
# The tray is a fixed fixture (0.0 mm drift in all 100 S8 r2 episodes); a plan look is from the start / home pose, the
# arm off the tray. The same holds for a tray that does not measure its full size: a bag lying across it splits the mask
# (v3 SATA 9583: 58 x 118 mm, centre 26 mm off, a bag 38 mm off centre read as outside twice), a bag on its wall
# stretches it (v3 Q-Latch 9536: 113 x 137 mm, 17 mm off). A whole tray measures 111-130 mm in every one of 389 cached
# first looks, centre error at most 14.8 mm; other sizes were up to 61 mm off.
TRAY_SIZE_M = (0.100, 0.130)


def whole_tray(tray: dict | None) -> bool:
    return tray is not None and all(TRAY_SIZE_M[0] <= e <= TRAY_SIZE_M[1] for e in tray["extent_m"])


def cut_target(fp_m, pouch: str, noisy: bool = False) -> bool:
    (s, l), (ts, tl) = size_test(pouch, noisy)
    fs, fl = (float(x) for x in fp_m)
    return fs <= s + ts and HOLD_CUT_MIN_M <= fl <= l + tl and (abs(fs - s) <= ts or abs(fl - l) <= tl)


def yaw_pose(xy, z, yaw: float) -> np.ndarray:
    return np.r_[float(xy[0]), float(xy[1]), float(z), yaw_quat(yaw)]


def leaning(pouch: str, xy, yaw: float, tray_xy) -> tuple[float, float]:
    """(rise [m] of the bag's middle above its flat height, slope along its long (y) axis) when the tray wall is under the
    bag's long middle line and its other end is on the table; (0, 0) for a bag that lies flat or bends over the wall."""
    half = LEAN_HALF_LONG_M.get(pouch)
    if half is None:
        return 0.0, 0.0
    axis, rel = np.array([-np.sin(yaw), np.cos(yaw)]), np.asarray(xy, float)[:2] - np.asarray(tray_xy, float)[:2]
    lo, hi = -np.inf, np.inf  # the part of the middle line over the tray (its walls are parallel to the env axes)
    for a, r in zip(axis, rel):
        if abs(a) < 1e-9:
            if abs(r) > TRAY_OUTER_HALF_M:
                return 0.0, 0.0
            continue
        ends = sorted(((-TRAY_OUTER_HALF_M - r) / a, (TRAY_OUTER_HALF_M - r) / a))
        lo, hi = max(lo, ends[0]), min(hi, ends[1])
    walls = [s for s in (lo, hi) if lo < hi and abs(s) < half]
    if not walls:
        return 0.0, 0.0
    slope, sign = min((TRAY_TOP_DZ / (half + min(sign * s for s in walls)), sign) for sign in (1, -1))
    return float(slope * half), float(sign * slope)


class PouchPerception:
    """Perceived pose source and checks of the Packing graph (M3b): every decision asks where the target bag LIES.

    A bag in the hand is hidden by the fingers; a lying bag is fully visible and told from the two other bags by its
    size, and by where the other bags were at the first look (an arm passing over a bigger bag can cut its mask to
    target size). One instance per episode; ``look`` takes one head capture (perception input only: RGB, depth,
    intrinsics, the camera's nominal pose).
    """

    def __init__(self, sam3, pouch: str = "m2_qlatch", min_score: float = 0.05, depth_noisy: bool = False):
        self.sam3, self.pouch, self.min_score = sam3, pouch, min_score
        self.depth_noisy = depth_noisy  # the depth comes from a real (or simulated-noise) camera, see NOISY_FOOTPRINT_M
        self.others: list[dict] = []  # {"xy", "fp"} of the non-target bags at the first look
        self.last_xy = None
        self.tray_plan = None  # the tray of the last plan look (stands in for an unseen or partly seen tray)
        self.carry_streak = 0
        self.looks = 0

    def observe(self, cap: dict) -> dict:
        """One head capture -> every pouch-prompt instance (estimate, footprint, score) and the tray; no decisions."""
        cam = camera(cap)
        cands = pouch_candidates(cap, self.sam3, cam, self.pouch, self.min_score, self.depth_noisy)
        tray = None
        mask, info = self.sam3.segment(cap["left_rgb"], SAM3_PROMPTS["tray"], min_score=0.2)
        if mask is not None:
            t = tray_from_points(backproject(cap["left_depth"], cap["left_K"], cam[0], cam[1], mask))
            tray = t if t["ok"] else None
        return {"camera": cam[2], "cands": cands, "tray": tray}

    def look(self, cap: dict, loose_ok: bool = True, strict_others: bool = False, partial_ok: bool = False,
             rim_ok: bool = False) -> dict:
        self.looks += 1
        return self.classify(self.observe(cap), loose_ok, strict_others, partial_ok, rim_ok)

    def _other_seen(self, other: dict, cands: list[dict], cand: dict) -> bool:
        """The non-target bag ``other`` (first look) is seen in this view as an instance other than ``cand``."""
        for d in cands:
            if (d is cand or d["size_ok"] or d["score"] < OTHER_BAG_MIN_SCORE
                    or d["pos"][2] - TABLE_TOP_Z > LYING_MAX_M
                    or np.linalg.norm(d["pos"][:2] - cand["pos"][:2]) < SAME_INSTANCE_M
                    or np.linalg.norm(d["pos"][:2] - other["xy"]) >= OTHER_BAG_M):
                continue
            fp = np.asarray(d["footprint_mm"], float) / 1000.0
            if np.all(np.abs(fp - other["fp"]) <= OTHER_FP_TOL_M):
                return True
        return False

    def _is_other(self, c: dict, cands: list[dict], strict_others: bool) -> bool:
        """Instance ``c`` is one of the non-target bags of the first look (see classify)."""
        for o in self.others:
            if (not strict_others and self.pouch in PARTIAL_FIRST_M
                    and larger_than_other(np.asarray(c["footprint_mm"], float) / 1000.0, o["fp"])):
                continue
            if np.linalg.norm(c["pos"][:2] - o["xy"]) < OTHER_BAG_M and (strict_others or not self._other_seen(o, cands, c)):
                return True
        return False

    def classify(self, obs: dict, loose_ok: bool = True, strict_others: bool = False, partial_ok: bool = False,
                 rim_ok: bool = False) -> dict:
        """The lying target-bag instances of one observation. ``strict_others``: any instance near where another bag lay
        is that bag (the carry check: a false "dropped" opens the hand on a held bag). ``partial_ok``: the first look may
        take a partly covered bag (PARTIAL_FIRST_M). ``rim_ok``: a bag resting on the tray wall counts (rim_band)."""
        cands, tray = obs["cands"], obs["tray"]
        tray_mem = self.tray_plan is not None and not whole_tray(tray)
        if tray_mem:
            tray = self.tray_plan

        def on_table(c):
            return TABLE_X_M[0] <= c["pos"][0] <= TABLE_X_M[1] and TABLE_Y_M[0] <= c["pos"][1] <= TABLE_Y_M[1]

        def lying_of(ok):
            out = []
            for c in cands:
                d_tray = np.inf if tray is None else float(np.abs(c["pos"][:2] - tray["pos"][:2]).max())
                in_tray = d_tray < TRAY_INNER_HALF_M
                on_rim = rim_ok and c["size_ok"] and d_tray < TRAY_INNER_HALF_M + rim_band(self.pouch)
                cap = IN_TRAY_MAX_M if in_tray or (on_rim and self.pouch in PARTIAL_FIRST_M) else LYING_MAX_M
                if not ok(c) or c["pos"][2] - TABLE_TOP_Z > cap or not on_table(c) or self._is_other(c, cands, strict_others):
                    continue
                out.append({**c, "in_tray": bool(in_tray)})
            return out

        lying, loose, partial = lying_of(lambda c: c["size_ok"]), False, False
        fs = lambda c: c["footprint_mm"][0] / 1000.0  # noqa: E731
        fl = lambda c: c["footprint_mm"][1] / 1000.0  # noqa: E731
        if not lying and self.others and loose_ok:  # only once the other bags are known (never at the first look)
            (s0, s1), (l0, l1) = LOOSE_M[self.pouch]
            lying = lying_of(lambda c: s0 <= fs(c) <= s1 and l0 <= fl(c) <= l1)
            loose = bool(lying)
        if not lying and self.others and loose_ok and self.pouch in PARTIAL_FIRST_M:
            (s0, s1), (l0, l1) = IN_TRAY_SIZE_M
            lying = [c for c in lying_of(lambda c: c["score"] >= IN_TRAY_MIN_SCORE and s0 <= fs(c) <= s1
                                         and l0 <= fl(c) <= l1) if c["in_tray"]]
            loose = bool(lying)
        if not lying and partial_ok and not self.others and self.pouch in PARTIAL_FIRST_M:
            (s0, s1), (l0, l1) = PARTIAL_FIRST_M[self.pouch]
            lying = [c for c in lying_of(lambda c: s0 <= fs(c) <= s1 and l0 <= fl(c) <= l1) if not c["in_tray"]]
            partial = bool(lying)
        return {"camera": obs["camera"], "cands": cands, "lying": lying, "tray": tray, "tray_mem": tray_mem,
                "loose": loose, "partial": partial}

    @staticmethod
    def _brief(o: dict) -> dict:
        return {"n_cands": len(o["cands"]), "n_lying": len(o["lying"]), "loose": o.get("loose", False),
                "partial": o.get("partial", False), "cut": o.get("cut", False), "tray_mem": o.get("tray_mem", False),
                "camera": o["camera"],
                "lying": [{"xy_mm": (c["pos"][:2] * 1000).round(1).tolist(), "footprint_mm": c["footprint_mm"],
                           "score": round(c["score"], 3), "in_tray": c["in_tray"]} for c in o["lying"][:3]],
                "tray_xy_mm": None if o["tray"] is None else (o["tray"]["pos"][:2] * 1000).round(1).tolist()}

    def plan_poses(self, cap: dict, first: bool = False) -> tuple[dict | None, dict]:
        """{"pouch": pose7, "plate": pose7} for planning (None when the bag is not found lying), and the look. A bag leaning
        on the tray wall is higher, and "lean" is its slope along its y axis."""
        if first:
            self.others, self.tray_plan = [], None
        o = self.look(cap, partial_ok=first, rim_ok=not first)
        if o["tray"] is not None and not o["tray_mem"]:
            self.tray_plan = o["tray"]
        target = next((c for c in o["lying"] if not c["in_tray"]), None) or (o["lying"][0] if o["lying"] else None)
        if first and target is not None:  # the other bags: confident instances lying on the table, not the tray
            self.others = [{"xy": c["pos"][:2].copy(), "fp": np.asarray(c["footprint_mm"], float) / 1000.0} for c in o["cands"]
                           if c["score"] >= OTHER_BAG_MIN_SCORE and c["pos"][2] - TABLE_TOP_Z < LYING_MAX_M
                           and np.linalg.norm(c["pos"][:2] - target["pos"][:2]) > OTHER_BAG_M
                           and (o["tray"] is None
                                or np.abs(c["pos"][:2] - o["tray"]["pos"][:2]).max() > TRAY_INNER_HALF_M)]
        if target is None or o["tray"] is None:
            return None, self._brief(o)
        self.last_xy = target["pos"][:2].copy()
        self.carry_streak = 0
        rise, lean = leaning(self.pouch, target["pos"][:2], target["yaw"], o["tray"]["pos"][:2])
        poses = {"pouch": yaw_pose(target["pos"][:2], TABLE_TOP_Z + LYING_CENTROID_DZ[self.pouch] + rise, target["yaw"]),
                 "plate": np.r_[o["tray"]["pos"][:2], TABLE_TOP_Z + TRAY_FLOOR_DZ, 0.0, 0.0, 0.0, 1.0],
                 **({"lean": lean} if lean else {})}
        return poses, self._brief(o)

    def hold(self, cap: dict) -> tuple[str, dict]:
        o = self.look(cap)
        near = [c for c in o["lying"] if self.last_xy is not None and np.linalg.norm(c["pos"][:2] - self.last_xy) < HOLD_NEAR_M]
        if not near and self.last_xy is not None and self.pouch in PARTIAL_FIRST_M:  # the missed bag cut by the hand
            o["cut"] = any(c["score"] >= OTHER_BAG_MIN_SCORE and c["pos"][2] - TABLE_TOP_Z <= LYING_MAX_M
                           and np.linalg.norm(c["pos"][:2] - self.last_xy) < HOLD_NEAR_M
                           and cut_target(np.asarray(c["footprint_mm"], float) / 1000.0, self.pouch, self.depth_noisy)
                           and not self._is_other(c, o["cands"], False) for c in o["cands"])
        return ("missed" if near or o.get("cut") else "held"), self._brief(o)

    def carry(self, cap: dict) -> tuple[bool, dict]:
        """Dropped when the bag is seen lying on the table (outside the tray) in CARRY_PERSIST looks in a row. The tray
        region is not trusted while the bag hangs above it (data-1 3230: low-score 'bags' on the tray floor under the
        carried bag); a drop into the tray is caught by the tray gate from the home pose."""
        on_table, look = self.carry_look(cap)
        self.carry_streak = self.carry_streak + 1 if on_table else 0
        return self.carry_streak >= CARRY_PERSIST, look

    def carry_look(self, cap: dict) -> tuple[bool, dict]:
        """One carry look: is the bag seen lying on the table (outside the tray)?"""
        o = self.look(cap, loose_ok=False, strict_others=True)  # strict: a false "dropped" opens the hand on a held bag
        return any(not c["in_tray"] for c in o["lying"]), self._brief(o)

    def where(self, cap: dict) -> tuple[str, dict]:
        """in_tray / outside / not_found, from a view of the scene (home pose for the tray gate)."""
        o = self.look(cap, rim_ok=True)
        if not o["lying"]:
            return "not_found", self._brief(o)
        return ("in_tray" if any(c["in_tray"] for c in o["lying"]) else "outside"), self._brief(o)
