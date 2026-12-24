"""S1 camera consistency: do the configured intrinsics and extrinsics match what the simulator rendered? (CPU)

The tray is the calibration target. Its size and pose are known, so its outline can be drawn with the configured
camera and compared with the orange outline in the recorded image. A least-squares fit then moves the camera until
the two outlines agree; how far it had to move is the configuration error:

- intrinsics: fx, fy, cx, cy [px];
- extrinsics: camera position [mm] and rotation [deg] in its parent (wrist: link7; head: the ZED_X rig).

Only frames where the arms had been still for 8 frames are used, because the wrist images lag the recorded joints.
The head camera also has a depth image; there the known height of the table joins the fit, because the tray alone is
small and always at the same distance.

The camera pose the simulator reports for the head camera is one reset old (see task_runner.capture_head). It is
what perception starts from, so its error is listed too, but it says nothing about the configured camera.

    python -m openarm_agent.verify.packing_camera_check --out <dir> --limit_px 1 --limit_mm 2 --limit_deg 0.2

With limits it also runs itself on deliberately wrong cameras, which must fail.
Exit code: 0 all cameras inside the limits, 1 some camera outside, 2 undecided (not enough data, error not
resolved, or a wrong camera not noticed), 3 no limits given.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from openarm_agent.verify.packing_cameras import (CAMERAS, SIZE, TABLE_Z, Camera, Episodes, RobotFK, card, card_camera, frames,
                                                  pose, project, se3, tray_corners)

STILL_FRAMES, STILL_RAD = 8, 1e-3  # arm joints move less than this per frame for this many frames
SEARCH_PX = 12  # how far from the drawn outline the rendered edge is looked for
STEP_PX = 4  # one edge sample every this many pixels
MIN_POINTS = 12  # per view
LINE_PX = 0.6
PARAMS = ("fx_px", "fy_px", "cx_px", "cy_px", "x_mm", "y_mm", "z_mm", "rx_deg", "ry_deg", "rz_deg")
INTRINSICS, POSITION, ROTATION, ALL = PARAMS[:4], PARAMS[4:7], PARAMS[7:], PARAMS
MIN_EPISODES = 10
EDGE_ERROR_PX = 0.2  # rendered edges sit up to this far off, differently for horizontal and vertical ones
TABLE_BAND_M = 0.006  # a pouch or the tray stands higher than this; the bare table stays inside it
VIEWS_PER_EPISODE = 6


def still(joints, i) -> bool:
    if i == 0:
        return True  # reset settles before recording starts
    return i >= STILL_FRAMES and np.abs(np.diff(joints[i - STILL_FRAMES:i + 1, :14], axis=0)).max() < STILL_RAD


def outline(corners, K, cam) -> np.ndarray | None:
    """Silhouette polygon of the tray [px]; None if part of it is behind the camera."""
    uv, z = project(corners, K, cam)
    if (z < 0.02).any():
        return None
    # Corner indices, not the returned points: those are float32, and the fit's derivatives would vanish in them.
    return uv[cv2.convexHull(uv.astype(np.float32), returnPoints=False)[:, 0]]


def orange(rgb) -> np.ndarray:
    """R - B: large on the tray, near zero on the grey table, the hand and the pouch."""
    rgb = rgb.astype(np.float32)
    return rgb[..., 0] - rgb[..., 2]


def edge_points(image, polygon, search=SEARCH_PX) -> np.ndarray:
    """Rendered tray edge near the drawn outline: rows of (u, v) [px], sub-pixel.

    Along each outline normal the edge is where R - B falls halfway from its level inside to its level outside.
    Samples covered by the hand, the pouch or the image border have no such step and are dropped.
    """
    offsets = np.arange(-search, search + 0.25, 0.5)
    centre, out = polygon.mean(0), []
    for a, b in zip(polygon, np.roll(polygon, -1, axis=0)):
        length = np.linalg.norm(b - a)
        if length < 6 * STEP_PX:
            continue
        along = (b - a) / length
        normal = np.array([along[1], -along[0]])
        if normal @ (a - centre) < 0:
            normal = -normal
        starts = a + along * np.arange(2.5 * STEP_PX, length - 2.5 * STEP_PX, STEP_PX)[:, None]
        points = starts[:, None] + normal * offsets[:, None]  # outward
        inside = ((points > 3) & (points < np.array(SIZE) - 3)).all((1, 2))
        points = points[inside]
        if not len(points):
            continue
        # Pixel i covers [i, i + 1): its centre is at i + 0.5 in the projection, at i in cv2.remap.
        uv = (points - 0.5).astype(np.float32)
        profile = cv2.remap(image, uv[..., 0], uv[..., 1], cv2.INTER_LINEAR)
        found = []
        for p, line in zip(points, profile):
            rise = line[:-1] - line[1:]
            k = int(rise.argmax())
            if not 4 <= k < len(line) - 5:
                continue
            high, low = np.median(line[max(0, k - 8):k - 2]), np.median(line[k + 4:k + 10])
            if high < 60 or low > 0.25 * high:
                continue
            half = (high + low) / 2
            below = np.flatnonzero((line[:-1] >= half) & (line[1:] < half))
            if len(below) != 1:  # several crossings: a finger or a shadow, not one clean edge
                continue
            j = below[0]
            t = (line[j] - half) / (line[j] - line[j + 1])
            found.append(p[j] + t * (p[j + 1] - p[j]))
        out.extend(straight(np.array(found).reshape(-1, 2)))
    return np.array(out).reshape(-1, 2)


def straight(points) -> np.ndarray:
    """The points of one tray edge that lie on one line; a thumb in front of the edge bends off it.

    Empty when no line holds at least 60 % of them: then it is not known which part is the tray.
    """
    if len(points) < 6:
        return points[:0]
    best = None
    for i in range(len(points)):
        for j in range(i + max(3, len(points) // 4), len(points)):
            d = points[j] - points[i]
            off = np.abs((points - points[i]) @ np.array([-d[1], d[0]])) / np.linalg.norm(d)
            keep = off < LINE_PX
            if best is None or keep.sum() > best.sum():
                best = keep
    return points[best] if best is not None and best.mean() >= 0.6 else points[:0]


def distance(points, polygon) -> np.ndarray:
    """Signed distance [px] of each point to the nearest outline edge (outside positive)."""
    a, b = polygon, np.roll(polygon, -1, axis=0)
    d = b - a
    rel = points[:, None] - a
    t = np.clip((rel * d).sum(-1) / (d * d).sum(-1), 0, 1)
    gap = rel - t[..., None] * d
    dist = np.linalg.norm(gap, axis=-1)
    k = dist.argmin(1)
    rows = np.arange(len(points))
    n = np.stack([d[:, 1], -d[:, 0]], 1)
    n *= np.sign((n * (a - polygon.mean(0))).sum(1))[:, None]
    return dist[rows, k] * np.sign((gap[rows, k] * n[k]).sum(-1))


def vertical_share(points, polygon) -> np.ndarray:
    """0 for points on an upright edge, 1 for points on a level edge (squared vertical part of the edge normal)."""
    a, d = polygon, np.roll(polygon, -1, axis=0) - polygon
    n = np.stack([d[:, 1], -d[:, 0]], 1) / np.linalg.norm(d, axis=1)[:, None]
    rel = points[:, None] - a
    t = np.clip((rel * d).sum(-1) / (d * d).sum(-1), 0, 1)
    return n[np.linalg.norm(rel - t[..., None] * d, axis=-1).argmin(1), 1] ** 2


def moved(K, in_parent, x) -> tuple[np.ndarray, np.ndarray]:
    """Configured camera corrected by x (PARAMS order); rotation about the camera's own axes."""
    K = K.copy()
    K[0, 0] += x[0]; K[1, 1] += x[1]; K[0, 2] += x[2]; K[1, 2] += x[3]
    delta = se3(Rotation.from_rotvec(np.radians(x[7:10])).as_matrix(), np.zeros(3))
    out = in_parent @ delta
    out[:3, 3] += x[4:7] / 1000
    return K, out


def table_pixels(depth, K, cam, n=300) -> np.ndarray:
    """(u, v, depth) of pixels on the bare table, spread over the image."""
    v, u = np.mgrid[2:SIZE[1]:7, 2:SIZE[0]:7]
    u, v = u.ravel(), v.ravel()
    z = depth[v, u].astype(float)
    ok = np.isfinite(z) & (z > 0.1) & (z < 2)
    rows = np.stack([u + 0.5, v + 0.5, z], 1)[ok]
    rows = rows[np.abs(table_height(rows, K, cam)) < TABLE_BAND_M]
    return rows[np.unique(np.linspace(0, len(rows) - 1, n).astype(int))] if len(rows) else rows


def table_height(rows, K, cam) -> np.ndarray:
    """Height above the table [m] of (u, v, depth) rows seen by a camera with K at cam."""
    u, v, z = rows.T
    local = np.stack([(u - K[0, 2]) / K[0, 0] * z, (v - K[1, 2]) / K[1, 1] * z, z], 1)
    return local @ cam[2, :3] + cam[2, 3] - TABLE_Z


def table_error(rows, K, cam) -> np.ndarray:
    """The same height as pixels at that distance, so that it weighs like the edges."""
    return table_height(rows, K, cam) * K[0, 0] / rows[:, 2]


def fit(views, K, in_parent, free=ALL) -> dict:
    """Correction of the ``free`` parameters that makes the drawn outlines meet the measured edges, over all views.

    views: (R - B image, tray corners, parent pose, episode, table pixels or None). Edges are searched again around the corrected outline,
    so an error larger than the first search window is still followed. One more unknown, ``edge_offset_px``, takes up
    a shift of every edge in or out of the tray: blur and video compression do that, and it would otherwise be read
    as a focal length error. ``sd`` (1 sigma) comes from the spread between episodes plus what
    EDGE_ERROR_PX between horizontal and vertical edges would do: a correction below about twice its sd is no finding.
    """
    index = [PARAMS.index(p) for p in free] + [len(PARAMS)]
    scale = np.array([1, 1, 1, 1, 1, 1, 1, .1, .1, .1, .1])[index]
    x = np.zeros(len(index))

    def full(x):
        out = np.zeros(len(PARAMS) + 1)
        out[index] = x
        return out

    def residual(x, data):
        x = full(x)
        K1, cam1 = moved(K, in_parent, x)
        out = []
        for (_, corners, parent, _, table), pts in data:
            polygon = outline(corners, K1, parent @ cam1)
            out.append(distance(pts, polygon) - x[-1] if polygon is not None else np.full(len(pts), 50.0))
            if table is not None:
                out.append(table_error(table, K1, parent @ cam1))
        return np.concatenate(out)

    def edges_only(r, data):
        keep = np.concatenate([np.r_[np.ones(len(pts), bool), np.zeros(0 if v[4] is None else len(v[4]), bool)]
                               for v, pts in data])
        return r[keep]

    first = None
    for _ in range(4):
        data = []
        for view in views:
            image, corners, parent = view[:3]
            K1, cam1 = moved(K, in_parent, full(x))
            polygon = outline(corners, K1, parent @ cam1)
            pts = edge_points(image, polygon) if polygon is not None else np.empty((0, 2))
            if len(pts) >= MIN_POINTS:
                data.append((view, pts))
        episodes = len({view[3] for view, _ in data})
        if episodes < MIN_EPISODES:
            return dict(views=len(data), episodes=episodes, points=sum(len(p) for _, p in data))
        if first is None:
            first = edges_only(residual(np.zeros(len(index)), data), data)
        sol = least_squares(residual, x, args=(data,), x_scale=scale, loss="soft_l1", f_scale=0.5)
        done = np.abs((sol.x - x) / scale).max() < 0.05
        x = sol.x
        if done:
            break
    r = residual(x, data)
    jac = least_squares(residual, x, args=(data,), x_scale=scale, max_nfev=1).jac
    weight = 1 / np.sqrt(1 + (r / 0.5) ** 2)
    inverse = np.linalg.pinv((jac * weight[:, None]).T @ jac)
    owner = np.concatenate([np.full(len(pts) + (0 if view[4] is None else len(view[4])), view[3])
                            for view, pts in data])
    spread = np.array([(jac * (weight * r)[:, None])[owner == e].sum(0) for e in np.unique(owner)])
    tilt = []
    for (_, corners, parent, _, table), pts in data:
        tilt.append(EDGE_ERROR_PX * vertical_share(pts, outline(corners, K, parent @ in_parent)))
        tilt.append(np.zeros(0 if table is None else len(table)))
    shift = inverse @ (jac.T @ (weight * np.concatenate(tilt)))
    sd = np.sqrt(np.diag(inverse @ (spread.T @ spread) @ inverse) + shift**2)

    def px(v):
        v = np.abs(v)
        return dict(median=float(np.median(v)), p95=float(np.percentile(v, 95)))

    return dict(views=len(data), episodes=episodes, points=len(r), configured_px=px(first), fitted_px=px(edges_only(r, data)),
                correction=dict(zip(free, map(float, x))), sd=dict(zip(free, map(float, sd))),
                edge_offset_px=float(x[-1]))


def size_of(fitted: dict, names) -> tuple[float, float]:
    """Largest intrinsic error or length of the vector, with its sd."""
    c, s = (np.array([fitted[k][n] for n in names]) for k in ("correction", "sd"))
    if names == INTRINSICS:
        k = int(np.abs(c).argmax())
        return float(abs(c[k])), float(s[k])
    return float(np.linalg.norm(c)), float(np.linalg.norm(s))


def wrist_views(episodes: Episodes, stems, fk: RobotFK, stream: str) -> list[tuple]:
    """Still frames of one wrist video that show the tray, with link7 from the recorded joints."""
    camera, out = card_camera(CAMERAS[stream]), []
    for stem in stems:
        trace = episodes.trace(stem)
        joints, good = trace["joint_pos"], []
        for i in range(len(joints)):
            if not still(joints, i):
                continue
            link = fk.links(joints[i], [camera.parent])[camera.parent]
            corners = tray_corners(trace["plate_pose"][i])
            polygon = outline(corners, camera.K, link @ camera.in_parent)
            if polygon is not None and ((polygon > 3) & (polygon < np.array(SIZE) - 3)).all(1).mean() > 0.3:
                good.append((i, corners, link))
        if not good:
            continue
        picks = np.unique(np.linspace(0, len(good) - 1, VIEWS_PER_EPISODE).astype(int))
        images = frames(episodes.video(episodes.meta(stem), stream), [good[k][0] for k in picks])
        out += [(orange(images[i]), corners, link, stem, None) for i, corners, link in (good[k] for k in picks) if i in images]
    return out


def head_views(episodes: Episodes, stems) -> tuple[list[tuple], list[dict]]:
    """First capture of each episode, and the error of the head pose that perception is given for it."""
    from openarm_agent.perception.pouch import table_plane_extrinsics

    camera, views, reported = card_camera(CAMERAS["head"]), [], []
    for stem in stems:
        paths = episodes.captures(stem)
        if not paths:
            continue
        with np.load(paths[0]) as z:
            cap = {k: z[k] for k in z.files}
        rig = pose(np.r_[cap["rig_root_pos_w"], cap["rig_root_quat_w"]])
        cam = rig @ camera.in_parent
        views.append((orange(cap["left_rgb"]), tray_corners(cap["gt_plate_pose"]) + cap["env_origin"], rig, stem,
                      table_pixels(cap["left_depth"], camera.K, cam)))
        pos, rot, _ = table_plane_extrinsics(cap)
        reported.append(dict(K=np.abs(cap["left_K"] - camera.K).max(),
                             given=gap(cam, pose(np.r_[cap["left_pos_w"], cap["left_quat_w_ros"]])),
                             refitted=gap(cam, pose(np.r_[pos, rot]))))
    return views, reported


def gap(a, b) -> tuple[float, float]:
    """Distance between two poses: mm, deg."""
    return (float(np.linalg.norm(a[:3, 3] - b[:3, 3]) * 1000),
            float(np.degrees(Rotation.from_matrix(a[:3, :3].T @ b[:3, :3]).magnitude())))


def reported_error(reported) -> dict:
    out = dict(captures=len(reported), K_px=float(max(r["K"] for r in reported)))
    for key in ("given", "refitted"):
        mm, deg = np.array([r[key] for r in reported]).T
        out[key] = dict(median_mm=float(np.median(mm)), max_mm=float(mm.max()),
                        median_deg=float(np.median(deg)), max_deg=float(deg.max()))
    return out


def check(views, camera: Camera) -> dict:
    """Intrinsics and extrinsics fitted in turn, the other block held at its configured value.

    Together they are not separable on these views: a longer focal length looks like a camera further away.
    """
    inner = fit(views, camera.K, camera.in_parent, INTRINSICS)
    outer = fit(views, camera.K, camera.in_parent, POSITION + ROTATION)
    out = dict(intrinsic_fit=inner, extrinsic_fit=outer)
    if "sd" in inner and "sd" in outer:
        out["intrinsics_px"], out["intrinsics_px_sd"] = size_of(inner, INTRINSICS)
        out["position_mm"], out["position_mm_sd"] = size_of(outer, POSITION)
        out["rotation_deg"], out["rotation_deg_sd"] = size_of(outer, ROTATION)
    return out


def wrong_cameras(camera: Camera) -> dict[str, Camera]:
    """Known configuration errors the check must notice; the quaternion one is the usual wxyz / xyzw mix-up."""
    def copy(K, in_parent):
        out = object.__new__(Camera)
        out.id, out.parent, out.K, out.in_parent = camera.id, camera.parent, K, in_parent
        return out

    row = json.loads(json.dumps(next(r for r in card()["cameras"] if r["id"] == camera.id)))
    q = row["extrinsic"]["v"]["quat_xyzw"]
    row["extrinsic"]["v"]["quat_xyzw"] = q[1:] + q[:1]
    zero = np.zeros(10)
    return {"focal length +5 px": copy(*moved(camera.K, camera.in_parent, zero + np.r_[5, 5, np.zeros(8)])),
            "position +4 mm": copy(*moved(camera.K, camera.in_parent, zero + np.r_[0, 0, 0, 0, 4, np.zeros(5)])),
            "rotation +0.5 deg": copy(*moved(camera.K, camera.in_parent, zero + np.r_[np.zeros(8), 0.5, 0])),
            "quaternion read as wxyz": Camera(row)}


def verdict(row: dict, limits: dict) -> str:
    """fail: some error is above its limit by more than 2 sd. unresolved: above, but the method cannot tell."""
    if any(k not in row for k in limits):
        return "no data"
    if all(row[k] <= v for k, v in limits.items()):
        return "pass"
    return "fail" if any(row[k] - 2 * row[k + "_sd"] > v for k, v in limits.items()) else "unresolved"


def overlay(view, camera: Camera) -> np.ndarray:
    image, corners, parent = view[:3]
    grey = cv2.cvtColor(np.clip(image, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    polygon = outline(corners, camera.K, parent @ camera.in_parent)
    if polygon is not None:
        cv2.polylines(grey, [np.round(polygon).astype(int)], True, (255, 140, 0), 1, cv2.LINE_AA)
        for p in edge_points(image, polygon):
            cv2.circle(grey, tuple(int(v) for v in np.round(p)), 2, (0, 255, 0), -1)
    return grey


def sheet(views, camera: Camera, n=6) -> np.ndarray:
    picks = [views[k] for k in np.unique(np.linspace(0, len(views) - 1, n).astype(int))]
    tiles = [overlay(v, camera) for v in picks]
    tiles += [np.zeros_like(tiles[0])] * (n - len(tiles))
    return np.vstack([np.hstack(tiles[:n // 2]), np.hstack(tiles[n // 2:])])


def markdown(result: dict) -> str:
    limits = result["limits"]
    lines = ["## 相機一致性", "", f"資料：{result['source']}，{result['episodes']} 個成功回合。"
             "以托盤（125 × 125 × 20 mm）為校正物，比較設定值畫出的外框與影像中的邊緣。", "",
             "| 相機 | 內參差 (px) | 位置差 (mm) | 旋轉差 (°) | 外框與影像差，中位數 / p95 (px) | 畫面數 | 結果 |",
             "|---|---|---|---|---|---|---|"]
    zh = {"pass": "通過", "fail": "失敗", "no data": "資料不足", "unresolved": "無法分辨", None: "未給門檻"}
    for stream, row in result["cameras"].items():
        if "intrinsics_px" not in row:
            lines.append(f"| `{row['id']}` | – | – | – | – | {row['intrinsic_fit']['views']} | 資料不足 |")
            continue
        def cell(k, digits):
            sd = row.get(k + "_sd")
            return f"{row[k]:.{digits}f}" + (f" ± {sd:.{digits}f}" if sd is not None else "")
        px = row["intrinsic_fit"]["configured_px"]
        lines.append(f"| `{row['id']}` | {cell('intrinsics_px', 2)} | {cell('position_mm', 2)} | "
                     f"{cell('rotation_deg', 3)} | {px['median']:.2f} / {px['p95']:.2f} | "
                     f"{row['intrinsic_fit']['views']} | {zh[row['verdict']]} |")
    head = result["cameras"]["head"].get("reported_pose")
    if head:
        given, refit = head["given"], head["refitted"]
        lines += ["", f"頭部相機的內參與模擬器記錄值相差 {head['K_px']:.4f} px。", "",
                  "模擬器回報的頭部相機位姿落後一次重置，不是影像當時的位姿；感知程式以它為起點，再用桌面修正。"
                  f"與實際位姿的差（{head['captures']} 張，不列入上表判定）：", "",
                  "| | 位置中位數 / 最大 (mm) | 旋轉中位數 / 最大 (°) |", "|---|---|---|",
                  f"| 回報值 | {given['median_mm']:.1f} / {given['max_mm']:.1f} | {given['median_deg']:.2f} / {given['max_deg']:.2f} |",
                  f"| 桌面修正後 | {refit['median_mm']:.1f} / {refit['max_mm']:.1f} | {refit['median_deg']:.2f} / {refit['max_deg']:.2f} |"]
    if limits:
        lines += ["", "門檻：" + "、".join(f"{n} ≤ {limits[k]:g} {u}" for k, n, u in (
            ("intrinsics_px", "內參", "px"), ("position_mm", "位置", "mm"), ("rotation_deg", "旋轉", "°")))]
    if result.get("self_test"):
        lines += ["", "故意設錯時是否抓得到（右腕相機）：", "", "| 設錯的內容 | 內參差 | 位置差 | 旋轉差 | 結果 |",
                  "|---|---|---|---|---|"]
        for name, row in result["self_test"].items():
            values = [f"{row[k]:.2f}" if k in row else "–" for k in ("intrinsics_px", "position_mm", "rotation_deg")]
            lines.append(f"| {name} | " + " | ".join(values) + f" | {'抓到' if row['caught'] else '沒抓到'} |")
    lines += ["", "限制：內參與外參分開擬合（另一組固定在設定值），在這些畫面上兩者無法同時分辨。"
              "± 為 1 個標準差，含回合間差異與渲染邊緣 0.2 px 的系統誤差；"
              "超過門檻但在 2 個標準差之內，記為「無法分辨」。只適用於模擬相機，實機要重新校正。", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True, help="folder for camera_consistency.json / .md / overlays")
    ap.add_argument("--collect", type=Path, help="collection folder (default: the M4 collection)")
    ap.add_argument("--task_index", type=int, default=0)
    ap.add_argument("--episodes", type=int, default=60, help="successful episodes to use, spread over the collection")
    ap.add_argument("--limit_px", type=float)
    ap.add_argument("--limit_mm", type=float)
    ap.add_argument("--limit_deg", type=float)
    a = ap.parse_args(argv)
    given = (a.limit_px, a.limit_mm, a.limit_deg)
    if any(v is not None for v in given) and None in given:
        ap.error("--limit_px, --limit_mm and --limit_deg go together")
    limits = dict(zip(("intrinsics_px", "position_mm", "rotation_deg"), given)) if None not in given else {}

    episodes = Episodes(a.collect, a.task_index)
    stems = episodes.successes(a.episodes)
    a.out.mkdir(parents=True, exist_ok=True)
    result = dict(source=str(episodes.root), task_index=a.task_index, episodes=len(stems), limits=limits, cameras={})
    fk, views = RobotFK(), {}
    views["head"], reported = head_views(episodes, stems)
    for stream in ("wrist_R", "wrist_L"):
        views[stream] = wrist_views(episodes, stems, fk, stream)
    for stream, data in views.items():
        camera = card_camera(CAMERAS[stream])
        row = dict(id=camera.id, **check(data, camera))
        if stream == "head" and reported:
            row["reported_pose"] = reported_error(reported)
        row["verdict"] = verdict(row, limits) if limits else None
        result["cameras"][stream] = row
        if data:
            cv2.imwrite(str(a.out / f"camera_{stream}.png"), sheet(data, camera))
    if limits:
        result["self_test"] = {}
        for name, camera in wrong_cameras(card_camera(CAMERAS["wrist_R"])).items():
            row = check(views["wrist_R"], camera)
            result["self_test"][name] = dict({k: row[k] for k in limits if k in row},
                                             caught=verdict(row, limits) in ("fail", "no data"))
    (a.out / "camera_consistency.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    text = markdown(result)
    (a.out / "camera_consistency.md").write_text(text)
    print(text)
    if not limits:
        return 3
    verdicts = {row["verdict"] for row in result["cameras"].values()}
    if verdicts & {"no data", "unresolved"} or not all(r["caught"] for r in result["self_test"].values()):
        return 2
    return 1 if "fail" in verdicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
