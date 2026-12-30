"""Capture session (manifest.json, raw/*.mcap, raw/videos/) -> Episode.

One row per camera frame, on the camera's own time stamps, with the last joint sample at or before each frame. The platform
converts the same way, so what is checked here is what training gets. Joint names come from the messages, so nothing here
knows a robot.
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np

from .episode import SOURCES, Episode

STATE, ACTION, FRAMES, EVENTS = "/joint_states", "/joint_actions", "/dataset/frame_metadata", "/dataset/event"
OUTCOME = {"saved": "success", "success": "success", "saved_failed": "failure", "failed": "failure", "failure": "failure", "recovery": "recovery"}
MOUNTS = {"head": "fixed", "wrist_L": "left_arm", "wrist_R": "right_arm"}


def _text(data: bytes) -> str:
    n = int.from_bytes(data[4:8], "little")                    # CDR: 4 bytes of header, length, text, one zero byte
    return data[8:8 + n - 1].decode("utf-8")


def joint_state(data: bytes) -> tuple[int, list[str], np.ndarray]:
    """(stamp in ns, names, positions) of a sensor_msgs/msg/JointState in little-endian CDR."""
    b = memoryview(data)[4:]
    sec, nsec, n = struct.unpack_from("<iII", b, 0)
    at = 12 + n                                                # frame_id
    at += -at % 4
    count, at, names = struct.unpack_from("<I", b, at)[0], at + 4, []
    for _ in range(count):
        at += -at % 4
        n = struct.unpack_from("<I", b, at)[0]
        names.append(bytes(b[at + 4:at + 3 + n]).decode("utf-8"))
        at += 4 + n
    at += -at % 4
    count = struct.unpack_from("<I", b, at)[0]
    at += 4
    if count:
        at += -at % 8
    return sec * 10**9 + nsec, names, np.frombuffer(b, "<f8", count, at).copy()


class Capture:
    """One MCAP. Events and frame times are read once and shared by all its episodes."""

    def __init__(self, source: Path | bytes, name: str = ""):
        try:
            from mcap.reader import make_reader
        except ImportError as e:
            raise ImportError(f"{name or source}: reading it needs the Python package mcap") from e
        self.name = name or (str(source) if isinstance(source, Path) else "MCAP")
        self._make, self._source = make_reader, source
        self.events: dict[tuple[Any, str], dict] = {}
        self.frames: dict[Any, list[tuple[int, int]]] = {}
        for schema, ch, msg in self._messages([EVENTS, FRAMES]):
            if schema.name != "std_msgs/msg/String":
                raise ValueError(f"{self.name}: {ch.topic} is {schema.name}, expected std_msgs/msg/String")
            j = json.loads(_text(msg.data))
            if ch.topic == EVENTS:                             # marks of an earlier session are replayed into the file
                self.events[(j.get("session_id"), j.get("episode_uid"), j["event_type"])] = j
            else:
                self.frames.setdefault(j["episode_uid"], []).append((j["frame_index"], j["stamp_ns"]))

    def _messages(self, topics, **window):
        f: BinaryIO = open(self._source, "rb") if isinstance(self._source, Path) else io.BytesIO(self._source)
        with f:
            yield from self._make(f).iter_messages(topics=topics, **window)

    def event(self, session_id, uid, kind: str) -> dict:
        if session_id is not None:
            return self.events.get((session_id, uid, kind), {})
        return next((j for (_, u, k), j in self.events.items() if (u, k) == (uid, kind)), {})

    def joints(self, start_ns: int, end_ns: int) -> dict[str, tuple[np.ndarray, list[str], np.ndarray]]:
        """topic -> (stamps, names, positions). One second earlier, so the first frame has a sample before it."""
        rows: dict[str, list] = {STATE: [], ACTION: []}
        for schema, ch, msg in self._messages([STATE, ACTION], start_time=max(start_ns - 10**9, 0), end_time=end_ns + 1):
            if schema.name != "sensor_msgs/msg/JointState":
                raise ValueError(f"{self.name}: {ch.topic} is {schema.name}, expected sensor_msgs/msg/JointState")
            rows[ch.topic].append(joint_state(msg.data))
        out = {}
        for topic, x in rows.items():
            if not x:
                raise ValueError(f"{self.name}: {topic} has no message between {start_ns} and {end_ns}")
            names = x[0][1]
            table = [p if n == names else p[[n.index(k) for k in names]] for _, n, p in x]          # the order may change between messages
            x_t = np.array([t for t, _, _ in x], dtype=np.int64)
            order = np.argsort(x_t, kind="stable")
            out[topic] = (x_t[order], names, np.stack(table)[order])
        return out


def build_episode(cap: Capture, session: dict, videos: dict, declared: list[str] | None = None, *, uid: str, setup: str | None = None,
                  source: str | None = None, use: dict | None = None, robot: str | None = None, mounts: dict | None = None) -> Episode:
    """session: start_ns, end_ns, episode_uid and episode_index of this episode, as in manifest.json."""
    for k in ("start_ns", "end_ns", "episode_uid"):
        if session.get(k) is None:
            raise ValueError(f"manifest.json: episodes[{session.get('episode_index')}].{k} is missing")
    stamps = np.array([s for _, s in sorted(cap.frames.get(session["episode_uid"], []))], dtype=np.int64)
    if not len(stamps):
        raise ValueError(f"{cap.name}: {FRAMES} has no frame of episode_uid {session['episode_uid']}")
    j = cap.joints(session["start_ns"], session["end_ns"])
    (ts, sn, sv), (ta, an, av) = j[STATE], j[ACTION]
    names = [n for n in an if n in set(sn)] or an              # the state may carry passive joints nobody commands
    sv = sv[:, [sn.index(n) for n in names]] if set(names) <= set(sn) else sv
    av = av[:, [an.index(n) for n in names]]
    hold = lambda t, v: v[np.clip(np.searchsorted(t, stamps, side="right") - 1, 0, len(t) - 1)]
    sid = session.get("session_id")
    start, end = cap.event(sid, session["episode_uid"], "EPISODE_START"), cap.event(sid, session["episode_uid"], "EPISODE_END")
    mark = session.get("outcome_label") or session.get("outcome") or end.get("outcome")
    card = {"source": {"value": source or "real_teleop", "origin": "manifest.json" if source else "default"},
            "embodiment": {"value": robot or session.get("robot_type") or "unknown", "origin": "manifest.json"},
            "outcome": {"value": OUTCOME.get(mark, "unknown"), "origin": "recorder" if mark in OUTCOME else "missing"},
            "camera_mounts": {"value": mounts or MOUNTS, "origin": "manifest.json" if mounts else "default"}}
    if use:
        card["use"] = {"value": use, "origin": "manifest.json"}
    return Episode(uid=uid, dataset=setup or "default", split="main", index=int(session.get("episode_index") or 0), root="", path="", fps=30.0,
                   t=(stamps - stamps[0]) / 1e9, state=hold(ts, sv), action=hold(ta, av), state_names=names if set(names) <= set(sn) else sn,
                   action_names=names, videos=videos, declared_cameras=list(videos) if declared is None else declared,
                   task=start.get("task_text"), card=card, ref={"episode_uid": session["episode_uid"], "task_index": start.get("task_index")})


FIELDS = ("source", "use", "scenario", "camera_setup", "camera_mounts")


def _declared(manifest: dict, episode_index: int) -> dict:
    e = next((e for e in manifest.get("episodes") or [] if e.get("episode_index") == episode_index), {})
    return {k: e.get(k, manifest.get(k)) for k in FIELDS if e.get(k, manifest.get(k)) is not None}


def problems(manifest: dict, episode_index: int, scenarios: dict) -> list[str]:
    """Mistakes in what was declared. A misspelled field would leave everything checked, or nothing."""
    d, out = _declared(manifest, episode_index), []
    if d.get("source", SOURCES[0]) not in SOURCES:
        out.append(f"manifest.json: source={d['source']!r} is not one of {', '.join(SOURCES)}")
    if "scenario" in d and d["scenario"] not in scenarios["scenarios"]:
        out.append(f"manifest.json: scenario={d['scenario']!r} is not one of {', '.join(scenarios['scenarios'])} (scenarios.yaml)")
    use = d.get("use", {})
    if not isinstance(use, dict):
        return [*out, f"manifest.json: use={use!r} is not a mapping with cameras and limbs"]
    for k, v in use.items():
        if k not in ("cameras", "limbs"):
            out.append(f"manifest.json: use.{k} is unknown; only cameras and limbs are read")
        elif not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            out.append(f"manifest.json: use.{k}={v!r} is not a list of names")
    return out


def declared_fields(manifest: dict, episode_index: int, scenarios: dict) -> dict:
    """What the collection tool declared. An entry of the episode wins over the one of the session."""
    wrong = problems(manifest, episode_index, scenarios)
    if wrong:
        raise ValueError("; ".join(wrong))
    return _declared(manifest, episode_index)


def read_manifest(path: Path) -> dict:
    path = Path(path)
    if path.name != "manifest.json" or not path.is_file():
        raise FileNotFoundError(f"{path}: not a manifest.json")
    m = json.loads(path.read_text(encoding="utf-8"))
    if not m.get("episodes"):
        raise ValueError(f"{path}: episodes is empty")
    return m
