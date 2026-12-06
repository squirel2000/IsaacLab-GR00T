"""Run logging for agent episodes: calls.jsonl, episodes.jsonl, head-camera video, saved frames.

One JSON line per robo-API call and per LLM call, so token, call-count and time metrics
can be computed from calls.jsonl alone.
"""

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Caps:
    """Per-episode budget for an LLM agent episode."""

    max_cells: int = 30
    max_llm_calls: int = 40
    max_tokens: int = 300_000


def to_jsonable(value):
    if isinstance(value, np.ndarray):
        return np.round(value.astype(float), 6).tolist()
    if isinstance(value, (np.floating, float)):
        return round(float(value), 6)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


class RunLog:
    def __init__(self, run_dir, meta: dict | None = None, caps: Caps = Caps(), fps: int = 30, record_video: bool = True):
        self.run_dir = Path(run_dir)
        (self.run_dir / "frames").mkdir(parents=True, exist_ok=True)
        (self.run_dir / "videos").mkdir(parents=True, exist_ok=True)
        self.caps = caps
        self.fps = fps
        self.record_video = record_video
        self._t0 = time.monotonic()
        self._calls = open(self.run_dir / "calls.jsonl", "a", encoding="utf-8")
        self._episodes = open(self.run_dir / "episodes.jsonl", "a", encoding="utf-8")
        self._writer = None
        self._frame_count = 0
        self.episode = None
        meta = {**(meta or {}), "caps": asdict(caps)}
        (self.run_dir / "run_meta.json").write_text(json.dumps(to_jsonable(meta), indent=2, ensure_ascii=False))

    # ------------------------------------------------------------------ episodes
    def begin_episode(self, seed, **info):
        if self.episode is not None:
            raise RuntimeError("begin_episode called while an episode is open")
        self.episode = {
            "seed": seed,
            "t_start": self._now(),
            "api_calls": 0,
            "llm_calls": 0,
            "cells": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "sim_steps": 0,
            **to_jsonable(info),
        }
        self._open_video(seed)

    def end_episode(self, success: bool, reason: str = "", **info) -> dict:
        if self.episode is None:
            raise RuntimeError("end_episode called without begin_episode")
        record = {**self.episode, **to_jsonable(info), "success": bool(success), "reason": reason}
        record["wall_s"] = round(self._now() - record.pop("t_start"), 3)
        record["tokens"] = record["input_tokens"] + record["output_tokens"]
        self._episodes.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._episodes.flush()
        self._close_video()
        self.episode = None
        return record

    def budget_exceeded(self) -> str | None:
        """Name of the first exhausted cap, or None. Exceeding a cap counts as failure."""
        ep = self.episode or {}
        if ep.get("cells", 0) > self.caps.max_cells:
            return "max_cells"
        if ep.get("llm_calls", 0) > self.caps.max_llm_calls:
            return "max_llm_calls"
        if ep.get("input_tokens", 0) + ep.get("output_tokens", 0) > self.caps.max_tokens:
            return "max_tokens"
        return None

    # ------------------------------------------------------------------ records
    def call(self, fn: str, args: dict, result, wall_s: float, sim_steps: int = 0):
        if self.episode is not None:
            self.episode["api_calls"] += 1
            self.episode["sim_steps"] += sim_steps
        self._write({"kind": "api", "fn": fn, "args": args, "result": result, "wall_s": wall_s, "sim_steps": sim_steps})

    def llm(self, model: str, input_tokens: int, output_tokens: int, cache_read_tokens: int = 0, wall_s: float = 0.0, cell: int | None = None, note: str = ""):
        """Record one LLM call; the agent harness calls this so tokens live next to the API calls."""
        if self.episode is not None:
            self.episode["llm_calls"] += 1
            self.episode["input_tokens"] += int(input_tokens)
            self.episode["output_tokens"] += int(output_tokens)
        self._write({
            "kind": "llm", "model": model, "input_tokens": int(input_tokens), "output_tokens": int(output_tokens),
            "cache_read_tokens": int(cache_read_tokens), "wall_s": wall_s, "cell": cell, "note": note,
        })

    def cell(self, index: int, code: str, output: str | None = None):
        if self.episode is not None:
            self.episode["cells"] += 1
            if output is not None and "Traceback (most recent call last)" in output:
                self.episode["cell_errors"] = self.episode.get("cell_errors", 0) + 1
        self._write({"kind": "cell", "cell": index, "code": code, "output": output})

    def _write(self, record: dict):
        record = {"t": round(self._now(), 3), "seed": (self.episode or {}).get("seed"), **record}
        self._calls.write(json.dumps(to_jsonable(record), ensure_ascii=False) + "\n")
        self._calls.flush()

    def _now(self) -> float:
        return time.monotonic() - self._t0

    # ------------------------------------------------------------------ images
    def frame(self, rgb: np.ndarray):
        """Append one RGB frame to the current episode video."""
        self._ensure_video(rgb)
        if self._writer is None:
            return
        import cv2

        self._writer.write(cv2.cvtColor(np.ascontiguousarray(rgb, dtype=np.uint8), cv2.COLOR_RGB2BGR))
        self._frame_count += 1

    def save_image(self, name: str, rgb: np.ndarray) -> str:
        import cv2

        path = self.run_dir / "frames" / f"{name}.png"
        cv2.imwrite(str(path), cv2.cvtColor(np.ascontiguousarray(rgb, dtype=np.uint8), cv2.COLOR_RGB2BGR))
        return str(path)

    def _open_video(self, seed):
        self._video_path = self.run_dir / "videos" / f"{seed}.mp4"
        self._writer = None
        self._frame_count = 0
        self._pending_video = self.record_video

    def _ensure_video(self, rgb: np.ndarray):
        """Lazily open the writer once the frame size is known."""
        if not getattr(self, "_pending_video", False) or self._writer is not None:
            return
        import cv2

        height, width = rgb.shape[:2]
        self._writer = cv2.VideoWriter(str(self._video_path), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (width, height))
        self._pending_video = False

    def _close_video(self):
        if self._writer is not None:
            self._writer.release()
        self._writer = None
        self._pending_video = False

    def close(self):
        self._close_video()
        self._calls.close()
        self._episodes.close()
