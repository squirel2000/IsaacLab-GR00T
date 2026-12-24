"""S1 visibility: pixels on target and occlusion per phase and camera, from the recorded Packing episodes (CPU).

For sampled frames of each phase, rays are cast from the configured cameras at the tray and the pouch, and then at
the robot's own visual meshes placed with the recorded joints:

- pixels: how many image pixels show the target;
- occlusion: share of the target's in-frame pixels that the robot (or the other object) covers;
- out of frame: share of the target outside the image.

Which target a phase needs on which camera is read from the task card (phases[].required_obs, "<channel>.<target>_pose").
An entry may narrow this with visibility: {when: phase_start | whole_phase, view: full | partial, any_of: [channels]}.
phase_start looks at the first frame of the phase only; partial drops the occlusion limit and keeps the pixel limit;
any_of accepts a frame if one of the cameras meets the limits. Without it: whole phase, full view, own camera.
Phase boundaries are the ones Skill Studio draws from the signals in S0.

The trace holds the pouch's centre and yaw but not its folds. While it is held it is modelled as folded along its
long axis to HELD_WIDTH_M, the width that matches the pouch pixels in the recorded depth images. The other two pouches
on the table are not recorded and are left out. The report shows two checks of the model on the recorded images: tray
against orange pixels (all cameras), held pouch against depth (head camera).

    python -m openarm_agent.verify.packing_visibility --out <dir> --min_px 400 --max_occlusion 0.3

Exit code: 0 every needed target visible, 1 some not, 2 the model disagrees with the images, 3 no limits given.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
import json
from multiprocessing import get_context
from pathlib import Path
import sys

import cv2
import numpy as np
import trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector
import yaml

from openarm_agent.verify.export_meshes import meshes
from openarm_agent.verify.packing_cameras import (CAMERAS, SIZE, TABLE_Z, TRAY_HEIGHT, TRAY_SIZE, TRAY_WALL, Episodes,
                                                  RobotFK, card_camera, frames, pose, project, tray_corners, tray_mask)
from openarm_agent.workspace import ws_path

PHASES = {"reach": (0, 2), "pinch": (2, 4), "carry": (4, 7), "release": (7, 8), "retreat": (8, 10)}  # signal events
CLOSED, OPENED = 3, 8  # events between which the fingers hold the pouch
PHASE_ZH = dict(reach="靠近", pinch="捏取", carry="搬運", release="放下", retreat="退回")
CHANNELS = {"head_cam": "head", "wrist_R": "wrist_R", "wrist_L": "wrist_L"}
TARGETS = {"pouch": "包裝袋", "tray": "托盤"}
POUCH_HALF_WIDTH = 0.027
HELD_WIDTH_M = 0.020
WHEN = {"whole_phase": "整個階段", "phase_start": "階段開始時"}
VIEW = {"full": "完整", "partial": "部分"}
PAD_PX = 640  # how far beyond the image the target is still counted, for "out of frame"
MODEL_LIMIT = 0.15  # median tray pixel error above which the numbers are not to be used


def scene(vertices, faces):
    return RayMeshIntersector(trimesh.Trimesh(vertices, faces, process=False), scale_to_box=False)._scene


def folded(vertices, width) -> np.ndarray:
    """The flat pouch folded into a V along its long (y) axis until it is ``width`` wide, centre unchanged."""
    c = min(1.0, width / (2 * POUCH_HALF_WIDTH))
    s = np.sqrt(1 - c * c)
    v = np.asarray(vertices, float)
    x, z = v[:, 0], v[:, 2]
    return np.stack([x * c, v[:, 1], z * c + (np.abs(x) - POUCH_HALF_WIDTH / 2) * s], 1)


def tray_mesh() -> tuple[np.ndarray, np.ndarray]:
    """Open box in the frame of plate_pose (centre of the floor slab)."""
    h, t, z = TRAY_SIZE, TRAY_WALL, TRAY_HEIGHT
    parts = [((0, 0, 0), (h, h, t))]
    for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        parts.append((((h - t) / 2 * sx, (h - t) / 2 * sy, (z - t) / 2),
                      (t if sx else h, t if sy else h, z)))
    boxes = [trimesh.creation.box(size, trimesh.transformations.translation_matrix(c)) for c, size in parts]
    mesh = trimesh.util.concatenate(boxes)
    return mesh.vertices, mesh.faces


@lru_cache(maxsize=1)
def world() -> dict:
    """Ray-casting scenes, one per link and target, built once per process."""
    local = ws_path("isaaclab") / "local_models"
    parts = meshes(local / "openarm_linkerhand/openarm_linkerhand_o6.usd", local / "soft_objects/M.2_Q-Latch.usd",
                   ws_path("openarm_agentbot") / "var/cache/packing_visual_meshes.npz")
    v, f = parts.pop("pouch")
    return dict(links={k: scene(*m) for k, m in parts.items()}, spheres={k: bound(m[0]) for k, m in parts.items()},
                flat=scene(v, f), held=scene(folded(v, HELD_WIDTH_M), f), tray=scene(*tray_mesh()), fk=RobotFK())


def bound(v) -> tuple[np.ndarray, float]:
    c = (v.min(0) + v.max(0)) / 2
    return c, float(np.linalg.norm(v - c, axis=1).max())


def cast(target, origin, rays, placed) -> np.ndarray:
    """Depth along the optical axis at which each ray meets the mesh placed at ``placed``; inf where it misses."""
    o = np.broadcast_to(((origin - placed[:3, 3]) @ placed[:3, :3]).astype(np.float32), rays.shape).copy()
    t = target.run(o, (rays @ placed[:3, :3]).astype(np.float32), query="DISTANCE")
    return np.where(t > 1e3, np.inf, t)


def pixel_rays(u, v, K, cam) -> np.ndarray:
    """World directions through pixel centres, scaled so that the ray parameter is the depth."""
    d = np.stack([(u + 0.5 - K[0, 2]) / K[0, 0], (v + 0.5 - K[1, 2]) / K[1, 1], np.ones(len(u))], 1)
    return d @ cam[:3, :3].T


def nearest(scenes, spheres, placed, origin, rays) -> np.ndarray:
    """Nearest hit over the robot's links; links whose bounding sphere no ray meets are skipped."""
    best = np.full(len(rays), np.inf)
    unit = rays / np.linalg.norm(rays, axis=1)[:, None]
    for name, target in scenes.items():
        c, r = spheres[name]
        c = placed[name][:3, :3] @ c + placed[name][:3, 3] - origin
        near = np.linalg.norm(c - (unit @ c).clip(0)[:, None] * unit, axis=1) < r
        if near.any():
            best[near] = np.minimum(best[near], cast(target, origin, rays[near], placed[name]))
    return best


def bbox(points, K, cam, margin=6):
    """Pixel box around projected points, up to PAD_PX outside the image; None if they are behind the camera."""
    uv, z = project(points, K, cam)
    if (z < 0.02).all():
        return None
    if (z < 0.02).any():  # partly behind: take everything
        return -PAD_PX, -PAD_PX, SIZE[0] + PAD_PX, SIZE[1] + PAD_PX
    lo = np.maximum(uv.min(0) - margin, -PAD_PX).astype(int)
    hi = np.minimum(uv.max(0) + margin, np.array(SIZE) + PAD_PX).astype(int)
    return (*lo, *hi) if (hi > lo).all() else None


def look(K, cam, joints, pouch, tray, held) -> dict:
    """target -> pixels in frame if nothing were in the way, pixels visible, share out of frame, masks."""
    w = world()
    placed = w["fk"].links(joints)
    targets = {"pouch": (w["held" if held else "flat"], pose(pouch)), "tray": (w["tray"], pose(tray))}
    out = {}
    for name, (target, at) in targets.items():
        mask = np.zeros(SIZE[::-1], bool)
        r = np.array([POUCH_HALF_WIDTH, 0.0445, 0.03]) if name == "pouch" else np.array([TRAY_SIZE / 2] * 2 + [0.02])
        signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
        box = bbox(signs * r @ at[:3, :3].T + at[:3, 3], K, cam)
        row = dict(in_frame=0, visible=0, out_of_frame=1.0, mask=mask, whole=mask.copy())
        out[name] = row
        if box is None:
            continue
        step = 1 + int((box[2] - box[0]) * (box[3] - box[1]) > 250_000)
        v, u = (a.ravel() for a in np.mgrid[box[1]:box[3]:step, box[0]:box[2]:step])
        rays = pixel_rays(u, v, K, cam)
        depth = cast(target, cam[:3, 3], rays, at)
        hit = np.isfinite(depth) & (depth > 0.01)
        inside = hit & (u >= 0) & (u < SIZE[0]) & (v >= 0) & (v < SIZE[1])
        if not hit.any():
            continue
        row.update(in_frame=int(inside.sum()) * step**2, out_of_frame=float(1 - inside.sum() / hit.sum()))
        if not inside.any():
            continue
        rays, depth, u, v = rays[inside], depth[inside], u[inside], v[inside]
        block = nearest(w["links"], w["spheres"], placed, cam[:3, 3], rays)
        other, other_at = targets["tray" if name == "pouch" else "pouch"]
        block = np.minimum(block, cast(other, cam[:3, 3], rays, other_at))
        seen = depth <= block + 5e-4
        row["visible"] = int(seen.sum()) * step**2
        mask[v[seen], u[seen]] = True
        row["whole"][v, u] = True
        if step > 1:
            for m in (mask, row["whole"]):
                m[:] = cv2.dilate(m.astype(np.uint8), np.ones((step, step), np.uint8)) > 0
    return out


def cuts_of(trace, meta) -> list:
    studio = str(ws_path("skill_studio"))
    if studio not in sys.path:
        sys.path.insert(0, studio)
    from studio.adapters.packing_annotation import measure

    return measure(trace, meta)[1]


def cameras_at(joints, rig) -> dict:
    """stream -> (K, camera pose) for one frame."""
    cards = {s: card_camera(cid) for s, cid in CAMERAS.items()}
    links = world()["fk"].links(joints, [c.parent for s, c in cards.items() if s != "head"])
    return {s: (c.K, (rig if s == "head" else links[c.parent]) @ c.in_parent) for s, c in cards.items()}


def episode_rows(job) -> dict:
    """All measurements of one episode."""
    collect, task_index, stem, per_phase = job
    episodes = Episodes(collect, task_index)
    trace, meta = episodes.trace(stem), episodes.meta(stem)
    cuts = cuts_of(trace, meta)
    captures = episodes.captures(stem)
    if any(cuts[k] is None for pair in PHASES.values() for k in pair) or cuts[CLOSED] is None or not captures:
        return dict(stem=stem, skipped="phase boundary or head capture missing")
    with np.load(captures[0]) as z:
        rig = pose(np.r_[z["rig_root_pos_w"], z["rig_root_quat_w"]])
    rows, picked = [], []
    for phase, (a, b) in PHASES.items():
        for i in np.unique(np.linspace(cuts[a], max(cuts[a], cuts[b] - 1), per_phase).astype(int)):
            picked.append((phase, int(i), i == cuts[a]))
    images = {s: frames(episodes.video(meta, s), [i for _, i, _ in picked]) for s in CAMERAS}
    joints = trace["joint_pos"]
    for phase, i, first in picked:
        seen_at = {}
        for stream, (K, cam) in cameras_at(joints[i], rig).items():
            seen = look(K, cam, joints[i], trace["pouch_pose"][i], trace["plate_pose"][i], cuts[CLOSED] <= i < cuts[OPENED])
            for target, r in seen.items():
                seen_at[stream, target] = dict(phase=phase, frame=i, first=bool(first), stream=stream, target=target, visible=r["visible"],
                                               in_frame=r["in_frame"], out_of_frame=r["out_of_frame"])
            if i in images[stream]:
                around = cv2.dilate(seen["tray"]["whole"].astype(np.uint8), np.ones((17, 17), np.uint8)) > 0
                orange = tray_mask(images[stream][i])
                if (orange & ~around).mean() < 0.02:  # otherwise the random background is orange too
                    seen_at[stream, "tray"]["orange"] = int((orange & around).sum())
                seen_at[stream, "tray"]["still"] = bool(
                    i >= 8 and np.abs(np.diff(joints[i - 8:i + 1, :14], axis=0)).max() < 2e-3)
        rows += seen_at.values()
    return dict(stem=stem, rows=rows, held=held_pixels(captures, trace, rig))


def held_pixels(captures, trace, rig) -> list[tuple[int, int]]:
    """(modelled, measured) visible pixels of the held pouch in the head captures; measured from the depth image."""
    w, camera, out = world(), card_camera(CAMERAS["head"]), []
    cam = rig @ camera.in_parent
    v, u = (a.ravel() for a in np.mgrid[0:SIZE[1], 0:SIZE[0]])
    rays = pixel_rays(u, v, camera.K, cam)
    for path in captures:
        if "carry" not in path.name:
            continue
        with np.load(path) as z:
            depth, at, eef = z["left_depth"].ravel().astype(float), z["gt_pouch_pose"], z["right_eef_pos"]
        i = int(np.argmin(np.linalg.norm(trace["pouch_pose"][:, :3] - at[:3], axis=1)
                          + np.linalg.norm(trace["right_eef_pos"] - eef, axis=1)))
        points = cam[:3, 3] + rays * depth[:, None]
        near = (np.linalg.norm(points - at[:3], axis=1) < 0.06) & (points[:, 2] > TABLE_Z + TRAY_HEIGHT + 0.005)
        if not near.any():
            continue
        placed = w["fk"].links(trace["joint_pos"][i])
        robot = nearest(w["links"], w["spheres"], placed, cam[:3, 3], rays[near])
        measured = int((depth[near] < robot - 0.004).sum())
        seen = look(camera.K, cam, trace["joint_pos"][i], at, trace["plate_pose"][i], True)
        out.append((seen["pouch"]["visible"], measured))
    return out


def needs(task_card: dict) -> list[dict]:
    """What the task card asks for: phase, target, streams (any of them is enough), when, view."""
    out = []
    for i, phase in enumerate(task_card["phases"]):
        for j, obs in enumerate(phase.get("required_obs", [])):
            channel, _, signal = str(obs.get("signal", "")).partition(".")
            target = signal.removesuffix("_pose")
            if channel not in CHANNELS or target not in TARGETS:
                continue
            rule = obs.get("visibility") or {}
            row = dict(phase=phase["id"], target=target, when=rule.get("when", "whole_phase"), view=rule.get("view", "full"))
            channels = rule.get("any_of", [channel])
            field = f"phases[{i}].required_obs[{j}].visibility"
            if row["when"] not in WHEN or row["view"] not in VIEW:
                raise ValueError(f"{field}: when must be one of {list(WHEN)}, view one of {list(VIEW)}")
            if not isinstance(channels, list) or not channels or set(channels) - set(CHANNELS):
                raise ValueError(f"{field}.any_of: expected a list from {list(CHANNELS)}")
            out.append(dict(row, streams=[CHANNELS[c] for c in channels]))
    return out


def meets(row, limits, view="full") -> bool:
    hidden = 1 - row["visible"] / row["in_frame"] if row["in_frame"] else 1.0
    return row["visible"] >= limits["min_px"] and (view == "partial" or hidden <= limits["max_occlusion"])


def requirements(rows, needed, limits) -> list[dict]:
    """Share of frames that meet each requirement of the task card, together and per camera."""
    out = []
    for need in needed:
        shots = {}
        for r in rows:
            if (r["phase"], r["target"]) == (need["phase"], need["target"]) and r["stream"] in need["streams"] and (
                    r["first"] or need["when"] == "whole_phase"):
                shots.setdefault((r["episode"], r["frame"]), {})[r["stream"]] = meets(r, limits, need["view"])
        ok = np.array([[shot[s] for s in need["streams"]] for shot in shots.values()]).reshape(-1, len(need["streams"]))
        share = float(ok.any(1).mean()) if len(ok) else 0.0
        out.append(dict(need, frames=len(ok), ok_share=share, by_stream=dict(zip(need["streams"], ok.mean(0).tolist() if len(ok) else [])),
                        **{"pass": bool(len(ok) and share >= limits["min_share"])}))
    return out


def summarise(rows, limits) -> list[dict]:
    """Every phase, target and camera, needed or not."""
    table = []
    for phase in PHASES:
        for target in TARGETS:
            for stream in CAMERAS:
                group = [r for r in rows if (r["phase"], r["target"], r["stream"]) == (phase, target, stream)]
                if not group:
                    continue
                px = np.array([r["visible"] for r in group])
                hidden = np.array([1 - r["visible"] / r["in_frame"] if r["in_frame"] else 1.0 for r in group])
                row = dict(phase=phase, target=target, stream=stream, frames=len(group),
                           px_median=float(np.median(px)),
                           px_p10=float(np.percentile(px, 10)), occlusion_median=float(np.median(hidden)),
                           occlusion_p90=float(np.percentile(hidden, 90)),
                           out_of_frame_median=float(np.median([r["out_of_frame"] for r in group])))
                if limits:
                    ok = np.array([meets(r, limits) for r in group])
                    row["ok_share"] = float(ok.mean())
                    row["ok_share_first"] = float(ok[[r["first"] for r in group]].mean())
                table.append(row)
    return table


def model_check(rows, held) -> dict:
    """The two comparisons with recorded images."""
    out = {}
    for stream in CAMERAS:
        pairs = np.array([(r["visible"], r["orange"]) for r in rows
                          if r["stream"] == stream and r.get("still") and "orange" in r and max(r["visible"], r["orange"]) > 400])
        if len(pairs):
            error = np.abs(pairs[:, 0] - pairs[:, 1]) / pairs.max(1)
            out[f"tray_{stream}"] = dict(frames=len(pairs), median_error=float(np.median(error)),
                                         p90_error=float(np.percentile(error, 90)))
    if held:
        pairs = np.array(held, float)
        pairs = pairs[pairs.max(1) > 50]
        ratio = np.maximum(pairs[:, 0], 1) / np.maximum(pairs[:, 1], 1)
        out["held_pouch_head"] = dict(frames=len(pairs), ratio_median=float(np.median(ratio)), ratio_p10=float(
            np.percentile(ratio, 10)), ratio_p90=float(np.percentile(ratio, 90)), measured_px_median=float(np.median(pairs[:, 1])))
    return out


def markdown(result) -> str:
    limits = result["limits"]
    lines = ["## 可見性", "", f"資料：{result['source']}，{result['episodes']} 個成功回合，每階段取 {result['per_phase']} 個畫面。"
             f"需求讀自 `{result['task_card']}` 的 `required_obs`。", ""]
    if limits:
        lines += [f"門檻：目標 ≥ {limits['min_px']:g} px、遮擋 ≤ {limits['max_occlusion']:.0%}，"
                  f"且至少 {limits['min_share']:.0%} 的畫面同時符合。「部分」只看像素，不看遮擋；列出多支相機時，任一支符合即可。", ""]
    lines += ["| 階段 | 目標 | 何時 | 可見程度 | 相機 | 合格畫面 | 結果 |", "|---|---|---|---|---|---|---|"]
    for r in result["requirements"]:
        cameras = " 或 ".join(f"`{s}`" + (f"（單獨 {r['by_stream'][s]:.0%}）" if len(r["streams"]) > 1 and "by_stream" in r else "")
                             for s in r["streams"])
        verdict = "–" if "pass" not in r else "通過" if r["pass"] else "失敗"
        share = f"{r['ok_share']:.0%}" if "ok_share" in r else "–"
        lines.append(f"| {PHASE_ZH[r['phase']]} | {TARGETS[r['target']]} | {WHEN[r['when']]} | {VIEW[r['view']]} | {cameras} | {share} | {verdict} |")
    lines += ["", "各階段、各相機的量測（合格畫面以「完整」計算）：", "",
              "| 階段 | 目標 | 相機 | 像素 中位數 / 最差一成 | 遮擋 中位數 / 最差一成 | 在畫面外 | 合格畫面 | 階段開始時合格 |",
              "|---|---|---|---|---|---|---|---|"]
    for r in result["table"]:
        share = f"{r['ok_share']:.0%} | {r['ok_share_first']:.0%}" if "ok_share" in r else "– | –"
        lines.append(f"| {PHASE_ZH[r['phase']]} | {TARGETS[r['target']]} | `{r['stream']}` | "
                     f"{r['px_median']:.0f} / {r['px_p10']:.0f} | {r['occlusion_median']:.0%} / {r['occlusion_p90']:.0%} | "
                     f"{r['out_of_frame_median']:.0%} | {share} |")
    lines += ["", "模型與實際影像的比對：", "", "| 比對 | 畫面數 | 結果 |", "|---|---|---|"]
    for key, r in result["model_check"].items():
        if key.startswith("tray_"):
            lines.append(f"| 托盤像素，`{key[5:]}` | {r['frames']} | 誤差中位數 {r['median_error']:.1%}，最差一成 {r['p90_error']:.1%} |")
        else:
            lines.append(f"| 夾持中的包裝袋，頭部深度影像 | {r['frames']} | 計算 / 實測 = {r['ratio_median']:.2f}"
                         f"（一成到九成 {r['ratio_p10']:.2f}–{r['ratio_p90']:.2f}），實測中位數 {r['measured_px_median']:.0f} px |")
    lines += ["", "限制：夾持中的包裝袋以固定 20 mm 寬的摺疊形狀代表，單一畫面的像素誤差較大；"
              "腕部相機沒有深度紀錄，夾持時的包裝袋像素沒有實測可比對。桌上另外兩個包裝袋的位置沒有紀錄，未計入遮擋。"
              "這裡量的是「看不看得到」，不是辨識是否成功。", ""]
    return "\n".join(lines)


def overlay_sheet(collect, task_index, stem) -> np.ndarray:
    """Middle frame of every phase, one row per camera: pouch blue, tray green over the recorded image."""
    episodes = Episodes(collect, task_index)
    trace, meta = episodes.trace(stem), episodes.meta(stem)
    cuts = cuts_of(trace, meta)
    with np.load(episodes.captures(stem)[0]) as z:
        rig = pose(np.r_[z["rig_root_pos_w"], z["rig_root_quat_w"]])
    picks = [(cuts[a] + cuts[b]) // 2 for a, b in PHASES.values()]
    lines = []
    for stream in CAMERAS:
        images, tiles = frames(episodes.video(meta, stream), picks), []
        for i in picks:
            K, cam = cameras_at(trace["joint_pos"][i], rig)[stream]
            seen = look(K, cam, trace["joint_pos"][i], trace["pouch_pose"][i], trace["plate_pose"][i],
                        cuts[CLOSED] <= i < cuts[OPENED])
            image = cv2.cvtColor(images[i], cv2.COLOR_RGB2BGR)
            for target, colour in (("tray", (0, 200, 0)), ("pouch", (255, 80, 0))):
                contours, _ = cv2.findContours(seen[target]["mask"].astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
                cv2.drawContours(image, contours, -1, colour, 2)
            tiles.append(image)
        lines.append(np.hstack(tiles))
    sheet = np.vstack(lines)
    return cv2.resize(sheet, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True, help="folder for visibility.json / .md / overlay")
    ap.add_argument("--collect", type=Path, help="collection folder (default: the M4 collection)")
    ap.add_argument("--task_card", type=Path, help="default: the packing_m2_pouch example")
    ap.add_argument("--episodes", type=int, default=60)
    ap.add_argument("--per_phase", type=int, default=6)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--min_px", type=float)
    ap.add_argument("--max_occlusion", type=float, help="0..1")
    ap.add_argument("--min_share", type=float, default=0.9, help="share of frames that must meet both limits")
    a = ap.parse_args(argv)
    if (a.min_px is None) != (a.max_occlusion is None):
        ap.error("--min_px and --max_occlusion go together")
    if a.max_occlusion is not None and not 0 <= a.max_occlusion <= 1:
        ap.error("--max_occlusion: expected 0..1, e.g. 0.3 for 30 %")
    limits = {} if a.min_px is None else dict(min_px=a.min_px, max_occlusion=a.max_occlusion, min_share=a.min_share)
    card_path = a.task_card or ws_path("skillkit") / "examples/packing_m2_pouch/task_card.yaml"
    try:
        needed = needs(yaml.safe_load(card_path.read_text()))
    except ValueError as error:
        ap.error(f"{card_path} > {error}")
    if not needed:
        ap.error(f"{card_path} > phases[].required_obs: no '<camera>.<pouch|tray>_pose' entry")

    episodes = Episodes(a.collect, 0)  # the pouch mesh and the held width are the Q-Latch's
    stems = episodes.successes(a.episodes)
    world()  # export the meshes once, before the workers start
    with get_context("spawn").Pool(a.jobs) as pool:
        done = pool.map(episode_rows, [(a.collect, 0, s, a.per_phase) for s in stems], chunksize=1)
    skipped = {d["stem"]: d["skipped"] for d in done if "skipped" in d}
    done = [d for d in done if "rows" in d]
    if not done:
        raise SystemExit(f"{episodes.root}: no usable episode ({skipped})")
    rows = [dict(r, episode=d["stem"]) for d in done for r in d["rows"]]
    result = dict(source=str(episodes.root), task_card=str(card_path), episodes=len(done), skipped=skipped,
                  per_phase=a.per_phase, limits=limits, requirements=requirements(rows, needed, limits) if limits else needed,
                  table=summarise(rows, limits),
                  model_check=model_check(rows, [p for d in done for p in d["held"]]))
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "visibility.json").write_text(json.dumps(dict(result, rows=rows), ensure_ascii=False))
    text = markdown(result)
    (a.out / "visibility.md").write_text(text)
    cv2.imwrite(str(a.out / "visibility.png"), overlay_sheet(a.collect, 0, done[0]["stem"]))
    print(text)
    if any(r["median_error"] > MODEL_LIMIT for k, r in result["model_check"].items() if k.startswith("tray_")):
        return 2
    if not limits:
        return 3
    return 0 if all(r["pass"] for r in result["requirements"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
