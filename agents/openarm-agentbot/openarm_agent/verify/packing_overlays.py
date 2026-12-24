"""Outlines of the hand, the pouch and the tray for the images Skill Studio shows (S0, S1, S2, S6, S7).

Tray, hand and a lying pouch are drawn from the recorded poses with the geometry of packing_visibility. The trace does
not hold the folds of a held pouch, so its outline comes from SAM3, prompted with points on the modelled pouch. A mask
whose area is far from the model's is dropped rather than drawn. The other two pouch types have no mesh here; their
simulator position is marked with corners instead.

    python -m openarm_agent.verify.packing_overlays --out <dir>            # needs about 5 GB of GPU memory
    python -m openarm_agent.verify.packing_overlays --out <dir> --no_sam   # CPU only, no outline for a held pouch

Writes overlays.json (read by Studio) and overlays.png (a contact sheet to check by eye).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent.verify import packing_visibility as vis
from openarm_agent.verify.packing_cameras import CAMERAS, SIZE, TRAY_SIZE, Episodes, card_camera, frames, pose, project
from openarm_agent.workspace import ws_path

ROOT = ws_path("openarm_agentbot").parents[1]
FPS = 30
TASK = "openarm-o6-pack-m2-pouch"
STAGES = ("S2", "S6", "S7")  # their recorded captures; S0 and S1 pick frames from the videos
POUCH_LENGTH = 0.089
PERCEPTION = "perception.pouch_sam3"  # the registry slot whose poses S2 compares
AREA_RATIO = (0.35, 2.8)  # SAM3 mask area / modelled area; outside it the mask is another object
AWAY = [5, 0, 0, 0, 0, 0, 1]  # pose of a pouch without a mesh: it must not cover the tray in the model
JOINTS_AT_M = 0.01  # how far the trace step matched to a capture may be from it
LAYERS = {
    "hand": dict(label=dict(en="Right hand", zh="右手"), tone="overlay3", colour=(214, 107, 226)),
    "pouch": dict(label=dict(en="Pouch", zh="包裝袋"), tone="overlay1", colour=(255, 166, 88)),
    "tray": dict(label=dict(en="Tray", zh="托盤"), tone="overlay2", colour=(140, 207, 60)),
    "perceived": dict(label=dict(en="Perceived", zh="感知位置"), tone="overlay4", colour=(107, 98, 242)),
}


def rings(mask, tolerance=1.2, least=60) -> list:
    """Outer outlines of a mask as short polygons."""
    found, _ = cv2.findContours(np.asarray(mask, np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = [cv2.approxPolyDP(c, tolerance, True)[:, 0] for c in found if cv2.contourArea(c) > least]
    return [[[int(x), int(y)] for x, y in c] for c in out if len(c) > 2]


def inside(mask) -> tuple[list, float]:
    """The point of a mask farthest from its edge, and that distance."""
    distance = cv2.distanceTransform(np.pad(np.asarray(mask, np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    y, x = np.unravel_index(distance.argmax(), distance.shape)
    return [int(x), int(y)], float(distance[y, x])


def prompt_points(mask, n=3) -> list:
    """n points well inside a mask, apart from each other; repeated if the mask is too small for n."""
    rest, out = np.array(mask, np.uint8), []
    while len(out) < n:
        at, depth = inside(rest)
        if depth < (8 if out else 1):
            break
        out.append(at)
        cv2.circle(rest, at, int(max(depth, 20) * 1.4), 0, -1)
    return (out * n)[:n]


def hand_mask(K, cam, joints) -> np.ndarray:
    """Pixels where the right hand is the nearest part of the robot."""
    w = vis.world()
    v, u = (a.ravel() for a in np.mgrid[0:SIZE[1], 0:SIZE[0]])
    rays, placed = vis.pixel_rays(u, v, K, cam), w["fk"].links(joints)
    hand = {k: s for k, s in w["links"].items() if k.startswith("R_")}
    rest = {k: s for k, s in w["links"].items() if k not in hand}
    near = vis.nearest(hand, w["spheres"], placed, cam[:3, 3], rays)
    return (np.isfinite(near) & (near <= vis.nearest(rest, w["spheres"], placed, cam[:3, 3], rays))).reshape(SIZE[::-1])


def footprint(p7, half, K, cam) -> list:
    """Rectangle on the table around a pose, in pixels."""
    corners = np.array([[x * half[0], y * half[1], 0] for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    at = pose(p7)
    return np.round(project(corners @ at[:3, :3].T + at[:3, 3], K, cam)[0], 1).tolist()


def window(points, least=320, margin=45) -> list:
    """4:3 crop around points, kept inside the image."""
    p = np.asarray(points, float)
    lo, hi = p.min(0) - margin, p.max(0) + margin
    w = min(SIZE[0], max(least, hi[0] - lo[0], (hi[1] - lo[1]) * 4 / 3))
    h = w * 3 / 4
    c = (lo + hi) / 2
    return [int(np.clip(c[0] - w / 2, 0, SIZE[0] - w)), int(np.clip(c[1] - h / 2, 0, SIZE[1] - h)), int(w), int(h)]


def spot(at, radius=30) -> list:
    """Four corner marks around a point, as open lines."""
    (x, y), r, s = at, radius, radius * 0.4
    return [[[x + a * r, y + b * s], [x + a * r, y + b * r], [x + a * s, y + b * r]] for a in (-1, 1) for b in (-1, 1)]


class Drawing:
    """Shapes and labels of one image."""

    def __init__(self, image, crop=None):
        self.image, self.crop, self.shapes, self.labels = image, crop, [], []

    def add(self, layer, polygons, style="solid"):
        for ring in polygons:
            self.shapes.append(dict(layer=layer, points=[[round(float(v), 1) for v in p] for p in ring], style=style))

    def label(self, layer, at, text=None):
        self.labels.append(dict(layer=layer, at=[round(float(v), 1) for v in at], text=text or LAYERS[layer]["label"]))

    def data(self) -> dict:
        used = {s["layer"] for s in self.shapes}
        return dict(size=list(SIZE), crop=self.crop, shapes=self.shapes, labels=self.labels,
                    layers=[dict(id=k, label=v["label"], tone=v["tone"]) for k, v in LAYERS.items() if k in used])

    def preview(self, title) -> np.ndarray:
        out = cv2.cvtColor(self.image, cv2.COLOR_RGB2BGR)
        for s in self.shapes:
            cv2.polylines(out, [np.round(s["points"]).astype(int)], s["style"] != "open", LAYERS[s["layer"]]["colour"],
                          1 if s["style"] == "dashed" else 2)
        for s in self.labels:
            cv2.circle(out, [int(v) for v in s["at"]], 4, LAYERS[s["layer"]]["colour"], -1)
        if self.crop:
            x, y, w, h = self.crop
            cv2.rectangle(out, (x, y), (x + w, y + h), (255, 255, 255), 1)
        cv2.putText(out, title, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        return out


class Shot:
    """One camera frame with everything needed to draw it."""

    def __init__(self, image, stream, rig, joints, pouch, tray, held=False, known_pouch=True):
        self.image, self.held, self.known_pouch, self.joints, self.pouch = image, held, known_pouch, joints, pouch
        if joints is None:  # head camera only
            camera = card_camera(CAMERAS["head"])
            self.K, self.cam = camera.K, rig @ camera.in_parent
        else:
            self.K, self.cam = vis.cameras_at(joints, rig)[stream]
            self.seen = vis.look(self.K, self.cam, joints, pouch if known_pouch else AWAY, tray, held)
        self.tray = tray
        self.segmented = None

    def centre(self) -> np.ndarray:
        """Pixel of the pouch's centre."""
        return project(np.asarray(self.pouch[:3], float)[None], self.K, self.cam)[0][0]

    def around(self) -> list:
        """Crop around the tray and the pouch."""
        return window([q for r in self.seen.values() for ring in rings(r["whole"]) for q in ring])

    def needs_sam(self) -> bool:
        return self.held and self.known_pouch and self.joints is not None and self.seen["pouch"]["visible"] > 150

    def draw(self, crop=None, hidden=False, numbers=False, target=False) -> Drawing:
        """hidden: dashed outline of the covered part. numbers: pixels and occlusion in the labels. target: corner marks."""
        d = Drawing(self.image, crop)
        centre = self.centre()
        if self.joints is None:
            corners = footprint(self.tray, (TRAY_SIZE / 2,) * 2, self.K, self.cam)
            d.add("tray", [corners])
            d.label("tray", np.mean(corners, 0))
        else:
            masks = {"tray": self.seen["tray"]["mask"], "pouch": None}
            if self.known_pouch and not target:
                masks["pouch"] = self.segmented if self.held else self.seen["pouch"]["mask"]
            hand = hand_mask(self.K, self.cam, self.joints)
            if self.held and masks["pouch"] is not None:  # the model's pouch covered other pixels than the real one
                hand &= ~masks["pouch"]
                masks["tray"] = (masks["tray"] | self.seen["tray"]["whole"] & self.seen["pouch"]["mask"]) & ~masks["pouch"]
            for name in ("tray", "pouch"):
                row = self.seen[name]
                if hidden and row["visible"] < row["in_frame"] and not (name == "pouch" and self.held):
                    d.add(name, rings(row["whole"]), "dashed")
            for name, mask in (("tray", masks["tray"]), ("hand", hand), ("pouch", masks["pouch"])):
                polygons = [] if mask is None else rings(mask)
                if not polygons:
                    continue
                d.add(name, polygons)
                row, text = self.seen.get(name), None
                if numbers and row:
                    text = {k: f"{v} {int(mask.sum()):,} px" for k, v in LAYERS[name]["label"].items()}
                    if not (name == "pouch" and self.held):  # how much of a folded pouch is hidden is not known
                        share = 1 - row["visible"] / max(row["in_frame"], 1)
                        text = dict(en=f"{text['en']}, {share:.0%} hidden", zh=f"{text['zh']}，遮擋 {share:.0%}")
                d.label(name, inside(mask)[0], text)
        if target and (0 <= centre).all() and (centre < SIZE).all():
            d.add("pouch", spot(centre), "open")
            d.label("pouch", centre + [0, 42 if centre[1] < SIZE[1] - 60 else -42],
                    dict(en="Target (simulator position)", zh="目標實際位置"))
        return d


def capture_shot(path: Path) -> Shot:
    """A head capture; the robot is added if the trace has a step that fits it."""
    with np.load(path) as z:
        if str(z["quat_order"]) != "xyzw":
            raise ValueError(f"{path} > quat_order: expected xyzw, got {z['quat_order']}")
        image, pouch, tray, eef = z["left_rgb"], z["gt_pouch_pose"], z["gt_plate_pose"], z["right_eef_pos"]
        rig = pose(np.r_[z["rig_root_pos_w"], z["rig_root_quat_w"]])
    stem, joints, held = path.parent.name.removesuffix("_cam"), None, False
    trace = path.parent.with_name(stem + ".npz")
    if trace.is_file():
        with np.load(trace) as t:
            if "pouch_pose" in t.files:  # empty if the episode ended at its first look
                away = np.linalg.norm(t["pouch_pose"][:, :3] - pouch[:3], axis=1) + np.linalg.norm(t["right_eef_pos"] - eef, axis=1)
                i = int(away.argmin())
                if away[i] < JOINTS_AT_M:
                    joints = t["joint_pos"][i]
    if joints is not None:
        held = bool(pouch[2] > vis.TABLE_Z + 0.03)
    return Shot(image, "head", rig, joints, pouch, tray, held, known_pouch=stem.startswith("0_"))


def video_shot(episodes, stem, stream, i, cuts, trace, meta, rig) -> Shot:
    image = frames(episodes.video(meta, stream), [i])[i]
    return Shot(image, stream, rig, trace["joint_pos"][i], trace["pouch_pose"][i], trace["plate_pose"][i],
                cuts[vis.CLOSED] <= i < cuts[vis.OPENED])


def relative(path: Path) -> str:
    return str(Path(path).absolute().relative_to(ROOT))


def shown_captures(adapter) -> list[Path]:
    """The recorded captures that Studio shows in S2, S6 and S7."""
    out = {}
    for stage in STAGES:
        first = adapter.analysis(TASK, stage)
        for item in [i["id"] for i in first.items] or [None]:
            for block in adapter.analysis(TASK, stage, item).blocks:
                shown = block["type"] == "image" and block["media_id"]
                if shown and ":pose_" not in shown and block["source"][0]["file"].endswith(".npz"):
                    out[block["source"][0]["file"]] = stage
    return [ROOT / f for f in out]


def pose_errors(folder: Path, decisions: Path) -> list[dict]:
    """Perceived against actual pouch pose in the first look of every admission episode, smallest offset first."""
    out = []
    for key, row in json.loads(decisions.read_text()).items():
        run, _, rest = key.partition("/")
        path = folder / "run/episodes" / f"{rest}.npz"
        if run != folder.name or not rest.endswith("_plan") or not row.get("pose") or not path.is_file():
            continue
        with np.load(path) as z:
            actual = z["gt_pouch_pose"]
        yaw = [Rotation.from_quat(p[3:7]).as_euler("xyz", degrees=True)[2] for p in (row["pose"], actual)]
        out.append(dict(path=path, found=row["pose"], mm=float(1000 * np.hypot(*(np.array(row["pose"][:2]) - actual[:2]))),
                        deg=float((yaw[0] - yaw[1] + 90) % 180 - 90)))  # the pouch looks the same after half a turn
    return sorted(out, key=lambda r: r["mm"])


def pose_drawing(row) -> Drawing:
    shot = capture_shot(row["path"])
    half = (vis.POUCH_HALF_WIDTH, POUCH_LENGTH / 2)
    actual, found = footprint(shot.pouch, half, shot.K, shot.cam), footprint(row["found"], half, shot.K, shot.cam)
    d = Drawing(shot.image, window(actual + found, 160, 30))
    d.add("perceived", [found])
    d.add("pouch", [actual], "dashed")
    d.label("perceived", max(found, key=lambda p: p[1]))
    d.label("pouch", min(actual, key=lambda p: p[1]), dict(en="Actual", zh="實際位置"))
    return d


def segment(shots, python: Path) -> dict:
    """Fill in the SAM3 masks of the held pouches. Returns the ones dropped, by name."""
    wanted = {k: s for k, s in shots.items() if s.needs_sam()}
    if not wanted:
        return {}
    tool = Path(__file__).parents[1] / "perception/sam3_points.py"
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "in.npz", Path(folder) / "out.npz"
        np.savez_compressed(source, images=np.array([s.image for s in wanted.values()]),
                            points=np.array([prompt_points(s.seen["pouch"]["mask"]) for s in wanted.values()]))
        subprocess.run([str(python), str(tool), str(source), str(target)], check=True)
        with np.load(target) as z:
            masks, scores = z["masks"], z["scores"]
    dropped = {}
    for (name, shot), mask, score in zip(wanted.items(), masks, scores):
        closed = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)) > 0
        ratio = closed.sum() / shot.seen["pouch"]["visible"]
        if AREA_RATIO[0] <= ratio <= AREA_RATIO[1]:
            shot.segmented = closed
        else:
            dropped[name] = f"area {ratio:.2f} x the model, score {score:.2f}"
    return dropped


def studio_adapter():
    studio = str(ws_path("skill_studio"))
    if studio not in sys.path:
        sys.path.insert(0, studio)
    from studio.adapters import ADAPTERS
    from studio.workspace import Workspace

    return ADAPTERS["packing"](Workspace(ROOT), {})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    skills = ws_path("openarm_agentbot") / "var/runs/packing/m3_skills/m3b_perception"
    ap.add_argument("--out", type=Path, required=True, help="folder for overlays.json and overlays.png")
    ap.add_argument("--collect", type=Path, help="collection folder (default: the M4 collection)")
    ap.add_argument("--admission", type=Path, default=skills / "admission", help="episodes with a perceived pose")
    ap.add_argument("--decisions", type=Path, default=skills / "decisions_new2.json", help="the perceived poses")
    ap.add_argument("--sam_python", type=Path, default=os.environ.get(
        "SAM3_PY", Path.home() / "Gits/openarm_agent_snapshot/venv-sam3/bin/python"))
    ap.add_argument("--no_sam", action="store_true")
    a = ap.parse_args(argv)
    if not a.no_sam and not Path(a.sam_python).is_file():
        ap.error(f"--sam_python: {a.sam_python} not found; pass --no_sam to go without")

    episodes = Episodes(a.collect, 0)
    stem = episodes.successes()[0]  # the episode Studio takes its S0 and S1 images from
    trace, meta = episodes.trace(stem), episodes.meta(stem)
    cuts = vis.cuts_of(trace, meta)
    if any(cuts[k] is None for pair in vis.PHASES.values() for k in pair):
        raise SystemExit(f"{stem}: a phase boundary is missing")
    with np.load(episodes.captures(stem)[0]) as z:
        rig = pose(np.r_[z["rig_root_pos_w"], z["rig_root_quat_w"]])
    middle = {p: int((cuts[x] + cuts[y]) // 2) for p, (x, y) in vis.PHASES.items()}
    middle["pinch"] = int((cuts[vis.CLOSED] + cuts[vis.PHASES["pinch"][1]]) // 2)  # fingers closed
    phases = {"reach": ("head", middle["reach"]), "pinch": ("wrist_R", middle["pinch"]), "carry": ("wrist_R", middle["carry"]),
              "release": ("wrist_R", middle["release"]), "retreat": ("head", min(cuts[vis.PHASES["retreat"][1]], len(trace["joint_pos"])) - 1)}
    visible = [("reach", "head", int(cuts[vis.PHASES["reach"][0]]), "phase_start"), ("carry", "head", middle["carry"], "during"),
               ("carry", "wrist_R", middle["carry"], "during")]

    def shot(stream, i):
        return video_shot(episodes, stem, stream, i, cuts, trace, meta, rig)

    shots = {f"S0 {p}": shot(*pick) for p, pick in phases.items()}
    shots |= {f"S1 {p} {s}": shot(s, i) for p, s, i, _ in visible}
    captures = {relative(p): p for p in shown_captures(studio_adapter())}
    shots |= {f: capture_shot(p) for f, p in captures.items()}
    dropped = {} if a.no_sam else segment(shots, a.sam_python)

    def video(stream, i):
        path = episodes.video(meta, stream)
        return dict(file=relative(path), bytes=path.stat().st_size, second=round((i - 0.5) / FPS, 4) if i else 0.0, camera=stream, frame=i)

    sheet, out = [], dict(schema="overlays@1", episode=stem, phases={}, visibility=[], images={}, poses=[])
    for p, (stream, i) in phases.items():
        s = shots[f"S0 {p}"]
        d = s.draw(s.around() if stream == "head" else None)
        out["phases"][p] = dict(video(stream, i), overlay=d.data())
        sheet.append(d.preview(f"S0 {p} {stream}"))
    for p, stream, i, when in visible:
        s = shots[f"S1 {p} {stream}"]
        d = s.draw(s.around() if stream == "head" else None, hidden=True, numbers=True)
        out["visibility"].append(dict(video(stream, i), phase=p, when=when, overlay=d.data()))
        sheet.append(d.preview(f"S1 {p} {stream}"))
    for f, path in captures.items():
        s = shots[f]
        target = not s.known_pouch
        points = footprint(s.tray, (TRAY_SIZE / 2,) * 2, s.K, s.cam) + [s.centre().tolist()]
        d = s.draw(window(points), target=target)
        out["images"][f] = dict(bytes=path.stat().st_size, overlay=d.data())
        sheet.append(d.preview(f"{path.parent.name} {path.stem}"))
    errors = pose_errors(a.admission, a.decisions) if a.decisions.is_file() else []
    if errors:
        for kind, row in (("median", errors[len(errors) // 2]), ("max", errors[-1])):
            d = pose_drawing(row)
            out["poses"].append(dict(file=relative(row["path"]), bytes=row["path"].stat().st_size, kind=kind,
                                     component=PERCEPTION, episodes=len(errors), mm=round(row["mm"], 1), deg=round(abs(row["deg"]), 1), overlay=d.data()))
            sheet.append(d.preview(f"S2 {kind} {row['mm']:.1f} mm {row['deg']:.1f} deg"))
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "overlays.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    sheet += [np.zeros_like(sheet[0])] * (-len(sheet) % 5)
    cv2.imwrite(str(a.out / "overlays.png"), np.vstack([np.hstack(sheet[k:k + 5]) for k in range(0, len(sheet), 5)]))
    print(f"{a.out / 'overlays.json'}: {len(phases)} phases, {len(visible)} visibility frames, {len(captures)} captures, "
          f"{len(out['poses'])} poses")
    for name, why in dropped.items():
        print(f"no pouch outline for {name}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
