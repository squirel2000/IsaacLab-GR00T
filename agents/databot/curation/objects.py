"""Which object did the robot move? The pictures are compared with accepted episodes of the same robot, task by task, so
nothing here knows an object: a new one only needs accepted episodes.

A frozen image model (DINOv2-small, runs on a CPU) turns a picture into 768 numbers. For every view there is one weight
vector per task, learned from accepted episodes, plus one for "nothing there". Two views are used: the wrist camera while
its hand is closed, and the place the object is put down, at the end of the episode.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
from pathlib import Path

import numpy as np

from .signals import frames_of, runs

MODEL, SIZE = "dinov2_small.onnx", 224
NOTHING = -1                                         # the view shows no object
UNSURE = None
DOMAIN = {"real_teleop": "real", "real_policy": "real", "real_dagger": "real"}     # these see the same robot on the same table


def model_path() -> Path:
    """The model is 88 MB, so it is not in git: $CURATION_MODELS, else curation/models/ (component/README.md)."""
    return Path(os.environ.get("CURATION_MODELS") or Path(__file__).with_name("models")) / MODEL


@functools.lru_cache(maxsize=1)
def model_id(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@functools.lru_cache(maxsize=1)
def _session(path: str, threads: int):
    import onnxruntime as rt
    o = rt.SessionOptions()
    o.intra_op_num_threads = threads
    return rt.InferenceSession(path, o, providers=["CPUExecutionProvider"])


def embed(pictures: list[np.ndarray], threads: int = 4) -> np.ndarray:
    """BGR pictures -> rows of length 1."""
    import cv2
    x = np.stack([cv2.resize(p, (SIZE, SIZE), interpolation=cv2.INTER_AREA)[:, :, ::-1] for p in pictures]).astype(np.float32) / 255
    x = ((x - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])).transpose(0, 3, 1, 2)
    y = _session(str(model_path()), threads).run(None, {"pixels": x})[0]
    return y / np.linalg.norm(y, axis=1, keepdims=True)


def holding(x: np.ndarray, travel: float, closed: float, opened: float) -> tuple[list[int], list[int]]:
    """Joints of one hand -> (5 frames in which it holds, 3 frames before that). Measured from where the hand starts, so
    it does not matter whether a larger number means closed."""
    far = np.abs(x - x[0])
    j = int(far.max(0).argmax())
    if far[:, j].max() < travel:
        return [], []
    c = far[:, j] / far[:, j].max()
    shut = [r for r in runs(c > closed) if r[1] - r[0] >= 8]
    if not shut:
        return [], []
    a, b = max(shut, key=lambda r: r[1] - r[0])
    free = np.flatnonzero(c[:a] < opened)
    return ([int(a + (b - 1 - a) * q) for q in np.linspace(.3, .9, 5)],
            [int(free[int(q * (len(free) - 1))]) for q in (.1, .5, .9)] if len(free) > 10 else [])


def place_box(picture: np.ndarray, color: dict) -> tuple[int, int, int, int] | None:
    """The largest patch of the colour of the place, with a margin: x0, y0, x1, y1."""
    import cv2
    h = cv2.cvtColor(picture, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(h, (color["hue"][0], color["saturation"], color["value"]), (color["hue"][1], 255, 255))
    n, _, s, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))
    if n < 2:
        return None
    x, y, w, k, area = s[1 + int(s[1:, 4].argmax())]
    if area < 0.001 * m.size:
        return None
    r, cx, cy = int(max(w, k) * .62), x + w // 2, y + k // 2
    return max(cx - r, 0), max(cy - r, 0), cx + r, cy + r


def take(video, wanted: list[int]) -> dict[int, np.ndarray]:
    last, out = max(wanted, default=-1), {}
    for k, x in enumerate(frames_of(video)):
        if k in wanted:
            out[k] = x.copy()
        if k >= last:
            break
    return out


def views(ep, cameras: dict, hands: dict[str, list[int]], th, place: dict | None) -> dict[str, dict[str, list[np.ndarray]]]:
    """view -> {"object": pictures that show it, "nothing": pictures of the same view without it}"""
    out, mounts = {}, (ep.card.get("camera_mounts") or {}).get("value", {})
    for limb, ix in hands.items():
        side = limb.partition("_")[0]
        cam = next((c for c in cameras if str(mounts.get(c, "")).startswith(side)), None)
        on, off = holding(ep.state[:, ix], th("hand_travel"), th("hand_closed"), th("hand_open"))
        if cam and on:
            p = take(ep.videos[cam], on + off)
            out[f"{side} hand"] = {"object": [p[k] for k in on if k in p], "nothing": [p[k] for k in off if k in p]}
    cam = (place or {}).get("camera")
    if cam in cameras:
        n = cameras[cam].frames
        p = take(ep.videos[cam], [0, *(max(n - k, 0) for k in (20, 10, 1))])
        boxes = {k: place_box(x, place["color"]) for k, x in p.items()}
        seen = next((b for b in boxes.values() if b), None)
        cut = lambda k: p[k][slice(*(boxes[k] or seen)[1::2]), slice(*(boxes[k] or seen)[0::2])]
        if seen and len(p) == 4:
            out["place"] = {"object": [cut(k) for k in sorted(p)[1:]], "nothing": [cut(0)]}
    return out


# ---- learning and judging

def fit(x: np.ndarray, y: np.ndarray, classes: int, shrink: float = .3) -> tuple[np.ndarray, np.ndarray]:
    """Weights and offsets of the linear discriminant: class means, measured by the spread inside the classes."""
    m = np.stack([x[y == c].mean(0) for c in range(classes)]).astype(np.float64)
    r = x - m[y]
    s = r.T @ r / len(r)
    s = (1 - shrink) * s + shrink * np.trace(s) / len(s) * np.eye(len(s))
    w = np.linalg.solve(s, m.T).T
    return w.astype(np.float32), (-(w * m).sum(1) / 2).astype(np.float32)


def chances(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    z = x @ w.T + b
    e = np.exp(z - z.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


def vote(p: np.ndarray, agree: float, sure: float) -> int | None:
    """Class most pictures of a view name, or UNSURE. The last class is 'nothing there'."""
    v = p.argmax(1)
    k = int(np.bincount(v, minlength=p.shape[1]).argmax())
    if (v == k).mean() < agree or p[v == k, k].mean() < sure:
        return UNSURE
    return NOTHING if k == p.shape[1] - 1 else k


def key(card: dict, view: str) -> str:
    s = card["source"]["value"]
    return f"{DOMAIN.get(s, s)}|{card['embodiment']['value']}|{view}"


class Reference:
    """configs/objects.npz: for every view the groups of tasks it can tell apart, and their weights."""

    def __init__(self, path: Path):
        with np.load(path, allow_pickle=False) as z:
            self.info = json.loads(str(z["info"]))
            self.weights = {k: (z[f"{v['id']}/w"], z[f"{v['id']}/b"]) for k, v in self.info["views"].items()}

    @staticmethod
    def save(path: Path, info: dict, weights: dict[str, tuple[np.ndarray, np.ndarray]]) -> None:
        for i, k in enumerate(info["views"]):
            info["views"][k]["id"] = i
        np.savez_compressed(path, info=np.array(json.dumps(info, ensure_ascii=False)),
                            **{f"{info['views'][k]['id']}/{n}": a for k, wb in weights.items() for n, a in zip("wb", wb)})


@functools.lru_cache(maxsize=2)
def reference(path: Path) -> Reference | None:
    return Reference(path) if Path(path).is_file() else None
